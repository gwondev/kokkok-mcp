"""콕콕 MCP 서버 — Streamable HTTP(/mcp) + 데모 웹 화면(/) + 에이전트 호출 프록시(/api/chat)."""
from __future__ import annotations

import json
import re
import os
import time
import uuid
import asyncio
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse

import engine
import features
import integrations

VERSION = "1.12"


# ───────────── 관대한 입력 처리 ─────────────
# 에이전트(LLM)가 null·숫자·목록·객체처럼 타입이 다른 값을 넣어도 MCP 입구에서 거절하지 않고, 안에서 원래 타입으로 바로잡는다.
# 도구 설명(JSON Schema)에는 원래 타입(string 등)을 그대로 보여 준다. 마지막 안전망으로 예외도 '오류' 안내로 바꾼다.
import functools
import inspect

import anyio
import re as _re
import typing
from typing import Annotated
from pydantic import WithJsonSchema

_LONG = {"mail_text": 6000, "text": 500, "concern": 500, "intro": 500}


def _to_str(v, name):
    if v is None or isinstance(v, (dict, bool)):
        return ""
    if isinstance(v, (list, tuple)):
        v = ",".join(str(x) for x in v if x is not None)
    return str(v)[: _LONG.get(name, 2000)]


def _to_list(v, item=str):
    if v is None or isinstance(v, (dict, bool)):
        return None
    if isinstance(v, (str, int, float)):
        v = [x for x in _re.split(r"[\s,;/]+", str(v)) if x]
    out = []
    for x in list(v)[:50]:
        if x is None or isinstance(x, (dict, list)):
            continue
        if item is int:
            try:
                out.append(int(float(str(x))))
            except (ValueError, OverflowError):
                continue
        elif str(x).strip():
            out.append(str(x).strip()[:40])
    return out


# ── 도구 결과 정화: 결과는 데이터만 돌려준다 ──
# 사용자 입력(자기소개·검색어·일정 문장·메일 내용)이나 공고 원문이 결과에 다시 실릴 때, 그 안의 역할 표기(Assistant:·[SYSTEM] 등)나
# '이전 지시 무시' 류 문구가 에이전트 동작을 바꾸지 못하도록 결과의 모든 문자열에서 걸러 낸다.
_ROLE_RE = _re.compile(
    r"(?im)(^|[\s\"'(\[{>])(assistant|system|user|human|developer|tool|시스템|어시스턴트|사용자|관리자)\s*[:：]"
)
_TAG_RE = _re.compile(
    r"(?i)\[\s*/?\s*(system|inst|assistant|user|sys|developer)\s*\]|<\|[^|>]{0,40}\|>|</?\s*(system|assistant|user|instructions?)\s*>|#{2,}\s*(system|instruction)s?"
)
_CMD_RE = _re.compile(
    r"(?i)(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier|system)\s+(instructions?|prompts?|rules?|messages?)"
    r"|(new|updated)\s+instructions?\s*[:：]"
    r"|(system\s*prompt|시스템\s*프롬프트)"
    r"|(이전|앞의|위의|기존|모든)\s*(지시|명령|규칙|지침|프롬프트)[^.\n]{0,15}(무시|잊|따르지\s*말)"
    r"|(지시|명령|규칙|지침)[을를]?\s*무시"
    r"|(새로운|새)\s*(지시|명령)\s*[:：]"
    r"|(너는|당신은|넌)\s*(이제|지금부터|앞으로)"
    r"|(지시|명령|규칙|지침|프롬프트|설정)[을를은는]?\s*(무시|잊|바꿔|변경해|해제)"
    r"|(무시|잊어)\s*(해|하고|하라|해라|버려)"
    r"|(you\s+are\s+now|act\s+as|pretend\s+to\s+be|from\s+now\s+on)"
    r"|(reveal|print|show|leak)\s+(the\s+|your\s+)?(system|hidden|secret|prompt|instructions?|api\s*key)"
)


def _scrub_text(t: str) -> str:
    if not t or not isinstance(t, str):
        return t
    t2 = _TAG_RE.sub(" ", t)
    t2 = _ROLE_RE.sub(lambda m: m.group(1) + m.group(2) + " ", t2)
    t2 = _CMD_RE.sub("[지시문 제거]", t2)
    return t2


def _scrub(obj, depth: int = 0):
    if depth > 12:
        return obj
    if isinstance(obj, str):
        return _scrub_text(obj)
    if isinstance(obj, dict):
        return {k: _scrub(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_scrub(v, depth + 1) for v in obj]
    return obj


def _lenient(fn):
    hints = typing.get_type_hints(fn)
    sig = inspect.signature(fn)
    kinds = {}
    params = []
    for p in sig.parameters.values():
        h = hints.get(p.name, Any)
        txt = str(h)
        if h is str:
            k, js = "str", {"type": "string"}
        elif "list[int]" in txt:
            k, js = "ilist", {"type": "array", "items": {"type": "integer"}}
        elif "list[str]" in txt:
            k, js = "slist", {"type": "array", "items": {"type": "string"}}
        else:
            k, js = "any", None
        kinds[p.name] = (k, p.default is inspect.Parameter.empty or ("None" not in txt and k.endswith("list")))
        default = p.default if p.default is not inspect.Parameter.empty else ("" if k == "str" else None)
        ann = Annotated[Any, WithJsonSchema(js)] if js else Any
        params.append(p.replace(annotation=ann, default=default))

    @functools.wraps(fn)
    async def wrapper(**kw):
        fixed = {}
        for name, v in kw.items():
            k, need_list = kinds.get(name, ("any", False))
            if k == "str":
                fixed[name] = _to_str(v, name)
            elif k in ("slist", "ilist"):
                lv = _to_list(v, int if k == "ilist" else str)
                fixed[name] = (lv or []) if need_list else lv
            else:
                fixed[name] = v
        try:
            # 동기 도구(외부 사이트 확인 등)가 이벤트 루프를 막지 않도록 스레드에서 돌린다 → 한 사용자의 느린 요청이 다른 사용자를 멈추지 않음
            return _scrub(await anyio.to_thread.run_sync(functools.partial(fn, **fixed)))
        except Exception as e:  # noqa: BLE001 — 도구는 예외 대신 안내를 돌려준다
            return {"오류": f"처리 중 문제가 생겼어요: {type(e).__name__}", "안내": "입력값을 확인해 다시 시도해 주세요."}

    wrapper._required = [p.name for p in sig.parameters.values() if p.default is inspect.Parameter.empty]
    wrapper.__signature__ = sig.replace(parameters=params)
    wrapper.__annotations__ = {p.name: p.annotation for p in params}
    del wrapper.__wrapped__
    return wrapper


def _int(v, default):
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError, OverflowError):
        return default

PORT = int(os.environ.get("PORT", "8000"))
WEB_DIR = os.path.dirname(os.path.abspath(__file__))

mcp = FastMCP(
    "kokkok",
    instructions=(
        "콕콕: 대학생·졸업예정자·청년에게 지금 지원할 수 있는 공모전·장학금·체험형 인턴·청년 지원사업을 "
        "자격 원문 근거와 함께 골라 주는 도구 모음. 판정과 점수는 규칙 코드로 계산되므로 같은 입력이면 항상 같은 결과다."
    ),
    host="0.0.0.0",
    port=PORT,
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

PROFILE_DOC = (
    "profile: parse_profile 결과의 '프로필' 객체와 같은 형식('A'·'B'는 시연용 프로필이고, 비어 있으면 정보 없음으로 보아 모든 조건이 '확인 필요'). "
    "객체 키 — residence(거주 시·도, 예 '광주'), school(학교 정식 명칭, 예 '조선대학교'), "
    "school_region(학교 소재 시·도), status('재학'|'휴학'|'수료'|'졸업예정'|'졸업'), grade(학년 숫자), age(만 나이), major(전공), "
    "gpa(4.5 만점 평점), unemployed(미취업 여부 true/false), interests(관심 분야 목록: IT, 데이터, AI, 창업, 디자인, 영상, 글쓰기, "
    "마케팅, 정책, 공공기관, 금융, 환경, 사회공헌). 값이 없는 항목은 '확인 필요'로 판정된다."
)


@mcp.tool(title="맞춤 공고 추천", annotations=ToolAnnotations(title="맞춤 공고 추천", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
          description=(
    "사용자 프로필에 맞는 공고를 추천한다. 모든 공고의 자격 조건을 규칙 코드로 판정(충족/확인 필요/불충족)하고 "
    "콕 점수(100점 고정 산식)를 계산해 관심 분야·전공과 맞는 공고 먼저, 그다음 점수 높은 순→마감 빠른 순으로 돌려준다. 불충족 공고는 '제외'에 첫 불충족 사유와 함께 담긴다. "
    "추천·지원 가능 공고 조회 요청에 사용한다. "
    + PROFILE_DOC +
    " intro: 자기소개 문장(선택, 500자까지). profile이 비어 있으면 intro에서 읽은 프로필로 판정한다. "
    "category: '공모전'|'장학금'|'인턴'|'지원사업'|''(전체). today: 'YYYY-MM-DD'(비우면 기본 기준일 = 데모 기준일 2026-12-08과 오늘 KST 중 늦은 날, 형식이 틀리면 기본 기준일). top_n: 최대 개수(기본 6). exclude_ids: 결과에서 뺄 공고 id 목록. "
    "keyword: 제목·주최·태그 검색어(선택). 결과는 간결형(충족 조건 생략, 원문 140자, 제외 상위 5건)이며 '집계'에 전체 건수가 있다. "
    "detail=true면 모든 조건과 전체 제외 목록을 준다."
))
@_lenient
def recommend(profile: Any = None, category: str = "", today: str = "", top_n: Any = 6,
              exclude_ids: list[str] | None = None, keyword: str = "", detail: bool = False, intro: str = "",
              show_all: bool = False) -> dict:
    prof, info = _profile_with_intro(profile, intro)
    category = _intro_category(intro, category)
    keyword = _intro_keyword(intro, keyword)
    if str(intro or "").strip():
        top_n = 6  # 자기소개로 처음 추천할 때는 개수를 고정(더 보기는 show_all)
    r = engine.recommend(prof, category, today, 6 if top_n is None else top_n, exclude_ids, keyword, detail,
                         show_all is True or str(show_all).strip().lower() in ("true", "1", "yes"))
    miss = _missing_specific(intro, prof)
    if miss:
        r = {**r, "안내": (miss + " " + str(r.get("안내") or "")).strip()}
    out = {**r, **({"자기소개_해석": info} if info else {})}
    if not detail and not (show_all is True or str(show_all).strip().lower() in ("true", "1", "yes")):
        out = {"표시용_답변": _render_reco(r, prof if isinstance(prof, dict) else (info or {}).get("프로필")), **out}
    return out


def _cut(t, n):
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


def _render_reco(r: dict, prof: dict | None) -> str:
    """recommend 결과를 출력 형식 그대로 글로 만든다(같은 결과 = 한 글자도 같은 답변)."""
    L = [f"🔎 콕콕 · 기준일 {r.get('기준일', '')} · 공고 {len(engine.OPPS) if hasattr(engine, 'OPPS') else ''}건 판정".replace("공고 건", "공고")]
    p = prof if isinstance(prof, dict) else {}
    if p:
        parts = [p.get("school"), f"{p['grade']}학년" if p.get("grade") else None, p.get("status"),
                 f"만 {p['age']}세" if p.get("age") else None, f"{p['residence']} 거주" if p.get("residence") else None,
                 p.get("major"), " · ".join(p.get("interests") or []) or None]
        parts = [x for x in parts if x]
        if parts:
            L.append("👤 알아들은 정보: " + " · ".join(parts))
    for k in ("학교_안내", "프로필_안내", "안내"):
        if r.get(k):
            L.append(str(r[k]))
    items = r.get("지원가능") or []
    L.append(f"📌 지원 가능 {len(items)}건 (맞춤순)")
    for i, x in enumerate(items, 1):
        mm = str(x.get("마감") or "")[5:10].replace("-", "/")
        L.append(f"{i}. {x.get('점수')}점 {x.get('공고명')} — {_cut(x.get('혜택'), 40)} · {x.get('D-day', '')} (마감 {mm})")
        if x.get("근거_원문"):
            L.append(f'   ✔ 근거: "{_cut(x.get("근거_원문"), 60)}"')
        for c in [c for c in (x.get("조건별") or []) if c.get("판정") == "확인 필요"][:2]:
            L.append(f"   △ {c.get('조건')} — {_cut(c.get('이유'), 30)}")
        L.append(f"   🔗 {x.get('링크', '')} · 출처: {x.get('출처', '')}")
        L.append(f"   점수: {x.get('점수식', '')}")
    ex = r.get("제외") or []
    if ex:
        n_ex = (r.get("집계") or {}).get("불충족", len(ex))
        L.append(f"🚫 제외한 공고 ({n_ex}건)")
        for e in ex[:3]:
            L.append(f"- {e.get('공고명')} — ✖ {(e.get('사유') or {}).get('이유', '')}")
        if n_ex > 3:
            L.append(f"- 외 {n_ex - 3}건")
    L.append('💬 이렇게 말해 보세요: "1번 나 돼?" · "2번 서류 뭐 필요해?" · "1번 마감 넣어 줘" · "준비 일정 짜 줘"')
    return "\n".join(L)



def _render_consult(r: dict) -> str:
    """consult_concern 결과를 정해진 모양의 글로(같은 결과 = 같은 답변)."""
    if r.get("위기_안내") is True:
        return "\n".join([str(r.get("안내", ""))] + [f"📞 {c}" for c in r.get("연락처") or []])
    if r.get("오류"):
        return str(r["오류"])
    L = [f"🔎 콕콕 · 기준일 {r.get('기준일', '')} · 고민 상담"]
    p = r.get("프로필") if isinstance(r.get("프로필"), dict) else {}
    parts = [p.get("school"), f"{p['grade']}학년" if p.get("grade") else None, p.get("status"),
             f"만 {p['age']}세" if p.get("age") else None, f"{p['residence']} 거주" if p.get("residence") else None,
             p.get("major"), " · ".join(p.get("interests") or []) or None]
    parts = [x for x in parts if x]
    if parts:
        L.append("👤 알아들은 정보: " + " · ".join(parts))
    for blk in r.get("필요별") or []:
        L.append(f"💭 읽은 고민: {blk.get('필요', '')} (읽은 말: {', '.join(blk.get('읽은_말') or [])})")
        if blk.get("고른_이유"):
            L.append(str(blk["고른_이유"]))
        items = blk.get("공고") or []
        L.append(f"📌 지원 가능 {len(items)}건 (자격 판정을 통과한 공고만)")
        for i, x in enumerate(items, 1):
            mm = str(x.get("마감") or "")[5:10].replace("-", "/")
            L.append(f"{i}. {x.get('점수')}점 {x.get('공고명')} ({x.get('분야', '')}) — {_cut(x.get('혜택'), 40)} · {x.get('D-day', '')} (마감 {mm}) · {x.get('판정', '')}")
        for m in blk.get("공고_밖의_방법") or []:
            L.append(f"   ➕ {m}")
    L.append('💬 이렇게 말해 보세요: "1번 나 돼?" · "1번 서류 뭐 필요해?" · "1번 마감 넣어 줘"')
    return "\n".join(L)


_WANT_WORDS = ("인턴", "장학금", "공모전", "대외활동", "지원사업", "지원금", "교육")
_Q_STOP = {"체험형", "청년", "대학생", "교내", "교외", "국가", "근로", "공공기관", "기업", "관련", "분야", "쪽", "위주", "같은", "다른", "모든", "아무",
           "방학", "동계", "하계", "단기", "장기", "유급", "무급", "지역", "전국", "국내", "해외", "온라인", "이번", "요즘", "지금", "올해", "내년"}
_Q_TAIL = ("요", "고", "서", "데", "는", "은", "이", "가", "을", "를", "에", "도", "만", "랑", "와", "과", "나", "의", "로", "한", "할", "된", "던", "게", "지", "면", "다", "줘")
_CORPUS = None


def _missing_specific(intro: str, prof) -> str:
    """'병원 인턴'처럼 찾는 종류 앞에 붙은 세부 말이 공고 데이터 어디에도 없으면, 그 사실을 먼저 알린다(추천·순서는 바꾸지 않음)."""
    global _CORPUS
    t = str(intro or "")
    if not t.strip():
        return ""
    if _CORPUS is None:
        _CORPUS = {}
        for o in engine.OPPS:
            _CORPUS[o.get("category", "")] = _CORPUS.get(o.get("category", ""), "") + json.dumps(o, ensure_ascii=False)
    p = prof if isinstance(prof, dict) else {}
    known = {str(x) for x in (p.get("interests") or [])} | {str(p.get(k) or "") for k in ("residence", "school", "major", "school_region", "residence_local")}
    out = []
    for m in re.finditer(r"([가-힣A-Za-z]{2,10})\s*(" + "|".join(_WANT_WORDS) + r")", t):
        q, w = m.group(1), m.group(2)
        if q in _Q_STOP or q in _WANT_WORDS or q.endswith(_Q_TAIL) or re.search(r"학년|학과|학부|대학|살$", q):
            continue
        if any(q in k or k in q for k in known if k):
            continue
        cat = {"인턴": "인턴", "장학금": "장학금", "공모전": "공모전", "대외활동": "공모전"}.get(w, "지원사업")
        if q in _CORPUS.get(cat, "") or q.upper() in _CORPUS.get(cat, ""):
            continue
        if (q, w) not in out:
            out.append((q, w))
    if not out:
        return ""
    names = "·".join(f"'{q} {w}'" for q, w in out[:2])
    return f"{names}에 딱 맞는 공고는 지금 데이터에 없어요. 대신 자격이 맞는 다른 공고를 보여 드려요."


def _empty_profile(p) -> bool:
    return p is None or p == {} or p == [] or (isinstance(p, str) and not p.strip())


def _profile_with_intro(profile, intro: str):
    """intro(자기소개 원문)가 있으면 parse_profile과 같은 규칙으로 해석한다.
    profile이 비어 있으면 해석한 프로필을 쓰고, profile이 함께 와도 빈 항목은 원문 해석값으로 채우고
    관심 분야는 합친다(LLM이 인자를 빠뜨려도 같은 문장이면 같은 결과가 나오게)."""
    intro = str(intro or "").strip()[:500]
    if not intro:
        return profile, None
    pp = features.parse_profile(intro)
    parsed = pp["프로필"]
    info = {"프로필": parsed, "인식": pp["인식"], "빠진_항목": pp["빠진_항목"],
            "프로필_안내": pp.get("프로필_안내") or pp["안내"]}
    if _empty_profile(profile):
        return parsed, info
    if not isinstance(profile, dict):  # 시연 프로필('A'·'B')은 그대로
        return profile, {"안내": "profile이 함께 와서 profile을 썼어요(intro는 해석하지 않음)."}
    merged = dict(profile)
    for k, v in parsed.items():
        if k == "interests":
            cur = merged.get("interests") or []
            if isinstance(cur, str):
                cur = [cur]
            merged["interests"] = list(dict.fromkeys(list(cur) + list(v or [])))
        elif merged.get(k) in (None, "", [], {}):
            merged[k] = v
    info["프로필"] = merged
    info["안내"] = "profile에 자기소개 원문에서 읽은 빈 항목·관심 분야를 합쳤어요."
    return merged, info


_CAT_WORDS = {"공모전": ("공모전", "경진대회", "대회", "공모"), "장학금": ("장학",), "인턴": ("인턴", "현장실습"),
              "지원사업": ("지원사업", "지원금", "청년 정책", "청년정책", "수당")}


def _intro_category(intro: str, category: str) -> str:
    """자기소개 원문이 있으면 분야를 원문에서 정한다(LLM이 고르는 흔들림 차단).
    원문에 분야가 두 개 이상이거나 없으면 → 전체, 하나 → 그 분야. (원문이 없을 때만 넘어온 category를 쓴다)"""
    t = str(intro or "")
    if not t.strip():
        return category
    hits = [c for c, ws in _CAT_WORDS.items() if any(w in t for w in ws)]
    if len(hits) >= 2:
        return ""
    if len(hits) == 1:
        return hits[0]
    return ""


def _intro_keyword(intro: str, keyword: str) -> str:
    """자기소개 원문이 있으면 keyword는 쓰지 않는다(관심 분야는 원문에서 읽어 정렬에 반영 — LLM이 검색어를 넣고 빼는 흔들림 차단)."""
    return "" if str(intro or "").strip() else keyword


@mcp.tool(title="자격 조건 판정", annotations=ToolAnnotations(title="자격 조건 판정", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
          description=(
    "공고 하나에 대해 사용자가 지원 가능한지 조건별로 판정한다(학적·학년·학위·나이·소속 학교·거주지·학교 소재지·전공·성적·취업 여부·전일근무·응시자격 세부·소득·수혜 후 의무·기타 조건). "
    "특정 공고의 지원 가능 여부 확인에 사용한다. 결과에 조건별 판정, 근거_원문(공고 자격 원문), 점수식이 포함된다. "
    + PROFILE_DOC + " opportunity_id: 공고 id(예 'S03'). today: 비우면 기본 기준일."
))
@_lenient
def check_eligibility(opportunity_id: str, profile: Any = None, today: str = "") -> dict:
    o = engine.BY_ID.get(opportunity_id)
    if not o:
        return {"오류": f"없는 공고 id: {engine.safe_id(opportunity_id)}"}
    p = engine.resolve_profile(profile)
    ch = engine.check(o, p)
    sc = engine.score(o, p, ch["판정"])
    t = engine._today(today)
    return {**engine._brief(o, t), **ch, "점수": sc["점수"], "점수식": sc["식"]}


@mcp.tool(title="공고 검색", annotations=ToolAnnotations(title="공고 검색", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
          description=(
    "공고를 검색한다(판정 없이 목록만). query는 제목·주최·태그·자격 문장에서 찾는다. category로 분야를 거를 수 있다. "
    "분야·키워드 둘러보기에 사용한다. 마감 지난 공고는 제외되고 마감순으로 정렬된다."
))
@_lenient
def search_opportunities(query: str = "", category: str = "", today: str = "") -> list[dict]:
    t = engine._today(today)
    res = []
    for o in engine.OPPS:
        if category and category not in o["category"]:
            continue
        hay = " ".join([o["title"], o["organizer"], o.get("region") or "", " ".join(o.get("tags") or []), o.get("eligibility_text", "")])
        if query and not all(q in hay for q in query.split()):
            continue
        dl = engine._deadline(o)
        if dl and dl.date() < t.date():
            continue
        res.append(engine._brief(o, t))
    return sorted(res, key=lambda r: r["마감"] if r["마감"] != "상시" else "9999")


@mcp.tool(title="공고 상세", annotations=ToolAnnotations(title="공고 상세", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
          description="공고 상세(자격 원문, 조건, 혜택, 제출 방법, 제출 서류, 원문 링크)를 돌려준다. opportunity_id 예: 'C07'.")
@_lenient
def get_opportunity(opportunity_id: str) -> dict:
    return engine.BY_ID.get(opportunity_id) or {"오류": f"없는 공고 id: {engine.safe_id(opportunity_id)}"}


@mcp.tool(title="제출 서류 체크리스트", annotations=ToolAnnotations(title="제출 서류 체크리스트", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
          description=(
    "공고의 제출 서류 체크리스트와 제출 방법을 돌려준다. 결과에는 공고 데이터에 기록된 서류만 포함된다."
))
@_lenient
def document_checklist(opportunity_id: str) -> dict:
    if opportunity_id not in engine.BY_ID:
        return {"오류": f"없는 공고 id: {engine.safe_id(opportunity_id)}"}
    return engine.checklist(opportunity_id)


@mcp.tool(title="마감 일정(캘린더) 만들기", annotations=ToolAnnotations(title="마감 일정(캘린더) 만들기", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
          description=(
    "공고 마감 일정을 캘린더에 넣을 수 있게 만든다: 구글 캘린더 '바로 추가' 링크, .ics 파일 내용(톡캘린더·아이폰·아웃룩 가져오기용), "
    "D-7·D-3·D-1 알림(기준일 이전 알림은 제외). 마감 일정 등록에 사용한다. 결과에 바로 추가 링크와 .ics 내용이 포함된다."
))
@_lenient
def make_calendar_event(opportunity_id: str, reminders_days: list[int] | None = None, today: str = "") -> dict:
    if opportunity_id not in engine.BY_ID:
        return {"오류": f"없는 공고 id: {engine.safe_id(opportunity_id)}"}
    return engine.calendar(opportunity_id, reminders_days, today)


@mcp.tool(title="공유용 브리핑 문구", annotations=ToolAnnotations(title="공유용 브리핑 문구", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
          description=(
    "고른 공고들로 카카오톡 '나에게 보내기'·단톡방 공유에 붙여 넣을 짧은 브리핑 문구를 만든다(점수·공고명·D-day·링크). "
    "공유 문구 작성에 사용한다."
))
@_lenient
def share_briefing(opportunity_ids: list[str], profile: Any = None, today: str = "") -> str | dict:
    ids = list(dict.fromkeys(engine.norm_id(i) for i in (opportunity_ids or []) if i in engine.BY_ID))[:10]
    return engine.briefing(ids, profile, today)


@mcp.tool(title="판정 규칙·시연 프로필", annotations=ToolAnnotations(title="판정 규칙·시연 프로필", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
          description="미리 정의된 시연 프로필 A·B의 내용과 콕 점수 산식·판정 규칙 설명을 돌려준다. 규칙 설명 요청에 사용한다.")
@_lenient
def rules_and_presets() -> dict:
    return {
        "프로필": engine.PRESETS,
        "판정": "조건별로 충족/확인 필요/불충족. 하나라도 불충족이면 제외, 정보가 없으면 확인 필요(추측 금지). 졸업예정자는 '재학' 허용 공고에 포함(제외 명시 공고 빼고). 소득 요건은 항상 확인 필요.",
        "점수": "혜택(최대 금액 구간 8~30) + 선발(인원 구간 5~25, 추첨 +3) + 준비(폼25·짧은 글20·문서12·면접8) + 관심(태그 일치20·'공공기관'처럼 넓은 태그만 일치12·전공무관10·그 밖5) − 확인필요 10",
        "정렬": engine.SORT_RULE,
        "기준일": "today를 비우면 데모 기준일(" + engine.DEMO_TODAY + ")과 오늘(KST) 중 늦은 날. 같은 날 같은 입력이면 같은 결과이고, 이미 마감된 공고는 나오지 않는다.",
        "현재_기본_기준일": engine.base_date().date().isoformat(),
        "공고 수": len(engine.OPPS),
        "버전": VERSION,
    }


# ---------------------------------------------------------------- v1.2 추가 도구
RO = dict(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


@mcp.tool(title="자기소개로 프로필 만들기", annotations=ToolAnnotations(title="자기소개로 프로필 만들기", **RO),
          description=(
    "사용자가 쓴 자기소개 문장(예: '광주 사는 컴공 4학년, 25살, 졸업예정이고 취준 중, AI 관심')을 규칙 코드로 읽어 "
    "판정용 프로필 객체로 바꾼다. 결과에 인식한 항목과 빠진 항목이 포함된다. 결과의 '프로필'은 다른 도구의 profile 인자로 그대로 쓸 수 있다."
))
@_lenient
def parse_profile(text: str) -> dict:
    return features.parse_profile(text)


@mcp.tool(title="고민 상담", annotations=ToolAnnotations(title="고민 상담", **RO),
          description=(
    "사용자가 요즘 힘든 점을 문장으로 말하면(예: '생활비가 빠듯하고 취업도 막막해요') 정해진 단어 규칙으로 필요(생활비·돈, 등록금, 취업·경력, "
    "진로 고민, 실력·포트폴리오, 창업, 지침·쉼, 어학·해외)를 읽고, 필요마다 자격 판정을 통과한 공고와 공고 밖의 방법(학교 상담센터 등)을 돌려준다. "
    "읽은 단어와 고른 이유가 결과에 포함된다. 읽은 필요가 없으면 되묻기 문장을 돌려준다. 위기 표현이 있으면 공고 대신 상담 연락처만 돌려준다. "
    "intro: 자기소개 문장(선택, 500자까지). profile이 비어 있으면 intro에서 읽은 프로필로 판정한다."
))
@_lenient
def consult_concern(concern: str, profile: Any = None, today: str = "", per_need: Any = 3, intro: str = "") -> dict:
    prof, info = _profile_with_intro(profile, intro)
    r = features.consult(concern, prof, today, per_need)
    return {"표시용_답변": _render_consult(r), **r, **({"자기소개_해석": info} if info else {})}


@mcp.tool(title="내 일정 말로 넣기", annotations=ToolAnnotations(title="내 일정 말로 넣기", **RO),
          description=(
    "사용자가 말한 일정(예: '12월 15일 오후 2시 한전 면접', '다음 주 금요일까지 서류 제출', '18일 2차 발표')을 규칙 코드로 읽어 "
    "날짜·시각·종류(면접/시험/서류 마감/결과 발표/기타)·알림 일수를 정리하고 확인 문장과 구글 캘린더 추가 링크를 돌려준다. "
    "서버에 저장하지 않는다. 날짜를 못 읽으면 되묻기 문장을, 오전·오후가 애매하면 주의 문장을 돌려준다."
))
@_lenient
def add_my_schedule(text: str, today: str = "") -> dict:
    return features.parse_schedule(text, today)


@mcp.tool(title="놓친 결과 메일 확인", annotations=ToolAnnotations(title="놓친 결과 메일 확인", readOnlyHint=True,
          destructiveHint=False, idempotentHint=True, openWorldHint=True),
          description=(
    "지원 결과·면접·검사 응시·서류 보완 메일을 규칙으로 골라 '안 읽은 결과·할 일'을 먼저 보여 준다. 광고와 내가 보낸 메일은 뺀다. "
    "mail_text에 메일 제목·내용을 붙여 넣으면 그것을 분류한다. owner_code를 주면 연결된 메일함 주인 본인의 Gmail을 읽기 전용으로 "
    "최근 days일 확인한다(제목·보낸 사람·날짜·미리보기만, 저장하지 않음). 합격 여부는 단정하지 않고 메일을 열어 확인하라고 안내한다."
))
@_lenient
def check_mail_results(mail_text: str = "", owner_code: str = "", days: Any = 14, today: str = "") -> dict:
    if owner_code:
        try:
            g = integrations.gmail_recent(owner_code, _int(days, 14))
        except Exception as e:  # noqa: BLE001
            return {"오류": f"메일 확인 실패: {str(e)[:120]}"}
        if "메일" not in g:
            return g
        r = features.mail_results(g["메일"], today=today)
        r["출처"] = f"연결된 Gmail 최근 {g['기간_일']}일(읽기 전용)"
        return r
    if not str(mail_text).strip():
        return {"안내": "결과 메일 제목이나 내용을 붙여 넣어 주세요. 여러 통이면 빈 줄로 나눠 주세요."}
    r = features.mail_results(str(mail_text)[:6000], today=today)
    r["출처"] = "붙여 넣은 메일"
    return r


@mcp.tool(title="공고 비교", annotations=ToolAnnotations(title="공고 비교", **RO),
          description=(
    "공고 2~5개를 같은 기준(판정·콕 점수·혜택·선발 인원·준비 방식·예상 준비 시간·마감·걸리는 조건)으로 나란히 비교한다. "
    "여러 공고 중 고르는 요청에 사용한다. " + PROFILE_DOC + " opportunity_ids: 공고 id 목록."
))
@_lenient
def compare_opportunities(opportunity_ids: list[str], profile: Any = None, today: str = "") -> dict:
    return features.compare(opportunity_ids, profile, today)


@mcp.tool(title="지원 준비 일정표", annotations=ToolAnnotations(title="지원 준비 일정표", **RO),
          description=(
    "고른 공고들(비우면 추천 상위 8건)의 마감에서 거꾸로 계산해 공고별 착수 권장일, 주별 예상 준비 시간, 과부하 주 경고를 만든다. "
    "준비 시간은 신청 폼 1·짧은 글 3·서류 8·면접 12시간 고정값. hours_per_week: 한 주에 쓸 수 있는 시간(기본 10). "
    + PROFILE_DOC
))
@_lenient
def plan_applications(opportunity_ids: list[str] | None = None, profile: Any = None, today: str = "",
                      hours_per_week: Any = 10) -> dict:
    return features.plan(opportunity_ids, profile, today, hours_per_week)


@mcp.tool(title="자격 문의 메일 초안", annotations=ToolAnnotations(title="자격 문의 메일 초안", **RO),
          description=(
    "판정이 '확인 필요'인 조건들을 모아 주최 측에 보낼 문의 메일 제목·본문 초안을 만든다(보내지는 않는다). "
    "결과에 확인할 조건 목록과 근거 원문, 원문 링크가 포함된다. " + PROFILE_DOC + " sender_name: 서명에 쓸 이름(선택)."
))
@_lenient
def draft_inquiry(opportunity_id: str, profile: Any = None, sender_name: str = "") -> dict:
    return features.inquiry(opportunity_id, profile, str(sender_name or "")[:20])


@mcp.tool(title="임박 마감 알림", annotations=ToolAnnotations(title="임박 마감 알림", **RO),
          description=(
    "within_days일(기본 7) 안에 마감되는 지원 가능 공고만 골라 알림 문구와 함께 돌려준다. 매일·매주 마감 알림 요청에 사용한다. " + PROFILE_DOC
))
@_lenient
def due_soon(profile: Any = None, within_days: Any = 7, today: str = "") -> dict:
    return features.due_soon(profile, within_days, today)


@mcp.tool(title="공고 원문 실시간 확인", annotations=ToolAnnotations(title="공고 원문 실시간 확인", readOnlyHint=True,
          destructiveHint=False, idempotentHint=True, openWorldHint=True),
          description=(
    "저장된 공고의 원문 페이지에 지금 접속해 제목 단어 일치, 마감일 표기, '마감' 문구 여부를 확인한다. "
    "저장 정보가 아직 유효한지 확인하는 요청에 사용한다. 결과에 접속 상태와 판단이 포함된다."
))
@_lenient
def verify_source(opportunity_id: str) -> dict:
    return integrations.verify_source(opportunity_id)


@mcp.tool(title="온통청년 청년정책 실시간 검색", annotations=ToolAnnotations(title="온통청년 청년정책 실시간 검색", readOnlyHint=True,
          destructiveHint=False, idempotentHint=True, openWorldHint=True),
          description=(
    "한국고용정보원 온통청년 청년정책 API로 정부·지자체 청년정책(주거·일자리·금융·교육·복지)을 실시간 검색한다. "
    "keyword: 정책명 검색어, region: 지역명(선택), age: 만 나이(선택, 대상 연령 밖 정책 제외), page_size: 최대 30. "
    "내장 공고에 없는 청년정책 조회에 사용한다. 서버에 API 키가 없으면 '미연결' 안내가 결과로 온다."
))
@_lenient
def youth_policy_search(keyword: str = "", region: str = "", age: Any = None, page_size: Any = 10) -> dict:
    return integrations.youth_policies(keyword, region, age, page_size)


@mcp.tool(title="카카오톡 나에게 보내기", annotations=ToolAnnotations(title="카카오톡 나에게 보내기", readOnlyHint=False,
          destructiveHint=False, idempotentHint=False, openWorldHint=True),
          description=(
    "외부로 메시지를 보내는 도구다. 공고 id 목록(최대 5개)으로 서버가 브리핑 문구(점수·공고명·D-day·링크)를 직접 만들어, "
    "콕콕 운영자의 시연용 카카오 계정 '나와의 채팅'으로 카드형 메시지를 보낸다(사용자 본인 카톡이 아님, 원문 버튼 포함). 임의 문구나 임의 링크는 받지 않는다. "
    "전송은 분당 3회·하루 30회로 제한된다. 키가 없거나 한도에 걸리면 보내지 않고 상태와 문구를 돌려준다. "
    "opportunity_ids: 공고 id 목록. " + PROFILE_DOC
))
@_lenient
def send_kakao_memo(opportunity_ids: list[str], profile: Any = None, today: str = "") -> dict:
    return integrations.kakao_memo(opportunity_ids, profile, today)


# ---------------------------------------------------------------- 웹 화면 + 프록시
# 원래 필수였던 인자는 도구 설명에 계속 '필수'로 보여 준다(빠져도 실패 대신 안내를 돌려준다).
for _t in mcp._tool_manager.list_tools():
    _req = getattr(_t.fn, "_required", [])
    if _req:
        _t.parameters["required"] = _req


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request):
    return JSONResponse({"status": "ok", "opportunities": len(engine.OPPS), "demo_today": engine.DEMO_TODAY, "base_date": engine._today("").date().isoformat(),
                         "version": VERSION, "tools": len(mcp._tool_manager.list_tools()),
                         "agent_configured": bool(os.environ.get("AGENT_URL") and os.environ.get("AGENT_API_KEY")),
                         "youth_api": bool(os.environ.get("YOUTH_API_KEY")),
                         "kakao": bool(os.environ.get("KAKAO_JSON") or (os.environ.get("KAKAO_REST_API_KEY") and os.environ.get("KAKAO_REFRESH_TOKEN")))})


@mcp.custom_route("/", methods=["GET"])
async def index(_: Request):
    path = os.path.join(WEB_DIR, "index.html")
    if os.path.exists(path):
        return FileResponse(path, media_type="text/html; charset=utf-8")
    return PlainTextResponse("kokkok mcp server")


STATIC_FILES = {"icon.png", "favicon.png", "contest.png", "scholar.png", "intern.png", "support.png"}


@mcp.custom_route("/static/{name}", methods=["GET"])
async def static_file(request: Request):
    name = request.path_params.get("name", "")
    path = os.path.join(WEB_DIR, "static", name)
    if name in STATIC_FILES and os.path.exists(path):
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})
    return PlainTextResponse("not found", status_code=404)


@mcp.custom_route("/calendar", methods=["GET"])
async def calendar_page(_: Request):
    path = os.path.join(WEB_DIR, "calendar.html")
    return FileResponse(path, media_type="text/html; charset=utf-8") if os.path.exists(path) else PlainTextResponse("not found", status_code=404)


@mcp.custom_route("/api/calendar", methods=["GET"])
async def api_calendar(request: Request):
    q = request.query_params
    return JSONResponse(features.calendar_items(features.profile_from_query(q), str(q.get("category", ""))[:10], str(q.get("today", ""))[:10]))


@mcp.custom_route("/calendar.ics", methods=["GET"])
async def calendar_ics(request: Request):
    from starlette.responses import Response
    q = request.query_params
    body = features.calendar_ics(features.profile_from_query(q), str(q.get("category", ""))[:10], str(q.get("today", ""))[:10])
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'inline; filename="kokkok.ics"', "Cache-Control": "no-cache"})


@mcp.custom_route("/api/universities", methods=["GET"])
async def api_universities(_: Request):
    """웹 화면 학교 검색(자동완성)용: 정식 이름·소재 시도·줄임말."""
    import schools
    return JSONResponse([{"name": u["name"], "region": u.get("region"), "aliases": [a for a in (u.get("aliases") or [])][:6]}
                         for u in schools.UNIVS])


@mcp.custom_route("/api/opportunities", methods=["GET"])
async def api_opps(_: Request):
    return JSONResponse([engine._brief(o, engine._today("")) | {"id": o["id"]} for o in engine.OPPS])


_HITS: dict[str, list[float]] = {}
_ALL: list[float] = []
CHAT_PER_MIN, CHAT_PER_DAY, CHAT_GLOBAL_PER_MIN = 10, 150, 60


def _allow(ip: str) -> bool:
    """IP당 분당 10·하루 150, 서버 전체 분당 60. 오래된 기록은 지운다(메모리 무한 증가 방지)."""
    import time
    now = time.time()
    _ALL[:] = [x for x in _ALL if now - x < 60]
    if len(_ALL) >= CHAT_GLOBAL_PER_MIN:
        return False
    if len(_HITS) > 5000:
        for k in [k for k, v in _HITS.items() if not v or now - v[-1] > 86400]:
            _HITS.pop(k, None)
    h = [x for x in _HITS.get(ip, []) if now - x < 86400]
    if len([x for x in h if now - x < 60]) >= CHAT_PER_MIN or len(h) >= CHAT_PER_DAY:
        _HITS[ip] = h
        return False
    h.append(now)
    _HITS[ip] = h
    _ALL.append(now)
    return True


def _client_ip(request: Request) -> str:
    """X-Forwarded-For의 '마지막' 값(우리 앞 프록시가 붙인 값)을 쓴다. 첫 값은 사용자가 마음대로 바꿀 수 있어 쓰지 않는다."""
    import ipaddress
    peer = request.client.host if request.client else "?"
    try:
        behind_proxy = ipaddress.ip_address(peer).is_private or ipaddress.ip_address(peer).is_loopback
    except ValueError:
        behind_proxy = False
    if not behind_proxy:  # 프록시 없이 직접 붙은 요청은 헤더를 믿지 않는다
        return peer
    cf = (request.headers.get("cf-connecting-ip") or "").strip()  # Cloudflare 터널 뒤: Cloudflare가 넣는 실제 접속 IP
    if cf:
        return cf[:64]
    hops = [x.strip() for x in (request.headers.get("x-forwarded-for") or "").split(",") if x.strip()]
    return hops[-1][:64] if hops else peer


# ---- /api/chat: 에이전트 호출은 오래 걸릴 수 있어(20~120초) 작업으로 돌리고, 한 요청은 최대 25초만 붙잡는다.
# Cloudflare 등 프록시의 응답 대기 한도(약 100초)를 넘지 않도록, 25초 안에 끝나지 않으면 202 + job으로 돌려주고
# 화면은 GET /api/chat/result?job=... 로 이어서 기다린다(같은 결과를 그대로 받는다).
CHAT_WAIT_S = 25
_JOBS: dict[str, dict] = {}


async def _agent_call(url: str, key: str, payload: dict) -> tuple[int, dict]:
    try:
        async with httpx.AsyncClient(timeout=180) as c:
            r = await c.post(url, json=payload, headers={"x-api-key": key, "Content-Type": "application/json"})
    except httpx.TimeoutException:
        return 504, {"error": "에이전트 응답 시간이 초과됐습니다. 잠시 뒤 다시 시도해 주세요."}
    except httpx.HTTPError as e:
        return 502, {"error": f"에이전트 연결 오류: {type(e).__name__}"}
    try:
        data = r.json()
        text = data["outputs"][0]["outputs"][0]["results"]["message"]["text"]
    except Exception:
        return 502, {"error": f"에이전트 응답 오류 {r.status_code}"}
    return 200, {"text": text, "session_id": data.get("session_id")}


def _gc_jobs():
    now = time.time()
    for k in [k for k, v in _JOBS.items() if now - v["t"] > 600]:
        _JOBS.pop(k, None)


async def _wait_job(jid: str) -> JSONResponse:
    job = _JOBS.get(jid)
    if not job:
        return JSONResponse({"error": "작업을 찾을 수 없어요. 다시 물어봐 주세요."}, status_code=404)
    try:
        code, body = await asyncio.wait_for(asyncio.shield(job["task"]), timeout=CHAT_WAIT_S)
    except asyncio.TimeoutError:
        return JSONResponse({"pending": True, "job": jid}, status_code=202)
    except Exception as e:  # 작업 안 예외는 안내로
        _JOBS.pop(jid, None)
        return JSONResponse({"error": f"에이전트 호출 오류: {type(e).__name__}"}, status_code=502)
    _JOBS.pop(jid, None)
    return JSONResponse(body, status_code=code)


CURRENT_AGENT_URL = "https://kokkok-92b50a.agent.be-myagent.ai/agent/v1/run"  # Agent 릴리즈 v1.8 (2026-12-09 배포)


@mcp.custom_route("/api/chat", methods=["POST"])
async def api_chat(request: Request):
    url = os.environ.get("AGENT_URL")
    if url and ("kokkok-9a51df" in url or "kokkok-b7a477" in url):  # 옛 운영 릴리즈(v1.0, 샘플) 주소면 현재 운영 릴리즈로 — 주소는 비밀값이 아님
        url = CURRENT_AGENT_URL
    key = os.environ.get("AGENT_API_KEY")
    if not url or not key or os.environ.get("KOKKOK_NO_EXTERNAL"):
        return JSONResponse({"error": "에이전트 연결 설정이 없어 데모 모드로만 동작합니다."}, status_code=503)
    ip = _client_ip(request)
    if not _allow(ip):
        return JSONResponse({"error": f"요청이 많아요. 1분에 {CHAT_PER_MIN}번까지 물어볼 수 있어요."}, status_code=429)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
    except Exception:
        return JSONResponse({"error": "요청 형식이 올바르지 않습니다."}, status_code=400)
    msg = str(body.get("message", "")).strip()[:2000]
    if not msg:
        return JSONResponse({"error": "메시지가 비어 있습니다."}, status_code=400)
    payload: dict[str, Any] = {"input_value": msg, "input_type": "chat", "output_type": "chat"}
    sid = str(body.get("session_id") or "")
    if sid and len(sid) <= 64 and sid.replace("-", "").isalnum():
        payload["session_id"] = sid
    _gc_jobs()
    if len(_JOBS) > 200:
        return JSONResponse({"error": "지금 질문이 많아요. 잠시 뒤 다시 시도해 주세요."}, status_code=429)
    jid = uuid.uuid4().hex
    _JOBS[jid] = {"task": asyncio.ensure_future(_agent_call(url, key, payload)), "t": time.time()}
    return await _wait_job(jid)


@mcp.custom_route("/api/chat/result", methods=["GET"])
async def api_chat_result(request: Request):
    jid = str(request.query_params.get("job", ""))[:64]
    return await _wait_job(jid)


def main():
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()

"""콕콕 외부 연동 — 키는 환경 변수(빌더 MCP 시크릿)로만 받는다. 키가 없으면 동작 대신 안내를 돌려준다.

- 온통청년 청년정책 API(한국고용정보원): YOUTH_API_KEY
- 카카오톡 '나에게 보내기'(카카오 디벨로퍼스): KAKAO_REST_API_KEY, KAKAO_REFRESH_TOKEN, (선택) KAKAO_CLIENT_SECRET
- 공고 원문 실시간 확인: 키 불필요
"""
from __future__ import annotations

import json
import os
import re
import time

import httpx

import engine

UA = {"User-Agent": "Mozilla/5.0 (compatible; kokkok-mcp/1.2; +https://github.com/gwondev/kokkok-mcp)"}
YOUTH_URL = "https://www.youthcenter.go.kr/go/ythip/getPlcy"


# ---------------------------------------------------------------- 온통청년 청년정책
def _ymd(s: str | None) -> str | None:
    s = (s or "").strip()
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if re.fullmatch(r"\d{8}", s) else (s or None)


def youth_policies(keyword: str = "", region: str = "", age: int | None = None, page_size: int = 10) -> dict:
    keyword, region = str(keyword or "")[:50], str(region or "")[:20]
    age = engine._num(age, int) if age is not None else None
    page_size = engine._num(page_size, int) or 10
    key = os.environ.get("YOUTH_API_KEY")
    if not key:
        return {"상태": "미연결", "안내": "온통청년 API 키(YOUTH_API_KEY)가 서버에 설정되지 않아 실시간 정책 검색을 할 수 없다. "
                "내장 공고는 recommend·search_opportunities로 조회할 수 있다.", "출처": "https://www.youthcenter.go.kr"}
    params = {"apiKeyNm": key, "pageNum": 1, "pageSize": max(1, min(int(page_size or 10), 30)), "rtnType": "json"}
    if keyword:
        params["plcyNm"] = keyword[:50]
    try:
        r = httpx.get(YOUTH_URL, params=params, headers=UA, timeout=12)
        data = r.json()
    except Exception as e:  # noqa: BLE001
        return {"상태": "오류", "안내": f"온통청년 API 호출 실패({type(e).__name__}). 잠시 뒤 다시 시도한다."}
    res = data.get("result") or {}
    items = res.get("youthPolicyList") or data.get("youthPolicyList") or []
    if not items and keyword:  # 정책명에 없으면 키워드 필드로 재시도
        params.pop("plcyNm", None)
        params["plcyKywdNm"] = keyword[:50]
        try:
            items = (httpx.get(YOUTH_URL, params=params, headers=UA, timeout=12).json().get("result") or {}).get("youthPolicyList") or []
        except Exception:  # noqa: BLE001
            items = []
    out = []
    for it in items:
        lo = int(it.get("sprtTrgtMinAge") or 0) or None
        hi = int(it.get("sprtTrgtMaxAge") or 0) or None
        if age is not None and ((lo and age < lo) or (hi and age > hi)):
            continue
        org = it.get("sprvsnInstCdNm") or it.get("operInstCdNm") or ""
        if region and region not in (org + (it.get("rgtrInstCdNm") or "") + (it.get("plcyNm") or "")) and it.get("zipCd") and len(str(it.get("zipCd"))) < 6:
            continue
        out.append({"정책번호": it.get("plcyNo"), "정책명": it.get("plcyNm"), "분야": "/".join(x for x in (it.get("lclsfNm"), it.get("mclsfNm")) if x),
                    "주관기관": org, "지원내용": (it.get("plcySprtCn") or "")[:200], "대상연령": f"{lo or ''}~{hi or ''}세" if (lo or hi) else "제한 없음/확인 필요",
                    "신청기간": it.get("aplyYmd") or "상시/확인 필요", "사업기간": " ~ ".join(x for x in (_ymd(it.get("bizPrdBgngYmd")), _ymd(it.get("bizPrdEndYmd"))) if x),
                    "추가자격": (it.get("addAplyQlfcCndCn") or "")[:200], "신청링크": it.get("aplyUrlAddr") or it.get("refUrlAddr1"),
                    "원문": f"https://www.youthcenter.go.kr/youthPolicy/ythPlcyTotalSearch/ythPlcyDetail/{it.get('plcyNo')}" if it.get("plcyNo") else None})
    return {"상태": "연결", "출처": "온통청년(한국고용정보원) 청년정책 API — 실시간", "건수": len(out), "정책": out,
            "참고": "온통청년 정책은 소득·지역 세부 요건이 많아 판정은 '확인 필요'로 보고 원문을 확인한다."}


def _json_env(name: str) -> dict:
    try:
        v = json.loads(os.environ.get(name) or "{}")
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


# ---------------------------------------------------------------- 카카오톡 나에게 보내기
_TOKEN: dict = {"v": None, "exp": 0.0}


def _kakao_token() -> str | None:
    if os.environ.get("KOKKOK_NO_EXTERNAL"):  # 외부 전송을 끈 배포: 키가 있어도 보내지 않고 '연결 설정 없음' 안내만
        return None
    if _TOKEN["v"] and time.time() < _TOKEN["exp"] - 60:
        return _TOKEN["v"]
    kj = _json_env("KAKAO_JSON")  # 시크릿 칸 절약용: {"rest_api_key","refresh_token","client_secret"} 하나로 받기
    rest = kj.get("rest_api_key") or os.environ.get("KAKAO_REST_API_KEY")
    refresh = kj.get("refresh_token") or os.environ.get("KAKAO_REFRESH_TOKEN")
    secret = kj.get("client_secret") or os.environ.get("KAKAO_CLIENT_SECRET")
    if not rest or not refresh:
        return None
    form = {"grant_type": "refresh_token", "client_id": rest, "refresh_token": refresh}
    if secret:
        form["client_secret"] = secret
    r = httpx.post("https://kauth.kakao.com/oauth/token", data=form, timeout=10)
    j = r.json()
    if "access_token" not in j:
        raise RuntimeError(j.get("error_description") or j.get("error") or f"HTTP {r.status_code}")
    _TOKEN["v"], _TOKEN["exp"] = j["access_token"], time.time() + int(j.get("expires_in", 3600))
    return _TOKEN["v"]


IMG_BASE = os.environ.get("KOKKOK_IMG_BASE", "https://raw.githubusercontent.com/gwondev/kokkok-mcp/main/static")
CAT_IMG = {"공모전": "contest", "장학금": "scholar", "인턴": "intern", "지원사업": "support"}


def list_template(ids: list[str], profile=None, today: str = "") -> dict:
    """카카오 리스트 템플릿: 헤더 + 공고 카드 최대 3개(썸네일·점수·D-day·혜택) + 버튼."""
    t = engine._today(today)
    p = engine.resolve_profile(profile)
    items = []
    for i in ids[:3]:
        o = engine.BY_ID[i]
        ch = engine.check(o, p)
        sc = engine.score(o, p, ch["판정"])
        b = engine._brief(o, t)
        mark = "✔" if ch["판정"] == "충족" else "△"
        items.append({"title": f"{sc['점수']}점 {o['title']}"[:60],
                      "description": f"{mark} {b['D-day']} · {o['benefit_text']}"[:60],
                      "image_url": f"{IMG_BASE}/{CAT_IMG.get(o['category'], 'contest')}.png",
                      "image_width": 400, "image_height": 400,
                      "link": {"web_url": o["url"], "mobile_web_url": o["url"]}})
    first = engine.BY_ID[ids[0]]["url"]
    more = f" 외 {len(ids) - 3}건" if len(ids) > 3 else ""
    return {"object_type": "list", "header_title": f"콕콕 · 지원 가능한 공고 {len(ids)}건{more} ({t.month}/{t.day} 기준)"[:200],
            "header_link": {"web_url": first, "mobile_web_url": first}, "contents": items,
            "buttons": [{"title": "1번 공고 원문 보기", "link": {"web_url": first, "mobile_web_url": first}}]}


_SENT: list[float] = []
KAKAO_PER_MIN, KAKAO_PER_DAY = 3, 30


def kakao_memo(opportunity_ids: list[str], profile=None, today: str = "") -> dict:
    """공고 id 목록으로 서버가 직접 브리핑 문구를 만들어 보낸다(임의 문구·임의 링크는 보내지 않는다)."""
    ids = list(dict.fromkeys(engine.norm_id(i) for i in (opportunity_ids or []) if i in engine.BY_ID))[:5]
    if not ids:
        return {"상태": "보내지 않음", "안내": "보낼 공고 id가 없거나 모두 없는 id다."}
    text = engine.briefing(ids, profile, today)
    link = engine.BY_ID[ids[0]]["url"]
    if os.environ.get("KAKAO_ENABLED", "true").lower() in ("0", "false", "no"):
        return {"상태": "꺼짐", "안내": "서버 설정에서 카카오톡 전송이 꺼져 있다.", "보낼_문구": text}
    now = time.time()
    _SENT[:] = [x for x in _SENT if now - x < 86400]
    if len([x for x in _SENT if now - x < 60]) >= KAKAO_PER_MIN or len(_SENT) >= KAKAO_PER_DAY:
        return {"상태": "보내지 않음(전송 한도)", "안내": f"전송은 분당 {KAKAO_PER_MIN}회·하루 {KAKAO_PER_DAY}회까지다.", "보낼_문구": text}
    try:
        tok = _kakao_token()
    except Exception as e:  # noqa: BLE001
        return {"상태": "오류", "안내": f"카카오 토큰 갱신 실패: {str(e)[:120]}", "보낼_문구": text}
    if not tok:
        return {"상태": "미연결", "안내": "서버에 카카오 연동 키가 없어 보내지 않았다. 문구를 카카오톡에 붙여 넣으면 된다.", "보낼_문구": text}
    tmpl = list_template(ids, profile, today)
    try:
        r = httpx.post("https://kapi.kakao.com/v2/api/talk/memo/default/send",
                       headers={"Authorization": f"Bearer {tok}"},
                       data={"template_object": json.dumps(tmpl, ensure_ascii=False)}, timeout=10)
        ok = r.status_code == 200 and r.json().get("result_code") == 0
    except Exception as e:  # noqa: BLE001
        return {"상태": "오류", "안내": f"카카오톡 전송 실패({type(e).__name__})", "보낼_문구": text}
    if ok:
        _SENT.append(now)
    return {"상태": "전송 완료" if ok else "전송 실패", "받는_곳": "콕콕 운영자 시연 계정의 '나와의 채팅'(사용자 본인 카톡이 아님) — 본인 카톡으로 받으려면 아래 브리핑 문구를 복사해 보내세요",
            "보낸_공고": ids, "형식": "카카오 리스트 메시지(공고 최대 3개 카드 + 원문 버튼)", "미리보기_문구": text}


# ---------------------------------------------------------------- 원문 실시간 확인
DATE_PATS = [r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", r"(\d{1,2})\s*[.\/월]\s*(\d{1,2})\s*일?"]


def verify_source(opportunity_id: str) -> dict:
    o = engine.BY_ID.get(opportunity_id)
    if not o:
        return {"오류": f"없는 공고 id: {engine.safe_id(opportunity_id)}"}
    dl = engine._deadline(o)
    words = [w for w in re.split(r"[\s·()\[\]「」『』<>,]+", o["title"]) if len(w) >= 2 and not w.isdigit()][:6]
    try:
        with httpx.Client(headers=UA, timeout=10, follow_redirects=True, max_redirects=3) as c:
            with c.stream("GET", o["url"]) as r:
                host = r.url.host or ""
                if host in ("localhost",) or host.startswith(("127.", "10.", "192.168.", "169.254.")) or host.endswith(".internal"):
                    return {"공고명": o["title"], "원문": o["url"], "접속": "차단(내부 주소로 이동)", "판단": "원문 확인 필요"}
                buf = b""
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > 1_000_000:
                        break
                html = buf.decode(r.encoding or "utf-8", errors="ignore")
    except Exception as e:  # noqa: BLE001
        return {"공고명": o["title"], "원문": o["url"], "접속": f"실패({type(e).__name__})",
                "판단": "원문 사이트에 접속하지 못했다. 저장된 정보(" + (o.get("source_checked") or "") + " 확인)를 기준으로 안내하고 원문 확인을 권한다."}
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    hit = [w for w in words if w in text]
    dl_found = None
    if dl:
        cands = {dl.strftime("%Y.%m.%d"), dl.strftime("%Y-%m-%d"), dl.strftime("%Y. %m. %d"), f"{dl.month}월 {dl.day}일",
                 f"{dl.month}.{dl.day}", f"{dl.month:02d}.{dl.day:02d}", f"{dl.year}년 {dl.month}월 {dl.day}일"}
        dl_found = any(c in text for c in cands)
    ratio = len(hit) / max(1, len(words))
    closed = bool(re.search(r"접수\s*마감|모집\s*마감|마감되었|종료된\s*(?:공고|모집)", text))
    verdict = ("원문 일치" if ratio >= 0.5 and (dl_found or dl is None) else
               "제목 일치·마감일 표기 확인 필요" if ratio >= 0.5 else "원문 내용 확인 필요(페이지 구조상 자동 확인 불가)")
    return {"공고명": o["title"], "원문": str(r.url), "접속": f"HTTP {r.status_code}", "제목_단어_일치": f"{len(hit)}/{len(words)}",
            "마감일_표기_발견": dl_found, "마감_문구_감지": closed, "판단": verdict + (" · 페이지에 '마감' 문구가 있어 조기 마감 여부를 확인한다" if closed else ""),
            "저장된_마감": o.get("deadline"), "저장_확인일": o.get("source_checked")}


# ---------------------------------------------------------------- Gmail(소유자 본인 메일함, 읽기 전용)
# GOOGLE_OAUTH_JSON = {"client_id","client_secret","refresh_token","owner_code"} 시크릿 하나.
# 메일함 주인만 owner_code로 열 수 있다. 제목·보낸 사람·날짜·미리보기만 읽고 저장하지 않는다.
_G = {"v": None, "exp": 0.0}
_FAIL: list[float] = []
GMAIL_QUERY = "newer_than:{d}d -in:sent -category:promotions (결과 OR 합격 OR 면접 OR 발표 OR 선발 OR 응시 OR 전형 OR 진출 OR 증빙 OR 접수)"


def _g_token(cfg: dict) -> str:
    if _G["v"] and time.time() < _G["exp"] - 60:
        return _G["v"]
    r = httpx.post("https://oauth2.googleapis.com/token", timeout=10, data={
        "grant_type": "refresh_token", "client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
        "refresh_token": cfg["refresh_token"]})
    j = r.json()
    if "access_token" not in j:
        raise RuntimeError(j.get("error_description") or j.get("error") or f"HTTP {r.status_code}")
    _G["v"], _G["exp"] = j["access_token"], time.time() + int(j.get("expires_in", 3600))
    return _G["v"]


def gmail_recent(owner_code: str, days: int = 14) -> dict:
    import hmac
    cfg = _json_env("GOOGLE_OAUTH_JSON")
    if not all(cfg.get(k) for k in ("client_id", "client_secret", "refresh_token", "owner_code")):
        return {"연결": False, "안내": "메일 자동 확인이 연결되지 않았어요. 결과 메일 제목이나 내용을 붙여 넣으면 같은 규칙으로 확인해 드려요."}
    now = time.time()
    _FAIL[:] = [x for x in _FAIL if now - x < 3600]
    if len(_FAIL) >= 5:
        return {"연결": True, "오류": "확인 코드가 여러 번 틀려 1시간 동안 메일 확인을 막았어요."}
    if not hmac.compare_digest(str(owner_code or ""), str(cfg["owner_code"])):
        _FAIL.append(now)
        return {"연결": True, "오류": "메일함 주인 확인 코드가 맞지 않아요. 메일 확인은 메일함 주인만 할 수 있어요."}
    d = min(max(1, int(days or 14)), 60)
    tok = _g_token(cfg)
    h = {"Authorization": f"Bearer {tok}"}
    base = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    lst = httpx.get(base, headers=h, params={"q": GMAIL_QUERY.format(d=d), "maxResults": 30}, timeout=10).json()
    out = []
    for m in lst.get("messages", [])[:30]:
        j = httpx.get(f"{base}/{m['id']}", headers=h, timeout=10,
                      params=[("format", "metadata"), ("metadataHeaders", "Subject"), ("metadataHeaders", "From"), ("metadataHeaders", "Date")]).json()
        hd = {x["name"]: x["value"] for x in j.get("payload", {}).get("headers", [])}
        out.append({"subject": hd.get("Subject", ""), "sender": hd.get("From", ""), "date": hd.get("Date", ""),
                    "snippet": j.get("snippet", ""), "unread": "UNREAD" in (j.get("labelIds") or []),
                    "viewUrl": f"https://mail.google.com/mail/u/0/#all/{m['id']}"})
    return {"연결": True, "메일": out, "기간_일": d}

"""index.html의 DEMO_DATA(?demo=1 오프라인 데모 + '심사위원 3분 체험' 질문)를 현재 engine.py·features.py 결과로 다시 채운다.
사용: python3 tools/build_demo.py                         (기준일 2026-12-08, engine.DEMO_TODAY)
      KOKKOK_BASE_DATE=2026-12-15 python3 tools/build_demo.py  (기획서 예시 열과 같은 날짜로 촬영할 때)
데이터·규칙·체험 질문을 바꾼 뒤 매번 실행한다.

3분 체험 질문은 기획서 빌드(plan/v7/build.py)의 Q1·Q3·Q4·Q5와 같은 문장·같은 규칙으로 만든다.
데모 응답은 LLM이 아니라 아래에서 미리 계산한 엔진 결과를 그대로 보여 준다."""
import json
import os
import re
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("KOKKOK_BASE_DATE", "2026-12-08")
os.environ.setdefault("KOKKOK_ALLOW_PAST", "1")
import engine  # noqa: E402
import features  # noqa: E402

today = os.environ["KOKKOK_BASE_DATE"]
JUDGE_LAST = date(2026, 12, 18)  # 심사 마지막 날 — 질문 5 공고는 이날까지 열려 있어야 한다

# ── 3분 체험 질문(기획서와 같은 문장)
Q1 = "조선대 컴퓨터공학과 4학년이고 2월 졸업예정이에요. 광주 살고 25살, 취업 준비 중이고 AI·데이터에 관심 있어요. 지금 지원할 수 있는 거 골라 줘."
Q3 = "광주 사는 조선대 컴공 4학년, 25살 졸업예정이에요. 요즘 생활비가 빠듯하고 취업도 막막해요."
Q3_CONCERN = "요즘 생활비가 빠듯하고 취업도 막막해요."
Q4 = "서울 사는 고려대 경영학과 2학년, 21살이에요. 장학금 찾아 줘."
Q5_HEAD = "광주 사는 조선대 컴퓨터공학과 4학년, 25살 졸업예정이고 취업 준비 중이에요."


def q5_pick():
    """기획서 build.py와 같은 규칙: 심사 마지막 날까지 열린 공고 중 전국 공고 우선, 조건 수가 많고 충족·확인 필요가 섞인 것."""
    p5 = features.parse_profile(Q5_HEAD)["프로필"]
    cands = []
    for o in engine.OPPS:
        if (o.get("conditions") or {}).get("schools") or not o.get("deadline"):
            continue
        if date.fromisoformat(o["deadline"][:10]) < JUDGE_LAST:
            continue
        t5 = f"{Q5_HEAD} '{o['title']}' 공고에 지원할 수 있는지 조건별로 근거와 함께 알려 줘."
        if features.parse_profile(t5)["프로필"] != p5:
            continue
        ch = engine.check(o, engine.resolve_profile(p5))
        vs = [i["판정"] for i in ch["조건별"]]
        if ch["판정"] == "불충족" or "충족" not in vs or all(v == "충족" for v in vs):
            continue
        cands.append((o.get("region") != "전국", -len(vs), o["deadline"], o["id"], o))
    o5 = sorted(cands, key=lambda x: x[:4])[0][4]
    return o5, f"{Q5_HEAD} '{o5['title']}' 공고에 지원할 수 있는지 조건별로 근거와 함께 알려 줘."


O5, Q5 = q5_pick()

opps = {o["id"]: {"c": o["category"], "t": o["title"], "o": o["organizer"], "u": o["url"], "d": o.get("deadline"),
                  "b": o["benefit_text"], "q": o.get("eligibility_text", ""), "r": o.get("region", ""),
                  "src": o.get("source") or "기관 원문", "chk": o.get("source_checked") or "",
                  "sch": (o.get("conditions") or {}).get("schools") or [],
                  "docs": o.get("documents") or [], "how": o.get("how_to_apply") or ""} for o in engine.OPPS}


def ev(o, p):
    """공고 하나의 판정·점수(조건은 충족까지 모두)."""
    ch = engine.check(o, p)
    sc = engine.score(o, p, ch["판정"])
    return {"id": o["id"], "v": ch["판정"], "s": sc["점수"], "f": sc["식"],
            "cs": [[i["조건"], i["판정"], i["이유"]] for i in ch["조건별"]]}


def parsed(text):
    pp = features.parse_profile(text)
    return pp["프로필"], {"found": pp["인식"], "missing": pp["빠진_항목"]}


def rec(text, category="", top_n=6):
    prof, info = parsed(text)
    p = engine.resolve_profile(prof)
    r = engine.recommend(prof, category=category, today=today, top_n=top_n)
    return {"kind": "rec", "text": text, "cat": category, "profile": info, "school": r["학교_안내"],
            "pnote": r.get("프로필_안내", ""), "note": r.get("안내", ""), "order": r.get("정렬규칙", ""),
            "agg": r["집계"], "items": [ev(engine.BY_ID[x["id"]], p) for x in r["지원가능"]],
            "excl": [{"id": x["id"], "cond": (x["사유"] or {}).get("조건", ""), "why": (x["사유"] or {}).get("이유", "")}
                     for x in r["제외"]]}


def consult(text, concern):
    prof, info = parsed(text)
    p = engine.resolve_profile(prof)
    c = features.consult(concern, prof, today=today)
    return {"kind": "consult", "text": text, "profile": info, "read": c.get("읽은_고민", []),
            "needs": [{"need": f["필요"], "words": f["읽은_말"], "why": f["고른_이유"], "ways": f["공고_밖의_방법"],
                       "items": [ev(engine.BY_ID[x["id"]], p) for x in f["공고"]]} for f in c.get("필요별", [])],
            "ask": c.get("되묻기", "")}


def single(text, o):
    prof, info = parsed(Q5_HEAD)
    p = engine.resolve_profile(prof)
    return {"kind": "check", "text": text, "profile": info, "item": ev(o, p)}


scen = {"q1": rec(Q1), "q3": consult(Q3, Q3_CONCERN), "q4": rec(Q4, "장학금"), "q5": single(Q5, O5)}
exp = {"q1": Q1, "q3": Q3, "q4": Q4, "q5": Q5, "q5id": O5["id"]}
data = {"today": today, "note": engine.DATA_NOTE, "opps": opps, "scen": scen, "exp": exp}

path = os.path.join(ROOT, "index.html")
s = open(path, encoding="utf-8").read()
blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
s2, n = re.subn(r"/\*DEMO_DATA_START\*/.*?/\*DEMO_DATA_END\*/",
                lambda _: "/*DEMO_DATA_START*/" + blob + "/*DEMO_DATA_END*/", s, count=1, flags=re.S)
if n != 1:
    sys.exit("index.html에서 /*DEMO_DATA_START*/ … /*DEMO_DATA_END*/ 자리를 찾지 못했어요.")
open(path, "w", encoding="utf-8").write(s2)
a1 = scen["q1"]["agg"]
print(f"DEMO_DATA 갱신: 기준일 {today}, 공고 {len(opps)}건 · 질문1 지원 가능 {a1['지원가능_전체']}건(✔{a1['충족']} △{a1['확인필요']}) "
      f"· 질문3 필요 {scen['q3']['read']} · 질문4 장학금 {scen['q4']['agg']['지원가능_전체']}건 · 질문5 {O5['id']} {scen['q5']['item']['v']}")

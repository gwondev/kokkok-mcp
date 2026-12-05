"""index.html의 DEMO_DATA(?demo=1 오프라인 데모)를 현재 engine.py 결과로 다시 채운다.
사용: KOKKOK_BASE_DATE=2026-12-08 python tools/build_demo.py  (데이터·규칙을 바꾼 뒤 매번 실행)"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("KOKKOK_BASE_DATE", "2026-12-08")
os.environ.setdefault("KOKKOK_ALLOW_PAST", "1")
import engine  # noqa: E402

today = os.environ["KOKKOK_BASE_DATE"]
opps = {o["id"]: {"c": o["category"], "t": o["title"], "o": o["organizer"], "u": o["url"], "d": o.get("deadline"),
                  "b": o["benefit_text"], "q": o.get("eligibility_text", ""), "r": o.get("region", ""),
                  "docs": o.get("documents") or [], "how": o.get("how_to_apply") or ""} for o in engine.OPPS}
ev, order = {}, {}
for pid in ("A", "B"):
    p = engine.resolve_profile(pid)
    ev[pid] = {}
    for o in engine.OPPS:
        ch = engine.check(o, p)
        sc = engine.score(o, p, ch["판정"])
        ev[pid][o["id"]] = {"v": ch["판정"], "s": sc["점수"], "f": sc["식"],
                            "cs": [[i["조건"], i["판정"], i["이유"]] for i in ch["조건별"]]}
    order[pid] = [r["id"] for r in engine.recommend(pid, today=today, top_n=50)["지원가능"]]
data = {"today": today, "opps": opps, "eval": ev, "order": order}
path = os.path.join(ROOT, "index.html")
s = open(path, encoding="utf-8").read()
s2 = re.sub(r"/\*DEMO_DATA_START\*/.*?/\*DEMO_DATA_END\*/",
            lambda _: "/*DEMO_DATA_START*/" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "/*DEMO_DATA_END*/",
            s, count=1, flags=re.S)
open(path, "w", encoding="utf-8").write(s2)
print(f"DEMO_DATA 갱신: 공고 {len(opps)}건, A {len(order['A'])}건, B {len(order['B'])}건, 기준일 {today}")

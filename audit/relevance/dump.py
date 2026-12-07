"""적합도 평가용 덤프: 페르소나마다 parse_profile → recommend(top 6) 결과를 심사관이 읽을 수 있게 저장한다.

사용: python dump.py <repo경로> <출력.json>
레포의 엔진을 그대로 import하므로 레포 파일은 건드리지 않는다.
"""
from __future__ import annotations

import json
import os
import sys

repo, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, repo)
os.chdir(repo)
os.environ.setdefault("KOKKOK_BASE_DATE", "2026-12-15")  # 심사 첫날 기준으로 평가

import engine  # noqa: E402
import features  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
personas = json.load(open(os.path.join(HERE, "personas.json"), encoding="utf-8"))
opps = {o["id"]: o for o in engine.load_opportunities()} if hasattr(engine, "load_opportunities") else {}

rows = []
for p in personas:
    parsed = features.parse_profile(p["intro"])
    prof = parsed.get("프로필") or parsed.get("profile") or {}
    res = engine.recommend(prof, top_n=6)
    items = res.get("지원가능") or res.get("results") or []
    top = []
    for it in items[:6]:
        oid = it.get("id") or it.get("공고ID")
        o = opps.get(oid, {})
        top.append({
            "id": oid,
            "공고명": it.get("공고명") or o.get("title"),
            "판정": it.get("판정"),
            "점수": it.get("점수"),
            "조건별": it.get("조건별"),
            "근거_원문": it.get("근거_원문"),
            "분야": o.get("category"),
            "주최": o.get("organizer"),
            "자격조건": o.get("conditions"),
            "확인필요": o.get("needs_check"),
        })
    rows.append({"id": p["id"], "자기소개": p["intro"], "해석된_프로필": prof,
                 "프로필_안내": parsed.get("프로필_안내"), "집계": {k: v for k, v in res.items() if k not in ("지원가능", "제외", "results")},
                 "상위6": top})

json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
print(len(rows), "personas dumped →", out)

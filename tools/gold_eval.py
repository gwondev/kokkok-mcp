"""골드셋(사람이 원문만 읽고 매긴 정답 300쌍)과 엔진 판정을 비교해 정확도 표를 낸다.
사용: python tools/gold_eval.py [--json]  — 정답지는 tests/gold/gold.json(엔진 코드를 보지 않고 작성)"""
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import engine  # noqa: E402

V = ["충족", "확인 필요", "불충족"]


def evaluate():
    g = json.load(open(os.path.join(ROOT, "tests", "gold", "gold.json"), encoding="utf-8"))
    prof = {p["pid"]: p for p in g["profiles"]}
    cm = collections.Counter()
    diff = []
    for x in g["pairs"]:
        e = engine.check(engine.BY_ID[x["oid"]], engine.resolve_profile(dict(prof[x["pid"]])))["판정"]
        cm[(x["gold"], e)] += 1
        if e != x["gold"]:
            diff.append({"pid": x["pid"], "oid": x["oid"], "정답": x["gold"], "엔진": e, "정답 근거": x["why"]})
    n = sum(cm.values())
    hit = sum(cm[(v, v)] for v in V)
    return {
        "쌍": n, "프로필": len(prof), "공고": len({x["oid"] for x in g["pairs"]}),
        "일치율": round(hit / n, 3),
        "반대 판정(정답 충족↔엔진 불충족, 정답 불충족↔엔진 충족)": cm[("충족", "불충족")] + cm[("불충족", "충족")],
        "엔진이 더 신중(정답 충족·불충족 → 엔진 확인 필요)": cm[("충족", "확인 필요")] + cm[("불충족", "확인 필요")],
        "엔진이 덜 신중(정답 확인 필요 → 엔진 충족·불충족)": cm[("확인 필요", "충족")] + cm[("확인 필요", "불충족")],
        "혼동표(행=정답, 열=엔진)": {a: {b: cm[(a, b)] for b in V} for a in V},
        "불일치": diff,
    }


if __name__ == "__main__":
    r = evaluate()
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        for k, v in r.items():
            if k != "불일치":
                print(k, ":", v)

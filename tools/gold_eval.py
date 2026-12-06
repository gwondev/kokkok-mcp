"""정답지(사람이 엔진 코드를 보지 않고 원문만 읽고 매긴 판정)와 엔진 판정을 비교해 정확도 표를 낸다.
- 개발용 tests/gold/gold.json: 290쌍(프로필 30×공고 59). 판정 보정에 사용 — 첫 측정 82.1%.
- 검증용 tests/gold/holdout.json: 116쌍(새 프로필 20). 보정에 쓰기 전 첫 측정 92.2%(BLIND_FIRST).
- 2026-12-07 범위 조정(서울대·거점국립대·조선대 외 학교 한정 공고 S06·S09 삭제)으로 두 공고가 든 쌍(개발용 10·검증용 4)을 뺐다.
  첫 측정값은 그때의 엔진(커밋 4e2487c·261ec34)을 남은 쌍에 다시 돌려 얻은 값이다(원래 300·120쌍에서는 82.0%·92.5%로 재현됨).
사용: python tools/gold_eval.py [holdout] [--json]"""
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import engine  # noqa: E402

V = ["충족", "확인 필요", "불충족"]
DEV_FIRST = 0.821    # 개발용 정답지 첫 측정(보정 전 엔진 커밋 4e2487c, 남은 290쌍 기준)
BLIND_FIRST = 0.922  # 검증용 정답지 첫 측정(이 정답지를 보고 고치기 전 엔진 커밋 261ec34, 남은 116쌍 기준, 반대 판정 0)


def evaluate(name: str = "gold"):
    g = json.load(open(os.path.join(ROOT, "tests", "gold", f"{name}.json"), encoding="utf-8"))
    prof = {p["pid"]: p for p in g["profiles"]}
    cm = collections.Counter()
    diff = []
    for x in g["pairs"]:
        pr = {k: v for k, v in prof[x["pid"]].items() if k not in ("status_detail", "leave_type")}
        e = engine.check(engine.BY_ID[x["oid"]], engine.resolve_profile(pr))["판정"]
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
    r = evaluate("holdout" if "holdout" in sys.argv else "gold")
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        for k, v in r.items():
            if k != "불일치":
                print(k, ":", v)

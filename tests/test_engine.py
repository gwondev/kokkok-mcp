"""재현성·입력 방어 회귀 테스트: python -m pytest -q tests"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["KOKKOK_BASE_DATE"] = "2026-12-08"

import engine  # noqa: E402
import features  # noqa: E402


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def test_recommend_is_deterministic():
    for p in ("A", "B"):
        outs = {dump(engine.recommend(p)) for _ in range(5)}
        assert len(outs) == 1


def test_no_closed_opportunity_in_results():
    r = engine.recommend("A", today="2026-12-16", top_n=50)
    assert all(x["마감"] == "상시" or x["마감"][:10] >= "2026-12-16" for x in r["지원가능"])


def test_bad_inputs_do_not_raise():
    engine.recommend({"age": "스물", "grade": "4", "gpa": "3.5"}, today="abc", top_n=-3)
    engine.recommend(123)
    engine.recommend({})
    features.plan(None, "A", "2026-13-45", "abc")
    features.due_soon("A", -5)
    features.compare(["S03", "없는id"], "A")
    features.parse_profile(None)


def test_parse_profile_basic():
    p = features.parse_profile("광주 사는 컴공 4학년, 만 25살 졸업예정 취준생, AI 관심")["프로필"]
    assert p["residence"] == "광주" and p["grade"] == 4 and p["age"] == 25
    assert p["status"] == "졸업예정" and p["major"] == "컴퓨터공학" and "AI" in p["interests"]
    assert "school_region" not in p  # 학교 소재지는 추측하지 않는다


def test_consult():
    import features
    r = features.consult("요즘 생활비가 빠듯하고 취업도 막막해요", "A")
    assert r["읽은_고민"][:2] == ["생활비·돈", "취업·경력"]
    assert all(p["판정"] != "불충족" for f in r["필요별"] for p in f["공고"])
    assert features.consult("다 끝내고 싶어요")["위기_안내"] is True
    assert "되묻기" in features.consult("날씨 좋다")
    assert features.consult("돈", "A") == features.consult("돈", "A")

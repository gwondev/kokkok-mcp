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


def test_regressions_from_judges():
    import engine as E, features as F
    # 위기 표현은 반드시 위기 안내, 일상 표현은 오탐 없음
    for q in ["자살하고 싶어요", "살고 싶지 않아요", "다 끝내고 싶어"]:
        assert F.consult(q).get("위기_안내") is True, q
    for q in ["과제 빨리 끝내고 싶어요 취업 막막", "목숨 걸고 취업 준비 중이에요", "그만 살찌고 싶다 운동 공모전"]:
        assert not F.consult(q).get("위기_안내"), q
    assert F.consult("목숨을 끊고 싶어요").get("위기_안내") is True
    assert "창업" not in F.consult("청년 지원사업 뭐 있어? 생활비가 빠듯해").get("읽은_고민", [])
    # 시·군·구 주민 한정 공고는 같은 시·도라도 '확인 필요'
    assert E.check(E.BY_ID["I05"], E.resolve_profile("B"))["판정"] == "확인 필요"
    # 학적 동의어는 같은 결과
    a = E.recommend({"status": "재학생", "grade": 2, "residence": "서울"})["집계"]
    b = E.recommend({"status": "재학", "grade": 2, "residence": "서울"})["집계"]
    assert a == b
    # 자유 문장 프로필은 조용히 A로 바꾸지 않음
    assert E.recommend("광주 사는 컴공 4학년")["프로필"].get("name") == "자기소개에서 읽은 프로필"
    # 지난 날짜·먼 미래 today는 보정
    assert "보정" in E.recommend("A", today="2025-06-01")["모드"]
    assert "보정" in E.recommend("A", today="9999-12-31")["모드"]
    # 숫자 이상값
    assert E._num("nan", float) is None and E._num("1e400", float) is None
    # 비어 있는 결과엔 안내
    r = E.recommend("A", category="없는분야")
    assert r["지원가능"] == [] and r["안내"]
    # 밤 12시 = 23:59, 오전 12시 = 0시
    assert F.parse_schedule("12월 20일 밤 12시 마감")["일정"]["시각"] == "23:59"
    assert F.parse_schedule("12월 20일 오전 12시 시험")["일정"]["시각"] == "00:00"


def test_reminders_overflow():
    import asyncio, server
    for v in (["1e400"], [float("inf")], [-1, 999]):
        r = asyncio.run(server.mcp.call_tool("make_calendar_event", {"opportunity_id": "S03", "reminders_days": v}))
        assert "D--" not in str(r)


def test_gold_set_no_opposite_verdicts():
    """사람이 원문만 보고 매긴 정답 290쌍: 충족↔불충족 반대 판정 0건, 일치율 90% 이상."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import gold_eval
    for name in ("gold", "holdout"):
        r = gold_eval.evaluate(name)
        assert r["반대 판정(정답 충족↔엔진 불충족, 정답 불충족↔엔진 충족)"] == 0
        assert r["일치율"] >= 0.9
    # 2026-12-07 추가 공고 60건용 블라인드 정답지(엔진 코드를 보지 않은 작성자): 반대 판정 0, 80% 이상
    r = gold_eval.evaluate("holdout2")
    assert r["반대 판정(정답 충족↔엔진 불충족, 정답 불충족↔엔진 충족)"] == 0
    assert r["일치율"] >= 0.8

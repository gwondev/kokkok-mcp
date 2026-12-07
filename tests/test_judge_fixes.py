"""가상 심사위원이 찾은 결함(2026-12-07) 재현 테스트: python -m pytest -q tests"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["KOKKOK_BASE_DATE"] = "2026-12-08"
os.environ["KAKAO_ENABLED"] = "false"

import engine as E  # noqa: E402
import features as F  # noqa: E402

DEMO = "조선대 컴퓨터공학과 4학년이고 2월 졸업예정이에요. 광주 살고 25살, 취업 준비 중이고 AI·데이터에 관심 있어요."


def prof(text):
    return F.parse_profile(text)["프로필"]


# 1. 학적 오인
def test_worker_is_not_student():
    p = prof("직장인 29살 회사 다니는데")
    assert p.get("status") is None and p.get("unemployed") is False
    assert prof("회사 다니면서 야간에 공부해요").get("status") is None
    assert prof("조선대 다니는 3학년")["status"] == "재학"


def test_high_school_graduate_is_not_college_graduate():
    p = prof("고등학교 졸업하고 대학 안 갔어요")
    assert p["status"] == "고졸"
    rp = E.resolve_profile(p)
    # 대학 재학생 전용(S01 국가장학금)은 불충족, '졸업' 허용 공고(I12)는 대졸인지 확인 필요
    assert E.check(E.BY_ID["S01"], rp)["판정"] == "불충족"
    st = [i for i in E.check(E.BY_ID["I12"], rp)["조건별"] if i["조건"] == "학적"][0]
    assert st["판정"] == "확인 필요"
    assert prof("고졸이고 21살 취준생")["status"] == "고졸"
    assert prof("고등학교 졸업 후 대학 1학년")["status"] == "재학"


def test_graduate_school_recognized():
    p = prof("대학원 석사 2학기")
    assert p["status"] == "재학" and p["education"] == "대학원"
    assert prof("박사과정 30살").get("major") is None  # '박사과정'을 '사학과'로 읽지 않음
    assert "education" not in prof("대학원 진학 준비 중인 4학년")
    rp = E.resolve_profile(p)
    assert E.check(E.BY_ID["U22"], rp)["판정"] == "불충족"  # 대학원생 제외 명시
    assert not [i for i in E.check(E.BY_ID["C28"], rp)["조건별"] if i["조건"] == "과정(대학원)"]  # 대학원생 포함 명시


# 2. 내부 호출 50건 상한
def test_internal_calls_are_not_capped():
    full = E.recommend({}, top_n=None)
    assert len(full["지원가능"]) == full["집계"]["지원가능_전체"] > 50
    c = F.consult("조선대 2학년 등록금 부담")
    picks = [p["id"] for f in c["필요별"] if f["필요"] == "등록금" for p in f["공고"]]
    assert "S01" in picks
    cal = F.calendar_items("A")
    assert len(cal["일정"]) == cal["집계"]["지원가능_전체"] > 50
    assert len(E.recommend("A", top_n=999, show_all=True)["지원가능"]) == 50  # 외부 호출 상한은 그대로


# 3. 정렬
def test_demo_profile_top6_has_no_narrow_track():
    r = E.recommend(prof(DEMO), top_n=6)
    top = [x["id"] for x in r["지원가능"]]
    assert not {"I14", "I11", "I02"} & set(top), top
    assert r["집계"]["이번_결과_충족"] + r["집계"]["이번_결과_확인필요"] == len(top)
    assert {"충족", "확인필요"} <= set(r["집계"])


def test_broad_tag_only_weakens_interest():
    p = E.resolve_profile("A")
    assert E.score(E.BY_ID["I11"], p, "확인 필요")["관심"] == 12  # 보건·공공기관 — '공공기관'만 일치
    assert E.score(E.BY_ID["I12"], p, "확인 필요")["관심"] == 20  # IT 일치


def test_special_track_goes_behind_in_same_group():
    rows = E.recommend("A", top_n=50)["지원가능"]
    for g in {r["정렬_묶음"] for r in rows}:
        flags = [r["특정자격_한정"] for r in rows if r["정렬_묶음"] == g]
        assert flags == sorted(flags)  # 같은 묶음에서 특정 전형·자격 전용 △는 뒤
    every = E.recommend("A", top_n=None)["지원가능"]
    assert any(r["id"] == "I11" and r["특정자격_한정"] for r in every)  # 면허 전용은 기본 목록에서 빠지지만 전체 판정에는 남음
    assert "I11" not in {r["id"] for r in rows}


# 4. 고민 상담
def test_consult_living_cost_picks():
    c = F.consult("요즘 생활비가 빠듯하고 취업도 막막해요", "A")
    money = [p["id"] for f in c["필요별"] if f["필요"] == "생활비·돈" for p in f["공고"]]
    assert not {"I11", "I14", "I13", "I02"} & set(money), money
    assert F.consult("돈까스 먹고 싶다").get("읽은_고민") == []
    assert F.consult("병원비 걱정")["읽은_고민"] == ["생활비·돈"]
    assert F.consult("돈이 없어요")["읽은_고민"] == ["생활비·돈"]


# 5. 시·군·구 한정
def test_city_limited_residence_is_check_needed():
    data = json.load(open(E.DATA_PATH, encoding="utf-8"))
    for i in ("I01", "I05", "I06"):
        assert next(o for o in data if o["id"] == i)["conditions"].get("region_local")
    gw = E.resolve_profile({"residence": "강원", "age": 22, "status": "재학"})
    res = [x for x in E.check(E.BY_ID["I06"], gw)["조건별"] if x["조건"] == "거주지"][0]
    assert res["판정"] == "확인 필요" and "양양군" in res["이유"]
    seoul = E.resolve_profile({"residence": "서울", "age": 22})
    assert [x for x in E.check(E.BY_ID["I05"], seoul)["조건별"] if x["조건"] == "거주지"][0]["판정"] == "확인 필요"
    busan = E.resolve_profile({"residence": "부산", "age": 22})
    assert [x for x in E.check(E.BY_ID["I05"], busan)["조건별"] if x["조건"] == "거주지"][0]["판정"] == "불충족"
    # 시·도 전체 대상(P03 서울청년문화패스)은 그대로 충족
    assert [x for x in E.check(E.BY_ID["P03"], seoul)["조건별"] if x["조건"] == "거주지"][0]["판정"] == "충족"


# 6. 국적·장애·병역
def test_optional_fields_parsed_only_when_said():
    p = prof("외국인 유학생 3학년")
    assert p["foreigner"] is True
    assert "foreigner" not in prof("외국인 유학생 멘토링에 관심 있는 2학년")
    p = prof("장애가 있어요, 군 복무 중")
    assert p["disabled"] is True and p["military"] == "복무중"
    assert prof("전역했어요 26살")["military"] == "전역"
    base = prof("광주 사는 25살 4학년")
    assert not {"foreigner", "disabled", "military"} & set(base)
    assert not {"외국인 여부", "장애 여부", "병역"} & set(F.parse_profile("광주 사는 25살 4학년")["빠진_항목"])


def test_nationality_and_disability_rules():
    base = {"status": "재학", "grade": 3, "age": 23, "residence": "서울", "gpa": 3.9, "unemployed": True}
    fo = E.resolve_profile({**base, "foreigner": True})
    assert [i for i in E.check(E.BY_ID["S01"], fo)["조건별"] if i["조건"] == "국적"][0]["판정"] == "불충족"
    assert not [i for i in E.check(E.BY_ID["C23"], fo)["조건별"] if i["조건"] == "국적"]  # 국내 거주 외국인 포함
    assert not [i for i in E.check(E.BY_ID["S01"], E.resolve_profile(base))["조건별"] if i["조건"] == "국적"]  # 정보 없으면 추측 안 함
    for oid in ("I13", "I14"):
        assert E.check(E.BY_ID[oid], E.resolve_profile({**base, "disabled": False}))["판정"] == "불충족"
        unk = [i for i in E.check(E.BY_ID[oid], E.resolve_profile(base))["조건별"] if i["조건"] == "장애인 전형"]
        assert unk[0]["판정"] == "확인 필요"
        yes = [i for i in E.check(E.BY_ID[oid], E.resolve_profile({**base, "disabled": True}))["조건별"] if i["조건"] == "장애인 전형"]
        assert yes[0]["판정"] == "충족"
    ids = [r["id"] for r in E.recommend({**base, "disabled": False}, top_n=None)["지원가능"]]
    assert "I14" not in ids and "I13" not in ids
    # 제대군인 연령 연장: 미필이면 연장 없음
    old = {**base, "age": 36, "unemployed": True}
    assert [i for i in E.check(E.BY_ID["I10"], E.resolve_profile(old))["조건별"] if i["조건"] == "나이"][0]["판정"] == "확인 필요"
    assert [i for i in E.check(E.BY_ID["I10"], E.resolve_profile({**old, "military": "미필"}))["조건별"] if i["조건"] == "나이"][0]["판정"] == "불충족"


# 7. 자잘한 것
def test_plan_dedup_and_missing_ids():
    r = F.plan(["S01", "s01", "S01", "ZZ99"], "A")
    assert [x["id"] for x in r["일정"]].count("S01") == 1
    assert r["찾을_수_없음"] == ["ZZ99"]


def test_deadline_time_cutoff(monkeypatch):
    monkeypatch.setenv("KOKKOK_ALLOW_PAST", "1")
    o = E.BY_ID["C16"]  # 마감일 18:00
    day = o["deadline"][:10]
    before = {r["id"] for r in E.recommend({}, today=f"{day}T17:59", top_n=None)["지원가능"]}
    after = E.recommend({}, today=f"{day}T18:01", top_n=None)
    assert o["deadline"].endswith("18:00") and "C16" in before and "C16" not in {r["id"] for r in after["지원가능"]}
    assert "기준시각" in after
    # 날짜만 주면 기존 동작(마감 당일은 포함)
    assert "C16" in {r["id"] for r in E.recommend({}, today=day, top_n=None)["지원가능"]}


def test_briefing_wording_and_id_case():
    t = E.briefing(["I12", "C11"], "A")
    assert "원문까지 확인했어요" not in t and "확인 필요" in t
    assert E.BY_ID["s01"]["id"] == "S01" and "s01" in E.BY_ID
    assert F.compare(["s01", "S01", "c11"], "A")["비교"][0]["id"] == "S01"


def test_gpa_43_scale_converted():
    assert prof("학점 3.8/4.3")["gpa"] == round(3.8 * 4.5 / 4.3, 2)
    assert prof("평점 3.6 (4.3 만점)")["gpa"] == round(3.6 * 4.5 / 4.3, 2)
    assert prof("학점 4.2")["gpa"] == 4.2
    assert E.resolve_profile({"gpa": 4.3, "gpa_scale": 4.3})["gpa"] == 4.5


# 8. 출처 표기
def test_aggregator_sources_are_labeled_honestly():
    agg = ("contestkorea", "wevity", "linkareer", "thinkyou")
    for o in E.OPPS:
        if any(a in o["url"] for a in agg):
            assert o["source"].startswith("공모전 모음 사이트"), o["id"]


# 추가: intro 한 번에
def test_intro_equals_parse_then_profile():
    import server
    text = DEMO
    a = asyncio.run(server.recommend(intro=text))
    b = asyncio.run(server.recommend(profile=F.parse_profile(text)["프로필"]))
    info = a.pop("자기소개_해석")
    assert a == b
    assert info["프로필"] == F.parse_profile(text)["프로필"] and "프로필_안내" in info
    # profile이 함께 오면 profile 우선
    c = asyncio.run(server.recommend(profile="B", intro=text))
    assert c["프로필"]["residence"] == "서울"
    x = asyncio.run(server.consult_concern(concern="생활비가 빠듯해요", intro=text))
    y = asyncio.run(server.consult_concern(concern="생활비가 빠듯해요", profile=F.parse_profile(text)["프로필"]))
    x.pop("자기소개_해석")
    assert x == y

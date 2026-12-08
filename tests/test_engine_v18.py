"""엔진 v1.8: 추천 적합도 재측정(2026-12-08)에서 찾은 약점 회귀 테스트."""
import engine as E
import features as F


def prof(t):
    return F.parse_profile(t)["프로필"]


def top(p, n=6):
    return [r["id"] for r in E.recommend(p, top_n=n, today="2026-12-15")["지원가능"]]


def test_local_residence_parsed():
    assert prof("전남대 사회복지학과 4학년, 여수 살아요. 25살").get("residence_local") == "여수"
    assert prof("부산 해운대 살아요 24살").get("residence_local") == "해운대"
    assert "residence_local" not in prof("서울에서 혼자 자취해요 22살")


def test_other_district_only_is_not_met():
    p = prof("부산대 영어영문학과 졸업예정 24살, 부산 해운대 살아요. 미취업이에요")
    r = E.check(E.BY_ID["P12"], E.resolve_profile(p))
    assert r["판정"] == "불충족"


def test_highschool_grad_vs_university_grade_condition():
    p = prof("고등학교 졸업하고 대학 안 갔어요. 광주 살고 22살, 취업 준비 중이에요.")
    assert E.check(E.BY_ID["P07"], E.resolve_profile(p))["판정"] == "불충족"


def test_prerequisite_only_hidden_without_evidence():
    assert "합격" in (E.prereq(E.BY_ID["P21"]) or "")
    assert E.prereq(E.BY_ID["I13"]) is None  # '국적 소지자'는 선행 자격이 아님
    for t in ("부산대 영어영문학과 졸업예정 24살, 부산 해운대 살아요. 토익 응시료 지원이나 면접 정장 대여 같은 거 있나요?",
              "경기도 수원 거주, 아주대 미디어학과 4학년 24살. 영상 공모전이랑 청년 지원사업."):
        assert "P21" not in top(prof(t))


def test_unrequested_contest_not_in_default_list():
    p = prof("경상국립대 간호학과 4학년, 간호사 면허 시험 준비 중. 진주 살고 23살. 병원 인턴 있나요?")
    got = E.recommend(p, top_n=6, today="2026-12-15")["지원가능"]
    assert all(r["분야"] != "공모전" for r in got)


def test_grad_student_unclear_undergrad_scholarship_back():
    p = prof("서울대 대학원 석사과정 컴퓨터공학 전공, 서울 거주 27살. 연구 장학금 찾아요.")
    assert not {"S01", "S11", "S12", "S13"} & set(top(p))


def test_no_unrelated_filler_when_enough_wanted():
    p = prof("부산대 기계공학부 4학년, 부산 거주, 26살 남자. 군대 다녀왔고 공기업 체험형 인턴 찾아요.")
    got = E.recommend(p, top_n=6, today="2026-12-15")["지원가능"]
    assert len(got) >= 3 and all(r["요청일치"] for r in got)

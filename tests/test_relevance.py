"""추천 적합도(정렬·노출 규칙) 재현 테스트 — 2026-12-07 적합도 심사(30명×6건, 부적합 41%) 결과 반영.
판정(충족/확인 필요/불충족)은 바꾸지 않고, 어떤 공고를 상위에 보여 줄지만 검사한다: python -m pytest -q tests"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["KOKKOK_BASE_DATE"] = "2026-12-08"
os.environ["KAKAO_ENABLED"] = "false"

import engine as E  # noqa: E402
import features as F  # noqa: E402


def prof(text):
    return F.parse_profile(text)["프로필"]


def top(p, n=6, **kw):
    return E.recommend(p, top_n=n, **kw)


def ids(r):
    return [x["id"] for x in r["지원가능"]]


# A. 찾는 종류(wants): 그 분야 공고 먼저, 다른 분야는 뒤 묶음
def test_wants_are_parsed():
    assert prof("마케팅·브랜딩 공모전이랑 장학금 찾고 있어요")["wants"] == ["장학금", "공모전"]
    assert prof("공기업 체험형 인턴 찾아요")["wants"] == ["인턴"]
    assert prof("생활비 장학금이 필요해요")["wants"] == ["장학금", "생활비"]
    assert prof("개발자 부트캠프랑 IT 인턴 관심")["wants"] == ["인턴", "교육"]
    assert prof("토익 응시료 지원이나 면접 정장 대여")["wants"] == ["자격증", "취업지원"]
    assert "wants" not in prof("조선대 컴퓨터공학과 3학년, 광주 살아요")  # 말하지 않으면 없음 → 기존 동작
    assert E.resolve_profile({"wants": "장학금, 채용, 없는종류"})["wants"] == ["장학금", "인턴"]


def test_wants_category_first():
    p = prof("전남대 간호학과 2학년이고 광주 살아요. 21살이고 생활비 장학금이 필요해요.")
    rows = top(p, 6)["지원가능"]
    assert rows and all(r["요청일치"] for r in rows)
    assert {"S01", "S11"} & set(ids(top(p, 6)))  # 국가장학금·국가근로가 상위에
    rows = top(p, 50)["지원가능"]
    flags = [r["요청일치"] for r in rows]
    assert flags == sorted(flags, reverse=True)  # 요청과 맞는 공고가 모두 앞


def test_several_wants_each_get_a_seat():
    p = prof("서울대 경영학과 3학년 재학 중, 서울 거주 23살 여자예요. 마케팅·브랜딩 공모전이랑 장학금 찾고 있어요.")
    cats = [r["분야"] for r in top(p, 6)["지원가능"]]
    assert "장학금" in cats and "공모전" in cats


def test_no_wants_keeps_interest_order():
    p = {"status": "재학", "grade": 3, "age": 23, "residence": "광주", "interests": ["영상"]}
    rows = top(p, 6)["지원가능"]
    assert rows[0]["관심일치"]


# B. 전일제 인턴·구직자 과정은 학기 중 재학생(1~3학년)·재직·군 복무 중이면 상위에서 뺌
def test_full_time_jobs_hidden_for_lower_grade_students():
    p = prof("충북대 수의예과 1학년 19살, 청주 살아요. 성적 장학금 찾아요.")
    r = top(p, 6)
    assert not [x for x in ids(r) if E.job_track(E.BY_ID[x])]
    assert not {"I10", "I12"} & set(ids(top(p, 50)))
    assert any("전일제" in m["뒤로_간_이유"] for m in top(p, 6, detail=True)["더_보기_목록"])
    # 같은 학생이 인턴을 찾는다고 하면 보여 줌
    p2 = {**p, "wants": ["인턴"]}
    assert {"I10", "I12"} & set(ids(top(p2, 50)))


def test_full_time_jobs_ok_for_graduating_and_jobseekers():
    assert "I12" in ids(top(prof("부산대 기계공학부 4학년, 부산 거주, 26살 남자. 공기업 체험형 인턴 찾아요."), 6))
    assert {"P01", "P02"} & set(ids(top(prof("고등학교 졸업하고 대학 안 갔어요. 광주 살고 22살, 취업 준비 중이에요."), 6)))
    worker = prof("서울 사는 29살 직장인이에요. 회사 다니는데 자격증 따고 싶어요.")
    assert not [x for x in ids(top(worker, 50)) if E.job_track(E.BY_ID[x])]


def test_military_service_hides_full_time_and_in_person():
    p = prof("경북대 컴퓨터학부 2학년인데 지금 군 복무 중이에요. 구미 살고 21살.")
    assert p["military"] == "복무중" and p["status"] == "휴학"
    got = ids(top(p, 50))
    assert not [x for x in got if E.job_track(E.BY_ID[x])]
    assert "P17" not in got  # 대구 대면 교육
    assert E.check(E.BY_ID["C21"], E.resolve_profile(p))["판정"] == "불충족"  # 접수일 기준 재학 요건


# C. 장애인 전형·면허·보훈 전용: 근거 없으면 기본 목록에서 빼고, 근거 있으면 맨 앞
def test_exclusive_tracks_hidden_without_evidence():
    p = {"status": "재학", "grade": 4, "age": 23, "residence": "대구", "unemployed": True, "wants": ["인턴"]}
    got = ids(top(p, 50))
    assert not {"I11", "I13", "I14"} & set(got)
    every = {r["id"]: r for r in E.recommend(p, top_n=None)["지원가능"]}
    assert every["I13"]["판정"] == "확인 필요"  # 판정은 그대로(전체 목록·더 보기에는 남음)
    assert E.exclusive_kind(E.BY_ID["I11"]) == "면허" and E.exclusive_kind(E.BY_ID["I14"]) == "장애인 전형"
    assert E.exclusive_kind(E.BY_ID["I03"]) is None  # 특별선발·우선 문구는 전용이 아님


def test_exclusive_tracks_first_with_evidence():
    p = prof("장애가 있는 학생이에요. 강원대 사회학과 2학년, 춘천 거주 22살.")
    assert p["disabled"] is True and p["major"] == "사회학"
    assert set(ids(top(p, 6))[:2]) == {"I13", "I14"}
    nurse = prof("경상국립대 간호학과 4학년, 간호사 면허 시험 준비 중. 진주 살고 23살. 병원 인턴 있나요?")
    assert "licenses" not in nurse and "I11" not in ids(top(nurse, 50))
    rad = prof("방사선사 면허 있어요. 대구 살고 24살 졸업했어요. 병원 인턴 찾아요")
    assert rad["licenses"] == ["방사선사"]
    assert ids(top(rad, 6))[0] == "I11"


# D. 특정 시·도에서 하는 대면·지역 활동은 거주 시·도가 다르면 상위에서 뺌
def test_in_person_region():
    base = {"status": "졸업", "age": 25, "unemployed": True, "interests": ["AI", "창업"]}
    assert E.local_regions(E.BY_ID["P17"]) == {"대구", "경북"}
    assert "P17" not in ids(top({**base, "residence": "광주"}, 50))
    assert "P17" in ids(top({**base, "residence": "대구"}, 50))
    assert "P14" not in ids(top({**base, "residence": "대전", "interests": ["영상"]}, 50))  # 경남 취재 활동
    assert "C33" not in ids(top({**base, "residence": "대전", "interests": ["환경"]}, 50))  # 도봉구민·생활권 한정
    assert "C33" in ids(top({**base, "residence": "서울", "interests": ["환경"]}, 50))


# E. 관심·전공·찾는 종류와 무관한 공고는 상위 6건 중 2건까지, 빈자리는 채우지 않고 안내
def test_loose_items_capped():
    p = {"status": "재학", "grade": 2, "age": 22, "residence": "강원"}
    r = top(p, 6)
    assert sum(1 for x in r["지원가능"] if x["정렬_묶음"] == E.LOOSE) <= 2
    assert len(r["지원가능"]) <= 6 and ("건뿐" in r["안내"] or "없어요" in r["안내"])
    p2 = prof("서울 사는 29살 직장인이에요. 회사 다니는데 이직 준비하면서 자격증 따고 싶어요.")
    r2 = top(p2, 6)
    assert len(r2["지원가능"]) <= 2 and "자격증" in r2["안내"]
    assert len(top(p2, 6, show_all=True)["지원가능"]) == 6  # show_all이면 뒤로 보낸 공고까지


# F. 파서: 부정 표현·복합어·'청년 정책'·군 복무·취업 고민·학과명 원문
def test_parser_negation_and_compounds():
    p = prof("월세 내기 너무 힘들어요. 서울에서 자취하는 부산대 학생은 아니고, 서울 소재 대학 3학년 22살이에요.")
    assert "school" not in p and p["school_region"] == "서울" and p["residence"] == "서울"
    assert "major" not in prof("인천 사는 대학생 2학년, 20살, 학교는 인하대예요. 교통비 지원 있나요?")
    assert "major" not in prof("병원비·생활비가 걱정이에요")
    assert prof("컴공은 아니고 경영학과 2학년")["major"] == "경영학"


def test_parser_policy_words_are_wants_not_interests():
    p = prof("충남대 행정학과 4학년, 대전 살고 34살이에요. 청년 정책 받을 수 있나요?")
    assert p["wants"] == ["지원사업"] and "정책" not in (p.get("interests") or [])
    p = prof("경기도 수원 거주, 아주대 미디어학과 4학년 24살. 영상 공모전이랑 청년 지원사업.")
    assert "창업" not in (p.get("interests") or []) and "지원사업" in p["wants"]
    assert "정책" not in (prof("관광·지역 아이디어 공모전 하고 싶어요").get("interests") or [])


def test_parser_military_and_jobseeking():
    assert prof("경북대 컴퓨터학부 2학년인데 지금 군 복무 중이에요.")["status"] == "휴학"
    assert prof("취업이 막막해요. 경북대 경제학과 졸업했고 대구 살아요. 26살.")["unemployed"] is True
    assert prof("광주 살고 취업 준비 중이에요")["unemployed"] is True
    assert "unemployed" not in prof("연구직이나 인턴 찾는 중이에요")  # '연구직'의 '구직'으로 읽지 않음


def test_parser_keeps_department_name():
    assert prof("제주대 관광경영학과 3학년")["major"] == "관광경영학"
    assert prof("경상국립대 농업경제학과 2학년")["major"] == "농업경제학"
    assert prof("조선대 컴퓨터공학과 4학년")["major"] == "컴퓨터공학"
    assert prof("충북대 수의예과 1학년")["major"] == "수의예"
    # 계열 매칭은 기존 MAJOR_GROUPS·MAJOR_FAMILY로
    assert "마케팅" in E.major_tags("관광경영학") and "환경" in E.major_tags("농업경제학")


# G. 빈 프로필: 프로필 안내를 앞세우고 찾는 종류의 전국 공고만 최대 3건
def test_empty_profile_guides_first():
    pp = F.parse_profile("장학금 추천해 줘.")
    assert pp["프로필"] == {"wants": ["장학금"]} and "학적" in pp["프로필_안내"]
    r = top(pp["프로필"], 6)
    assert next(iter(r)) == "프로필_안내" and "학년" in r["프로필_안내"]
    assert 1 <= len(r["지원가능"]) <= 3
    for x in r["지원가능"]:
        o = E.BY_ID[x["id"]]
        assert o["category"] == "장학금" and E._nationwide(o)


def test_internal_calls_still_see_everything():
    full = E.recommend({}, top_n=None)
    assert len(full["지원가능"]) == full["집계"]["지원가능_전체"]


def test_keyword_search_and_row_flags():
    p = {"status": "재학", "grade": 2, "age": 21, "residence": "서울"}
    r = top(p, 6, keyword="KOTRA")  # 검색어로 직접 찾은 공고는 숨기지 않고 이유와 함께 보여 줌
    assert ids(r) == ["I13"] and r["지원가능"][0]["기본목록"] is False and "장애인 전형" in r["지원가능"][0]["뒤로_간_이유"]
    assert all(x["기본목록"] for x in top(p, 6)["지원가능"])
    soon = F.due_soon({"status": "재학", "grade": 4, "age": 23, "residence": "대구", "unemployed": True}, 30)
    assert not {"I11", "I13", "I14"} & {x["id"] for x in soon["공고"]}  # 근거 없는 전용 전형은 임박 알림에서도 뺌

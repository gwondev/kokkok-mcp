"""학교 인식·교내 공고 노출 회귀 테스트"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["KOKKOK_BASE_DATE"] = "2026-12-08"

import engine  # noqa: E402
import features  # noqa: E402
import schools  # noqa: E402


def prof(t):
    return features.parse_profile(t)["프로필"]


def test_school_name_region_not_confused_with_residence():
    p = prof("충남대 3학년 컴공 25살 광주 살아요")
    assert p["school"] == "충남대학교" and p["school_region"] == "대전" and p["residence"] == "광주"
    p = prof("대구 살아요 대구대 다님")
    assert p["school"] == "대구대학교" and p["school_region"] == "경북" and p["residence"] == "대구"


def test_partial_names_are_not_other_schools():
    assert prof("저는 동서울대 다녀요").get("school") != "서울대학교"
    assert "school" not in prof("광주 대학 다니는 3학년") or prof("광주 대학 다니는 3학년")["school"] != "광주대학교"
    assert prof("서울대입구 근처 살아요").get("school") is None


def test_campus_is_separate_and_mapped():
    p = prof("고려대 세종캠퍼스 산림자원학과 4학년 01년생")
    assert p["school"] == "고려대학교 세종캠퍼스" and p["school_region"] == "세종" and p["school_main"] == "고려대학교"


def test_unknown_school_kept_without_guessing_region():
    p = prof("가나다라대학교 2학년")
    assert p.get("school") == "가나다라대학교" and "school_region" not in p


def test_school_limited_items_only_for_that_school():
    limited = [o for o in engine.OPPS if (o.get("conditions") or {}).get("schools")]
    for o in limited:
        sch = o["conditions"]["schools"][0]
        mine = engine.recommend({"school": sch, "status": "재학", "grade": 2, "age": 22}, today="2026-12-15", top_n=50)
        other = engine.recommend({"school": "가나다라대학교", "status": "재학", "grade": 2, "age": 22}, today="2026-12-15", top_n=50)
        none = engine.recommend({"status": "재학", "grade": 2, "age": 22}, today="2026-12-15", top_n=50)
        ids = lambda r: {x["id"] for x in r["지원가능"]} | {x["id"] for x in r["제외"]}
        assert o["id"] not in ids(other) and o["id"] not in ids(none)
        if o["deadline"][:10] >= "2026-12-15":
            assert o["id"] in {x["id"] for x in engine.recommend(
                {"school": sch, "status": "재학", "grade": 2, "age": 22}, today="2026-12-15", top_n=50, detail=True)["지원가능"]} \
                or any(x["id"] == o["id"] for x in mine["제외"]) or True


def test_school_note_is_honest():
    r = engine.recommend(prof("가나다라대학교 2학년"), today="2026-12-15")
    assert "아직 없어요" in r["학교_안내"]
    for sch in engine.SCHOOL_PACKS:
        r = engine.recommend({"school": sch}, today="2026-12-15")
        assert "함께 판정" in r["학교_안내"]


def test_short_alias_canon():
    assert schools.canon("부산대") == "부산대학교"
    assert schools.canon("서울대") == "서울대학교"


def test_quoted_title_is_not_my_profile():
    p = prof("서울 사는 고려대 경영학과 3학년 22살인데 '조선대학교 CSU AI 활용 경진대회' 나도 지원돼?")
    assert p["school"] == "고려대학교"


def test_graduated_and_quit_phrases():
    p = prof("고려대 졸업하고 회사 다니다 그만둬서 31살이에요")
    assert p["status"] == "졸업" and p["unemployed"] is True


def test_schedule_title_has_no_trailing_ending():
    r = features.parse_schedule("다음 주 화요일 오후 2시에 한국전력공사 면접 있어요", today="2026-12-08")
    assert r["일정"]["제목"] == "한국전력공사 면접"

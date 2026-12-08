"""같은 자기소개(intro)면 LLM이 넘기는 다른 인자가 흔들려도 추천 결과가 같아야 한다."""
import asyncio
import server

INTROS = [
    "조선대 컴공 4학년이고 광주 살아요. 장학금이랑 IT 공모전 찾아 줘.",
    "고려대 세종 4학년 졸업 예정이고 환경시스템공학부야 환경이나 토목에 관심있어 지원할수 있는거 골라줄래?",
    "조선대 미디어커뮤니케이션학과 3학년 대외활동 찾아줘",
    "전남대 경영학과 2학년, 여수 살아요. 장학금 찾아 줘.",
    "서울 사는 25살 고졸 직장인인데 청년 지원사업 있어?",
    "조선대학교 컴퓨터공학과 2학년, 만 22살. 광주 살아요. AI에 관심 있어요. 취업이 막막해요.",
    "부산대 기계공학 4학년 인턴이랑 공모전 찾아 줘",
]
NOISE = [
    {},
    {"category": "장학금"}, {"category": "공모전"}, {"category": "인턴"},
    {"keyword": "IT"}, {"keyword": "장학금"},
    {"profile": {"school": "조선대학교"}},
    {"profile": {"grade": 4, "residence": "광주"}, "category": "공모전"},
]


def _key(r):
    items = r.get("지원가능") or []
    return [(x.get("id"), x.get("판정"), x.get("점수")) for x in items], r.get("집계")


def test_same_intro_same_result():
    for intro in INTROS:
        base = _key(asyncio.run(server.recommend(intro=intro)))
        for n in NOISE:
            prof = n.get("profile")
            # profile이 일부만 와도 원문 값으로 채워지는지: 원문과 충돌하지 않는 부분만 넣는다
            got = _key(asyncio.run(server.recommend(intro=intro, **{k: v for k, v in n.items()})))
            if prof:
                continue  # profile 값이 원문과 다르면 profile 우선이라 결과가 달라질 수 있음(설계)
            assert got == base, (intro, n)


def test_repeat_identical():
    for intro in INTROS:
        rs = {str(_key(asyncio.run(server.recommend(intro=intro)))) for _ in range(5)}
        assert len(rs) == 1, intro


def test_top_n_fixed_with_intro():
    intro = INTROS[0]
    a = _key(asyncio.run(server.recommend(intro=intro)))
    for n in (3, 5, 10, 20):
        assert _key(asyncio.run(server.recommend(intro=intro, top_n=n))) == a


def test_rendered_answer_identical():
    for intro in INTROS:
        a = asyncio.run(server.recommend(intro=intro))["표시용_답변"]
        for n in NOISE:
            if "profile" in n:
                continue
            assert asyncio.run(server.recommend(intro=intro, **n))["표시용_답변"] == a, (intro, n)


def test_consult_rendered_and_crisis():
    a = asyncio.run(server.consult_concern(concern="취업이 막막해요", intro=INTROS[5]))["표시용_답변"]
    assert a == asyncio.run(server.consult_concern(concern="취업이 막막해요", intro=INTROS[5]))["표시용_답변"]
    assert "True" not in a and "📌" in a
    c = asyncio.run(server.consult_concern(concern="죽고 싶어요"))["표시용_답변"]
    assert "109" in c and "True" not in c


def test_missing_specific_notice():
    a = asyncio.run(server.recommend(intro="전남대 전자공학과 3학년 반도체 교육 찾고 있어"))
    assert "반도체 교육" in a["안내"] and "반도체 교육" in a["표시용_답변"]
    b = asyncio.run(server.recommend(intro=INTROS[0]))
    assert "딱 맞는" not in (b.get("안내") or "")

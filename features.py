"""콕콕 v1.2 추가 기능 — 모두 규칙 코드(LLM 없음)라 같은 입력이면 같은 결과.

- parse_profile: 자연어 자기소개 → 구조화 프로필
- compare: 공고 2~5개 나란히 비교
- plan: 지원 준비 일정 역산(공고별 착수일·주간 부담·겹침 경고)
- inquiry: '확인 필요' 조건에 대한 주최 측 문의 메일 초안
- due_soon: N일 안에 마감되는 지원 가능 공고(매일 알림용)
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta

import engine

# ---------------------------------------------------------------- 자연어 프로필
REGIONS = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원",
           "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
REGION_LONG = {"서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
               "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종",
               "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북", "충청남도": "충남",
               "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남", "경상북도": "경북", "경상남도": "경남",
               "제주도": "제주", "제주특별자치도": "제주"}
INTEREST_WORDS = {
    "IT": ["IT", "개발", "코딩", "프로그래밍", "소프트웨어", "SW", "컴퓨터", "앱", "웹"],
    "데이터": ["데이터", "분석", "통계", "빅데이터"],
    "AI": ["AI", "인공지능", "머신러닝", "딥러닝", "LLM", "에이전트"],
    "창업": ["창업", "스타트업", "사업 아이템", "사업아이템", "사업계획"],
    "디자인": ["디자인", "UX", "UI", "그래픽", "포스터", "일러스트"],
    "영상": ["영상", "유튜브", "숏폼", "UCC", "편집"],
    "글쓰기": ["글쓰기", "에세이", "수필", "작문", "슬로건", "네이밍"],
    "마케팅": ["마케팅", "홍보", "광고", "브랜딩", "SNS"],
    "정책": ["정책", "행정"],
    "공공기관": ["공기업", "공공기관", "공무원", "공사", "공단"],
    "금융": ["금융", "은행", "증권", "경제", "투자"],
    "환경": ["환경", "기후", "탄소", "ESG", "에너지"],
    "사회공헌": ["봉사", "사회공헌", "나눔", "복지"],
    "문화": ["문화", "축제", "관광", "공연", "전시", "예술"],
}
MAJOR_WORDS = ["컴퓨터공학", "소프트웨어", "전자공학", "전기공학", "정보통신", "기계공학", "산업공학", "화학공학",
               "경영학", "경제학", "회계", "행정학", "법학", "정치외교", "사회복지", "심리학", "국어국문", "영어영문",
               "디자인", "미디어", "신문방송", "간호학", "의학", "약학", "건축", "토목", "수학", "물리", "화학", "생명과학",
               "통계학", "교육학", "체육", "음악", "미술", "관광", "호텔", "식품영양", "농업", "환경공학",
               "신소재공학", "산림자원", "치위생", "물리치료", "작업치료", "방사선", "임상병리", "일어일문", "중어중문", "사학", "철학",
               "유아교육", "국어교육", "영어교육", "수학교육", "체육교육", "공연예술", "무용", "연극", "문헌정보", "무역", "금융",
               "항공", "자동차", "에너지", "해양", "생물", "지리", "도시공학", "교통", "인공지능", "데이터사이언스"]

import schools  # 전국 대학 이름 인식(universities.json)

# 시·군 이름 → 시도('춘천 살아요' → 강원). 이름이 겹치는 곳(경기 광주 등)은 넣지 않는다.
CITY_REGION = {r: c for c, rs in {
    "경기": "수원 성남 고양 용인 부천 안산 안양 남양주 화성 평택 의정부 시흥 파주 김포 광명 군포 하남 오산 이천 양주 구리 안성 포천 의왕 여주 동두천 과천",
    "강원": "춘천 원주 강릉 동해 속초 삼척 태백",
    "충북": "청주 충주 제천",
    "충남": "천안 아산 공주 보령 서산 논산 당진 계룡",
    "전북": "전주 군산 익산 정읍 남원 김제",
    "전남": "목포 여수 순천 나주 광양 무안 해남 보성 담양 화순 영암",
    "경북": "포항 경주 김천 안동 구미 영주 영천 상주 문경 경산 칠곡",
    "경남": "창원 진주 통영 사천 김해 밀양 거제 양산",
    "제주": "서귀포",
}.items() for r in rs.split()}


MAJOR_ABBR = {"컴공": "컴퓨터공학", "컴퓨터과": "컴퓨터공학", "소프트웨어과": "소프트웨어", "전자과": "전자공학", "전기과": "전기공학",
              "기계과": "기계공학", "산공": "산업공학", "화공": "화학공학", "경영과": "경영학", "경영학과": "경영학", "경제과": "경제학",
              "행정과": "행정학", "법대": "법학", "사복": "사회복지", "심리과": "심리학", "국문": "국어국문", "영문": "영어영문",
              "신방": "신문방송", "간호과": "간호학", "통계과": "통계학", "경영": "경영학"}


# 찾는 종류(wants): 정렬·노출에만 쓴다(판정과 무관). '취업'은 넓은 목표라 엔진이 약하게 본다.
WANT_RULES = [
    ("장학금", r"장학"),
    ("인턴", r"인턴|체험형|채용|일자리|일경험|연구직|입사"),
    ("공모전", r"공모전|공모|경진\s*대회|대회|해커톤|콘테스트|챌린지"),
    ("교육", r"교육(?!학|과|대)|훈련|부트\s*캠프|강의|아카데미|국비\s*과정"),
    ("대외활동", r"대외\s*활동|서포터즈|기자단|홍보단|봉사\s*활동"),
    ("지원사업", r"지원\s*사업|청년\s*정책|정책\s*(?:을|도)?\s*(?:받|지원|혜택)|지원금|청년\s*수당|청년\s*혜택"),
    ("생활비", r"생활비|월세|주거|집세|교통비|병원비|의료비|생계|식비|용돈"),
    ("자격증", r"자격증|응시료|토익|어학\s*시험|시험\s*비"),
    ("취업지원", r"면접\s*(?:정장|사진|복장)|정장\s*대여|증명\s*사진|취업\s*지원"),
    ("취업", r"취업\s*(?:준비|이\s*막막|이\s*어렵|이\s*걱정|이\s*안\s*돼|하고\s*싶)|취준|(?<!연)구직|일\s*(?:구하|찾)"),
]
# 부정 표현('부산대 학생은 아니고', '컴공은 아님')의 앞말은 내 정보가 아니므로 지우고 읽는다
NEG_RE = re.compile(r"[가-힣A-Za-z0-9]+(?:\s+(?:학생|재학생|전공|출신|소속|학과))?\s*(?:은|는|이|가)?\s*"
                    r"아(?:니고|님|니에요|니예요|니라|닌데|니요|니야|닙니다|니구요)")
# 학과 이름: '관광경영학과' → '관광경영학'(원문 그대로), '수의예과' → '수의예'. '과'만 붙은 말은 학년·졸업 같은 학적 말이 이어질 때만.
DEPT_RE = re.compile(r"([가-힣]{2,12}?)(학과|학부|과(?=\s*(?:[1-6]\s*학년|졸업|재학|휴학|학생|전공|출신|이고|이에요|이예요|입니다|이며|$)))")
DEPT_STOP = {"대학", "학교", "우리", "무슨", "어느", "다른", "같은", "해당", "졸업", "휴학", "재학", "공과", "사범", "인문", "자연"}
# 사전 전공어 뒤에 이런 말이 붙으면 전공이 아니다('교통비', '금융 공모전', '관광·지역')
MAJOR_OK_TAIL = re.compile(r"\s*(?:학|공학|과|전공|계열|[1-6]\s*학년|졸업|재학|휴학|학생)|$")
LICENSE_RE = re.compile(r"([가-힣]{2,8}(?:사|원))\s*(?:면허|자격)(?:증)?\s*(?:을|를|이|가|도)?\s*(?:있|보유|소지|취득|땄|따\s*놨|가지|갖)")


def _region_from(text: str, after: str) -> str | None:
    """'광주 사는' / '거주지 광주' / '광주광역시에 살아요' 같은 표현에서 지역을 찾는다."""
    for long, short in REGION_LONG.items():
        text = text.replace(long, short)
    m = re.search(rf"({'|'.join(REGIONS)})\s*(?:에|에서)?\s*(?:{after})", text)
    return m.group(1) if m else None


# 시·군·구: '여수 살아요', '부산 해운대 살아요', '영암군 거주'. 시·도 이름 바로 뒤이거나 시·군·구 접미사가 있거나 알려진 시·군일 때만 읽는다.
LOCAL_STOP = {"혼자", "같이", "따로", "기숙사", "자취", "집에", "본가", "학교", "근처", "시내", "지방", "수도권", "타지"}


def _local_from(text: str) -> str | None:
    s = str(text or "")
    for long, short in REGION_LONG.items():
        s = s.replace(long, short)
    rg = "|".join(REGIONS)
    for m in re.finditer(r"(?:(" + rg + r")(?:도|시)?\s+)?([가-힣]{2,4}?)(시|군|구)?\s*(?:에|에서)?\s*(?:살|거주|사는|산다|자취)", s):
        name = m.group(2)
        if name in REGIONS or name in LOCAL_STOP:
            continue
        if m.group(1) or m.group(3) or name in CITY_REGION:
            return name
    return None


def parse_profile(text: str) -> dict:
    t = str(text or "").strip()[:1000]
    # 따옴표·괄호로 인용한 공고명('조선대학교 CSU AI 경진대회')은 내 정보가 아니므로 지우고 읽는다
    t = re.sub(r"[\'\"‘’“”「『][^\'\"‘’“”」』]{2,80}[\'\"‘’“”」』]", " ", t)
    t = NEG_RE.sub(" ", t)
    flat = t
    for long, short in REGION_LONG.items():
        flat = flat.replace(long, short)
    prof: dict = {}
    found: list[str] = []

    hit = schools.find(flat)
    flat_wo_school = flat
    if hit:  # 학교 이름 속 지역명('충남대', '대구대', '광주대')을 거주지·소재지로 오인하지 않게 지운다
        flat_wo_school = flat_wo_school.replace(hit["matched"], " ")
    # 목록에 없는 학교 이름 속 지역명도 지운다('동서울대', '서울여대' → '서울' 거주로 오인 방지)
    flat_wo_school = re.sub(rf"[가-힣]*(?:{'|'.join(REGIONS)})[가-힣]*?(?:대학교|대학|대)(?![가-힣])", " ", flat_wo_school)
    flat_wo_school = re.sub(rf"({'|'.join(CITY_REGION)})(?:시|군)?(?=\s|에|에서|살|거주|사는|$|,|\.)",
                            lambda m: CITY_REGION[m.group(1)], flat_wo_school)
    res = _region_from(flat_wo_school, "살|거주|사는|산다|주소|집|자취") or (
        re.search(rf"거주(?:지)?\s*[:은는]?\s*({'|'.join(REGIONS)})", flat_wo_school) or [None, None])[1]
    sch = _region_from(flat_wo_school, "소재|에 있는 대학|대학|대학교|학교|캠퍼스") or (
        re.search(rf"학교\s*(?:소재지)?\s*[:은는]?\s*({'|'.join(REGIONS)})", flat_wo_school) or [None, None])[1]
    regions_any = [r for r in REGIONS if r in flat_wo_school]
    if not res and len(regions_any) == 1:
        res = regions_any[0]
    assumed = False  # 학교 소재지는 추측하지 않는다(말하지 않으면 '확인 필요')
    if res:
        prof["residence"] = res
        found.append(f"거주지 {res}")
        loc = _local_from(t if not hit else t.replace(hit["matched"], " "))
        if loc:
            prof["residence_local"] = loc
            found.append(f"시·군·구 {loc}")
    if sch:
        prof["school_region"] = sch
        found.append(f"학교 소재지 {sch}" + ("(거주지와 같다고 가정 — 다르면 알려 주기)" if assumed else ""))

    # 학적: 회사·직장 '다니'는 재학이 아니다. 고등학교 졸업·대학 미진학은 대학 졸업과 구분한다('고졸').
    st_text = re.sub(r"(?:회사|직장|회사를|직장을|직장에|회사에|공장|가게|알바|학원|병원)\s*(?:에|를|을)?\s*(?:다니|다녀|다님|다닙)", " ", flat)
    st_text = re.sub(r"직장인|재직\s*중?|근무\s*중", " ", st_text)
    hs_grad = re.search(r"고졸|고등학교\s*(?:를\s*)?졸업|고교\s*졸업|대학(?:교|에|을|엔)?\s*(?:안|못)\s*(?:갔|감|가|다니|다녔|들어)|대학\s*(?:진학|입학)\s*(?:안|못|하지\s*않)|대학\s*미진학", st_text)
    grad = (re.search(r"대학원|석사|박사", st_text)
            and not re.search(r"(?:대학원|석사|박사)\s*(?:에\s*)?(?:진학|준비|갈|가려|가고|입시|지원|생각|고민)", st_text))
    if hs_grad and not grad and not re.search(r"대학생|학부생|재학|휴학|[1-6]\s*학년|대학교?\s*졸업", st_text.replace(hs_grad.group(0), " ")):
        prof["status"] = "고졸"
        prof["education"] = "고졸"
    elif re.search(r"수료|졸업\s*유예", st_text := re.sub(r"고졸|고등학교\s*(?:를\s*)?졸업(?:하고|했고|한\s*뒤|\s*후)?|고교\s*졸업", " ", st_text)):
        prof["status"] = "수료"
    elif re.search(r"졸업\s*예정|졸예|막학기|마지막\s*학기", st_text):
        prof["status"] = "졸업예정"
    elif re.search(r"휴학", st_text):
        prof["status"] = "휴학"
    elif re.search(r"졸업(?:했|함|생|자|하고|한\s*(?:뒤|후|지)|\s*후)|졸업한|학사\s*취득", st_text):
        prof["status"] = "졸업"
    elif re.search(r"재학|학년|대학생|학부생|다니|다녀|다님", st_text) or (
            grad and re.search(r"대학원생|(?:석사|박사|석박사)\s*(?:과정|생|중|[1-8]\s*학기)|대학원\s*[1-8]\s*학기|(?:석사|박사|대학원)\s*[1-8]\s*년", st_text)):
        prof["status"] = "재학"
    if grad and prof.get("status") != "고졸":
        prof["education"] = "대학원"
    if "status" in prof:
        found.append(f"학적 {prof['status']}" + (" (고등학교 졸업 — 대학 졸업과 구분)" if prof["status"] == "고졸" else ""))
    if prof.get("education") == "대학원":
        found.append("과정 대학원(석·박사)")
    # 선택 항목(말한 경우에만): 외국인 여부·장애 여부·병역. 말하지 않으면 추측하지 않는다.
    if re.search(r"한국\s*국적|대한민국\s*국적|내국인", flat):
        prof["foreigner"] = False
    elif re.search(r"외국인|유학생|외국\s*국적", flat) and not re.search(r"(?:외국인|유학생|교환학생)\s*(?:들)?\s*(?:과|와|을|를|에게|한테|멘토|버디|도우미|돕|도와|친구)", flat):
        prof["foreigner"] = True
    if "foreigner" in prof:
        found.append("외국인" if prof["foreigner"] else "대한민국 국적")
    if re.search(r"비장애|장애\s*(?:는|가)?\s*없", flat):
        prof["disabled"] = False
    elif re.search(r"장애\s*(?:가|를)?\s*(?:있|등록|판정|\d\s*급|정도)|장애인\s*(?:이에요|입니다|이고|인데|이라|이며|이야|이예요)|등록\s*장애|장애\s*등급", flat):
        prof["disabled"] = True
    if "disabled" in prof:
        found.append("장애 있음" if prof["disabled"] else "장애 없음")
    if re.search(r"군\s*(?:복무|생활)\s*중|복무\s*중|군대에?\s*(?:있|가\s*있)|현역\s*(?:복무|군인|이|입)|입대\s*(?:했|중)", flat):
        prof["military"] = "복무중"
    elif re.search(r"전역|제대|군필|예비군", flat):
        prof["military"] = "전역"
    elif re.search(r"미필", flat):
        prof["military"] = "미필"
    elif re.search(r"(?:군|병역)\s*면제", flat):
        prof["military"] = "면제"
    if "military" in prof:
        found.append(f"병역 {prof['military']}")

    m = re.search(r"([1-6])\s*학년", flat)
    if m and prof.get("status") != "고졸":
        prof["grade"] = int(m.group(1))
        found.append(f"{m.group(1)}학년")
        if prof.get("status") is None:
            prof["status"] = "재학"
            found.append("학적 재학")
    m = (re.search(r"(?:만\s*)?(\d{2})\s*(?:살|세)", flat) or re.search(r"나이\s*(?:는|은|:)?\s*(?:만\s*)?(\d{2})", flat)
         or re.search(r"만\s*(\d{2})(?!\d)", flat))
    if m and 14 <= int(m.group(1)) <= 45:
        prof["age"] = int(m.group(1))
        found.append(f"만 {m.group(1)}세" if "만" in m.group(0) else f"{m.group(1)}세(만 나이로 가정)")
    else:
        m = re.search(r"(?<!\d)(\d{2}|19\d{2}|20\d{2})\s*년생", flat)
        if m:
            y = int(m.group(1)); y = y + (2000 if y < 30 else 1900) if y < 100 else y
            age = engine._kst_now().year - y - 1  # 생일 전으로 보수 계산(만 나이)
            if 14 <= age <= 45:
                prof["age"] = age
                found.append(f"{m.group(1)}년생 → 만 {age}세 안팎(생일에 따라 +1)")
    if hit:
        prof["school"] = hit["name"]
        if hit.get("campus_of"):
            prof["school_main"] = hit["campus_of"]
        if hit["known"]:
            found.append(f"학교 {hit['name']}")
            if hit.get("region") and prof.get("school_region") != hit["region"]:
                prof["school_region"] = hit["region"]
                found.append(f"학교 소재지 {hit['region']}(학교명으로 확인)")
        else:
            found.append(f"학교 {hit['name']}(소재지는 학교 목록에 없어 추측하지 않음)")
    m = (re.search(r"(?:학점|평점|GPA|성적)\s*[:은는이가]?\s*([0-4]\.\d{1,2})(?!\d)", flat, re.I)
         or re.search(r"([0-4]\.\d{1,2})\s*/\s*4\.[35]", flat))
    if m:
        g = float(m.group(1))
        after = flat[m.end():m.end() + 12]
        if re.match(r"\s*(?:/|점)?\s*(?:\(?\s*4\.3|만점\s*4\.3)", after) or re.search(r"4\.3\s*만점|4\.3\s*기준|만점\s*4\.3", flat[max(0, m.start() - 12):m.end() + 12]):
            if g <= 4.3:
                conv = round(g * 4.5 / 4.3, 2)
                prof["gpa"] = conv
                found.append(f"평점 {m.group(1)}/4.3 → 4.5 만점 {conv}")
        elif g <= 4.5:
            prof["gpa"] = g
            found.append(f"평점 {m.group(1)}")
    flat = re.sub(r"석박사|석사|박사", " ", flat)  # '박사과정'의 '사과'를 '사학과'로 읽지 않게
    for short, full in MAJOR_ABBR.items():
        if short in flat and full not in flat:
            flat = flat.replace(short, full)
    dept_span = None
    for m in DEPT_RE.finditer(flat):  # 학과 이름이 있으면 원문 그대로(축약하지 않음)
        name = m.group(1)
        if name in DEPT_STOP or name.endswith("대") or name.endswith("대학"):
            continue
        prof["major"] = name + ("학" if m.group(2) in ("학과", "학부") else "")
        dept_span = m.span()
        found.append(f"전공 {prof['major']}")
        break
    if "major" not in prof:
        for mj in MAJOR_WORDS:
            for m in re.finditer(re.escape(mj), flat):
                if mj.endswith("학") or MAJOR_OK_TAIL.match(flat, m.end()):
                    prof["major"] = mj
                    dept_span = m.span()
                    found.append(f"전공 {mj}")
                    break
            if "major" in prof:
                break
    if "major" not in prof:  # 사전에 없는 '○○ 전공'
        m = re.search(r"([가-힣]{2,10})\s*전공", flat)
        if m and m.group(1) not in DEPT_STOP:
            prof["major"] = m.group(1)
            dept_span = m.span()
            found.append(f"전공 {m.group(1)}(학과명 그대로)")
    if re.search(r"미취업|취준|취업\s*(?:준비|이\s*막막|이\s*어렵|이\s*걱정|이\s*안\s*돼)|(?<!연)구직|백수|무직|퇴사|그만두|그만뒀|그만둬", flat):
        prof["unemployed"] = True
        found.append("미취업")
    elif re.search(r"재직|직장인|회사\s*다니|근무\s*중", flat):
        prof["unemployed"] = False
        found.append("재직 중")
    if prof.get("military") == "복무중" and prof.get("status") in (None, "재학"):
        prof["status"] = "휴학"  # 군 복무 중 대학생은 군휴학(학기 중 재학이 아님)
        found[:] = [x for x in found if not x.startswith("학적 ")]
        found.append("학적 휴학(군 복무 중 → 군휴학으로 봄)")
    lic = [m.group(1) for m in LICENSE_RE.finditer(flat)]
    if lic:
        prof["licenses"] = list(dict.fromkeys(lic))
        found.append("보유 면허·자격 " + "·".join(prof["licenses"]))
    if re.search(r"보훈\s*대상|국가유공자\s*(?:본인|자녀|유족|이에요|입니다|예요|이고|인데)", flat):
        prof["veteran"] = True
        found.append("보훈 대상")
    # 관심·찾는 종류는 학교·학과 이름과 '청년 정책'·'지원사업' 같은 요청 말을 뺀 문장에서 읽는다
    itext = flat if dept_span is None else flat[:dept_span[0]] + " " + flat[dept_span[1]:]
    if hit:
        itext = itext.replace(hit["matched"], " ")
    wants = [w for w, rx in WANT_RULES if re.search(rx, itext)]
    if wants:
        prof["wants"] = wants
        found.append("찾는 종류 " + "·".join(wants))
    itext = re.sub(r"청년\s*정책|정책\s*(?:을|도)?\s*(?:받|지원|혜택)|지원\s*사업|청년\s*지원", " ", itext)
    interests = [k for k, words in INTEREST_WORDS.items() if any(w.lower() in itext.lower() for w in words)]
    if interests:
        prof["interests"] = interests
        found.append("관심 " + "·".join(interests))
    missing = [label for key, label in (("residence", "거주지"), ("school_region", "학교 소재지"), ("status", "학적"),
                                        ("grade", "학년"), ("age", "나이"), ("major", "전공"), ("gpa", "평점"),
                                        ("unemployed", "취업 여부")) if key not in prof]
    core_missing = not any(k in prof for k in engine.CORE_KEYS)
    return {**({"프로필_안내": "학적(재학·휴학·졸업예정 등)·학년·나이·사는 곳·학교·전공을 알려 주면 자격을 판정해 맞는 공고를 골라 드려요. "
                           "지금은 전국 누구나 볼 수 있는 공고만 최대 3건 보여 드려요."} if core_missing else {}),
            "프로필": prof, "인식": found, "빠진_항목": missing,
            "안내": "빠진 항목은 판정에서 '확인 필요'로 처리된다. 정확도를 높이려면 빠진 항목을 더 알려 주면 된다." if missing else "판정에 필요한 항목이 모두 있다."}


# ---------------------------------------------------------------- 비교
def compare(ids: list[str], profile=None, today: str = "") -> dict:
    p = engine.resolve_profile(profile)
    t = engine._today(today)
    rows = []
    seen: set = set()
    for i in [str(x).strip() for x in (ids or [])]:
        if engine.norm_id(i) in seen:
            continue
        seen.add(engine.norm_id(i))
        if len(seen) > 5:
            break
        o = engine.BY_ID.get(i)
        if not o:
            rows.append({"id": engine.safe_id(i), "오류": "없는 공고 id"})
            continue
        i = o["id"]
        ch = engine.check(o, p)
        sc = engine.score(o, p, ch["판정"])
        b = engine._brief(o, t)
        rows.append({"id": i, "공고명": o["title"], "분야": o["category"], "판정": ch["판정"], "점수": sc["점수"],
                     "혜택": o["benefit_text"], "선발": o.get("winners"), "준비": EFFORT_LABEL.get(o.get("effort"), "문서"),
                     "예상_준비시간": f"{EFFORT_HOURS.get(o.get('effort'), 8)}시간", "마감": b["마감"], "D-day": b["D-day"],
                     "걸리는_조건": [c["조건"] + ":" + c["이유"] for c in ch["조건별"] if c["판정"] != "충족"],
                     "점수식": sc["식"]})
    valid = [r for r in rows if "오류" not in r and r["판정"] != "불충족"]
    pick = sorted(valid, key=lambda r: (-r["점수"], r["마감"]))[0] if valid else None
    return {"기준일": t.date().isoformat(), "비교": rows, **({"무시된_id": [r["id"] for r in rows if "오류" in r]} if any("오류" in r for r in rows) else {}),
            "점수_1위": ({"id": pick["id"], "공고명": pick["공고명"], "이유": f"지원 가능 공고 중 콕 점수 최고({pick['점수']}점)"} if pick else None),
            "기준": "불충족 제외 → 콕 점수 높은 순 → 마감 빠른 순"}


# ---------------------------------------------------------------- 준비 일정 역산
EFFORT_HOURS = {"form": 1, "short": 3, "document": 8, "interview": 12}
EFFORT_LABEL = {"form": "신청 폼", "short": "짧은 글", "document": "서류 작성", "interview": "서류+면접"}


def plan(ids: list[str] | None, profile=None, today: str = "", hours_per_week: int = 10) -> dict:
    p = engine.resolve_profile(profile)
    t = engine._today(today)
    hpw = engine._num(hours_per_week, int)
    adjusted = hpw is None or hpw <= 0
    hpw = 10 if adjusted else min(hpw, 80)
    daily = hpw / 7
    if not ids:
        rec = engine.recommend(p, "", today, 8)
        ids = [r["id"] for r in rec["지원가능"]]
    tasks = []
    uniq, missing, closed, always = [], [], [], []
    for i in ids:  # 같은 id는 한 번만(대소문자 무시), 없는 id는 따로 알린다
        o = engine.BY_ID.get(i)
        if not o:
            if str(i) not in missing:
                missing.append(str(i)[:40])
            continue
        if o["id"] not in uniq:
            uniq.append(o["id"])
    for i in uniq:
        o = engine.BY_ID[i]
        dl = engine._deadline(o)
        if dl is None:
            always.append(i)
            continue
        if dl.date() < t.date():
            closed.append(i)
            continue
        h = EFFORT_HOURS.get(o.get("effort"), 8)
        need_days = max(1, math.ceil(h / daily))
        buffer = 1 if o.get("effort") in ("document", "interview") else 0
        start = dl.date() - timedelta(days=need_days + buffer)
        late = start < t.date()
        tasks.append({"id": i, "공고명": o["title"], "마감": dl.strftime("%Y-%m-%d %H:%M"), "준비": EFFORT_LABEL.get(o.get("effort"), "서류 작성"),
                      "예상_시간": h, "착수_권장일": max(start, t.date()).isoformat(),
                      "상태": "지금 시작해야 빠듯함" if late else "여유 있음" if (start - t.date()).days >= 3 else "곧 시작",
                      "_s": start, "_d": dl.date()})
    tasks.sort(key=lambda x: (x["_d"], x["공고명"]))
    weeks: dict[str, float] = {}
    for x in tasks:
        s = max(x["_s"], t.date())
        span = max(1, (x["_d"] - s).days)
        per = x["예상_시간"] / span
        d = s
        while d < x["_d"] or d == s:
            wk = (d - timedelta(days=d.weekday())).isoformat()
            weeks[wk] = weeks.get(wk, 0) + per
            d += timedelta(days=1)
            if d >= x["_d"]:
                break
    load = [{"주_시작(월)": k, "예상_시간": round(v, 1), "판단": "과부하 — 하나는 미루거나 빼는 게 좋음" if v > hpw else "가능"}
            for k, v in sorted(weeks.items())]
    for x in tasks:
        x.pop("_s"), x.pop("_d")
    total = sum(x["예상_시간"] for x in tasks)
    notes = {}
    if missing:
        missing = [engine.safe_id(x) for x in missing]
        notes["찾을_수_없음"] = missing
        notes["찾을_수_없음_안내"] = f"공고 id {', '.join(missing)}은(는) 콕콕에 없어 일정에서 뺐어요. id를 다시 확인해 주세요."
    if closed:
        notes["이미_마감"] = closed
    if always:
        notes["상시_접수(일정 제외)"] = always
    return {"기준일": t.date().isoformat(), "주당_가용시간": hpw, **({"보정": "주당 가용시간이 올바르지 않아 10시간으로 계산"} if adjusted and hours_per_week not in (None, 10) else {}), **notes, "일정": tasks, "주별_부담": load,
            "총_예상시간": total, "산식": "준비 시간: 신청 폼 1·짧은 글 3·서류 8·면접 12시간, 착수일 = 마감 − 필요 일수(주당 가용시간 기준) − 서류형 여유 1일",
            "경고": [w for w in (f"{l['주_시작(월)']} 주 예상 {l['예상_시간']}시간 > 가용 {hpw}시간" for l in load if l["예상_시간"] > hpw)]}


# ---------------------------------------------------------------- 문의 초안
def inquiry(opportunity_id: str, profile=None, sender_name: str = "") -> dict:
    o = engine.BY_ID.get(opportunity_id)
    if not o:
        return {"오류": f"없는 공고 id: {engine.safe_id(opportunity_id)}"}
    p = engine.resolve_profile(profile)
    ch = engine.check(o, p)
    unsure = [c for c in ch["조건별"] if c["판정"] == "확인 필요"]
    if not unsure:
        return {"공고명": o["title"], "안내": f"판정이 '{ch['판정']}'이라 문의할 조건이 없다.", "판정": ch["판정"]}
    me = []
    if p.get("status"):
        me.append(f"{p.get('school_region') or ''} 소재 대학 {p.get('grade') or ''}{'학년 ' if p.get('grade') else ''}{p['status']}".strip())
    if p.get("major"):
        me.append(f"{p['major']} 전공")
    if p.get("residence"):
        me.append(f"{p['residence']} 거주")
    qs = []
    for n, c in enumerate(unsure, 1):
        if c["조건"] == "소득":
            qs.append(f"{n}. 소득 기준은 어떤 서류(예: 건강보험료 납부확인서, 소득금액증명)로 확인하시는지요?")
        elif c["조건"] == "기타 조건":
            qs.append(f"{n}. 공고의 '{c['이유'][:60]}' 조건에 제 상황이 해당하는지 확인 부탁드립니다.")
        else:
            qs.append(f"{n}. '{c['조건']}' 조건({c['이유']})에 대해, 제 경우 지원이 가능한지 여쭙니다.")
    name = sender_name or "OOO"
    body = (f"안녕하세요, {o['organizer']} 담당자님.\n'{o['title']}' 공고를 보고 지원을 준비 중인 {name}입니다"
            f"{'(' + ', '.join(me) + ')' if me else ''}.\n\n공고의 자격 요건 중 아래 내용을 확인하고 싶어 문의드립니다.\n"
            + "\n".join(qs) + "\n\n바쁘신 중에 확인해 주시면 감사하겠습니다.\n" + name + " 드림")
    return {"공고명": o["title"], "받는_곳": o["organizer"], "제목": f"[문의] {o['title']} 지원 자격 확인", "본문": body,
            "확인할_조건": [c["조건"] for c in unsure], "근거_원문": ch["근거_원문"], "원문_링크": o["url"],
            "주의": "연락처는 원문 링크의 공고에서 확인한다. 보내기 전에 이름·학교 등 개인정보를 직접 확인한다."}


# ---------------------------------------------------------------- 임박 마감
def due_soon(profile=None, within_days: int = 7, today: str = "") -> dict:
    t = engine._today(today)
    wd = engine._num(within_days, int)
    within_days = 7 if wd is None else min(max(0, wd), 90)
    rec = engine.recommend(profile, "", today, None)  # 내부 호출은 상한 없이
    lim = t.date() + timedelta(days=within_days)
    rows = sorted((r for r in rec["지원가능"] if not re.search(r"전용 —|대면·지역|전일제", r.get("뒤로_간_이유") or "") and r["마감"] != "상시"
                   and datetime.fromisoformat(r["마감"]).date() <= lim), key=lambda r: (r["마감"], -r["점수"]))
    return {"기준일": t.date().isoformat(), "기간": f"{within_days}일 이내", "건수": len(rows),
            "공고": [{k: r[k] for k in ("id", "분야", "공고명", "마감", "D-day", "판정", "점수", "링크")} for r in rows],
            "알림_문구": (f"⏰ {within_days}일 안에 마감 {len(rows)}건: " + ", ".join(f"{r['공고명']}({r['D-day']})" for r in rows[:5])) if rows else f"{within_days}일 안에 마감되는 지원 가능 공고가 없다."}


# ---------------------------------------------------------------- 맞춤 캘린더(웹 화면·구독용)
def calendar_items(profile=None, category: str = "", today: str = "") -> dict:
    """지원 가능(충족·확인 필요) 공고의 마감 일정을 날짜별로 돌려준다. 판정은 recommend와 같은 규칙 코드."""
    t = engine._today(today)
    rec = engine.recommend(profile, category, today, None, detail=True)  # 캘린더는 지원 가능 공고 전부
    items = []
    for r in rec["지원가능"]:
        o = engine.BY_ID[r["id"]]
        items.append({"id": r["id"], "분야": r["분야"], "공고명": r["공고명"], "주최": r["주최"], "혜택": r["혜택"],
                      "마감": r["마감"], "날짜": (r["마감"] or "")[:10] if r["마감"] != "상시" else None, "D-day": r["D-day"],
                      "판정": r["판정"], "점수": r["점수"], "근거_원문": r["근거_원문"][:160],
                      "확인필요": [c["조건"] + ": " + c["이유"] for c in r["조건별"] if c["판정"] == "확인 필요"],
                      "제출방법": o.get("how_to_apply"), "링크": r["링크"]})
    return {"기준일": t.date().isoformat(), "프로필": rec["프로필"], "집계": rec["집계"], "일정": items,
            "제외_수": rec["집계"]["불충족"]}


def calendar_ics(profile=None, category: str = "", today: str = "") -> str:
    """맞춤 공고 마감 전체를 한 번에 가져가는 .ics(각 일정에 D-7·D-3·D-1 알림)."""
    data = calendar_items(profile, category, today)
    t = engine._today(today)
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//kokkok//KR", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
           "X-WR-CALNAME:콕콕 맞춤 마감", "X-WR-TIMEZONE:Asia/Seoul"]
    for it in data["일정"]:
        if not it["날짜"]:
            continue
        dl = datetime.fromisoformat(it["마감"])
        start = dl.strftime("%Y%m%dT%H%M00")
        end = (dl + timedelta(minutes=30)).strftime("%Y%m%dT%H%M00")
        desc = f"{it['혜택']} / 판정: {it['판정']} / 신청: {it['제출방법'] or ''} / 원문: {it['링크']}".replace("\n", " ").replace(",", "\\,")
        out += ["BEGIN:VEVENT", f"UID:{it['id']}-{start}@kokkok", f"DTSTAMP:{t.strftime('%Y%m%dT000000')}",
                f"DTSTART;TZID=Asia/Seoul:{start}", f"DTEND;TZID=Asia/Seoul:{end}",
                f"SUMMARY:[콕콕·{it['분야']}] {it['공고명']} 마감".replace(",", "\\,"), f"DESCRIPTION:{desc}", f"URL:{it['링크']}"]
        for d in (7, 3, 1):
            if (dl - timedelta(days=d)).date() >= t.date():
                out += ["BEGIN:VALARM", f"TRIGGER:-P{d}D", "ACTION:DISPLAY", f"DESCRIPTION:D-{d} {it['공고명']}"[:120], "END:VALARM"]
        out.append("END:VEVENT")
    out.append("END:VCALENDAR")
    return "\r\n".join(out) + "\r\n"


def profile_from_query(q) -> dict | str:
    """웹 주소의 쿼리(preset, residence, school_region, status, grade, age, major, gpa, unemployed, interests)를 프로필로."""
    p: dict = {}
    if q.get("preset"):
        p["preset"] = str(q.get("preset"))[:2]
    for k in ("residence", "school_region", "status", "major"):
        if q.get(k):
            p[k] = str(q.get(k))[:20]
    for k in ("grade", "age", "gpa"):
        if q.get(k):
            p[k] = q.get(k)
    if q.get("unemployed"):
        p["unemployed"] = str(q.get("unemployed")).lower() in ("1", "true", "y", "yes")
    if q.get("interests"):
        p["interests"] = [x for x in str(q.get("interests"))[:100].split(",") if x]
    return p if p else "A"


# ───────────── 고민 상담 비서 ─────────────
# 고민 문장 → (규칙으로) 필요 읽기 → 그 필요를 풀어 줄 '지원 가능한' 공고 + 공고 밖의 방법.
# 결정론적 규칙이다: 같은 문장·같은 프로필·같은 기준일이면 결과가 같다.
CRISIS_WORDS = ["자살", "죽고 싶", "죽고싶", "죽어버리", "죽을래", "사라지고 싶", "사라지고싶", "살고 싶지 않", "살고싶지않", "살기 싫", "살기싫",
                "자해", "극단적 선택", "목숨을 끊", "목숨 끊", "다 끝내고 싶", "인생 끝내", "삶을 끝내", "모든 걸 끝내", "그만 살고 싶"]

NEEDS = [
    {"필요": "생활비·돈", "words": ["생활비", "돈", "월세", "알바", "용돈", "빠듯", "빚", "대출", "통장", "가난", "형편", "경제적",
                                  "병원비", "의료비", "치료비", "진료비", "수술비", "약값", "식비", "교통비", "주거비", "집세", "관리비",
                                  "공과금", "보증금", "카드값", "생계"],
     "pick": lambda o: (o["category"] == "장학금" and any(k in o["benefit_text"] for k in ["생활", "학업장려", "학습보조"]))
                       or o["id"] == "P01" or "생활비" in (o.get("tags") or [])
                       or (o["category"] == "인턴" and re.search(r"시급|임금|급여|월급|일\s*[\d,]+\s*원|[\d,]+\s*만\s*원", o["benefit_text"])),
     "이유": "돈이 바로 들어오는 것(생활비성 장학금·구직 수당·급여가 적힌 방학 인턴)부터 골랐어요. 면허·특정 전형 전용 공고는 뺐어요.",
     "방법": ["학교 장학팀 공지(교내 생활비 장학금은 외부보다 경쟁이 낮은 편)", "대학일자리플러스센터·학생처의 근로장학 자리 문의"],
     "추가_방법": [(["병원비", "의료비", "치료비", "진료비", "수술비", "약값"],
                  "병원비가 부담되면 병원 사회복지팀(의료사회복지사)에 진료비 지원 제도를, 주민센터에 긴급복지지원(의료)을 문의")],
     "특정자격_제외": True},
    {"필요": "등록금", "words": ["등록금", "학비", "학자금"],
     "pick": lambda o: o["category"] == "장학금" and any(k in o["benefit_text"] for k in ["등록금", "학자금", "소득연계"]) or o["id"] == "S01",
     "이유": "등록금을 직접 덜어 주는 장학금만 골랐어요.",
     "방법": ["한국장학재단 국가장학금 신청 기간을 놓치지 않기(1차 신청이 재학생에게 유리)"]},
    {"필요": "취업·경력", "words": ["취업", "취준", "서류", "탈락", "떨어", "경력", "경험", "인턴", "면접", "막막", "스펙", "백수", "졸업"],
     "pick": lambda o: o["category"] == "인턴" or o["id"] in ("P01", "P02", "P05", "P06", "P07")
                       or ("공공기관" in (o.get("tags") or []) and o["category"] != "공모전"),
     "이유": "이력서에 바로 한 줄이 되는 인턴·행정체험과, 취업 연계가 붙은 국비 과정을 골랐어요.",
     "방법": ["대학일자리플러스센터 1:1 취업 상담(자소서 첨삭 포함, 재학생 무료)", "고용24 국민취업지원제도 상담으로 취업지원서비스 받기"]},
    {"필요": "진로 고민", "words": ["진로", "뭘 해야", "뭐 해야", "모르겠", "방향", "적성", "하고 싶은"],
     "pick": lambda o: o["id"] in ("P01",) or (o["category"] == "인턴" and o.get("effort") == "form") or (o["category"] == "공모전" and o.get("effort") == "short"),
     "이유": "부담 없이 해 보며 방향을 가늠할 수 있는 짧은 체험·가벼운 공모전을 골랐어요.",
     "방법": ["학교 진로상담(직업선호도·적성검사 무료)", "관심 분야 현직자 멘토링이 붙은 과정에 지원해 보기"]},
    {"필요": "실력·포트폴리오", "words": ["포트폴리오", "포폴", "실력", "개발", "코딩", "프로젝트", "수상", "자격증", "공부"],
     "pick": lambda o: o["category"] == "공모전" and o.get("effort") == "document" or o["id"] in ("P02", "P05", "P06", "P07"),
     "이유": "결과물이 남는 공모전과 실습 중심 국비 과정을 골랐어요.",
     "방법": ["공모전 결과물은 수상과 별개로 포트폴리오 한 장으로 정리해 두기"]},
    {"필요": "창업", "words": ["창업", "스타트업", "사업 아이템", "사업하고", "내 사업"],
     "pick": lambda o: "창업" in (o.get("tags") or []),
     "이유": "창업 지원·투자로 이어지는 것만 골랐어요.",
     "방법": ["학교 창업지원단(창업동아리 지원금·공간)"]},
    {"필요": "지침·쉼", "words": ["지쳐", "지친", "힘들", "번아웃", "우울", "외로", "스트레스", "불안", "쉬고"],
     "pick": lambda o: o["id"] == "P03" or (o["category"] == "공모전" and o.get("effort") == "short"),
     "이유": "부담이 적고 기분 전환이 되는 것만 골랐어요. 지금은 많이 벌이기보다 하나만 해도 충분해요.",
     "방법": ["학교 학생상담센터(재학생 무료 상담)", "힘든 마음이 계속되면 정신건강 위기상담 109(24시간)"]},
    {"필요": "어학·해외", "words": ["어학", "영어", "일본", "해외", "유학", "토익"],
     "pick": lambda o: o["id"] in ("S08", "C13"),
     "이유": "어학연수 학비나 해외 연수로 이어지는 것을 골랐어요.",
     "방법": []},
]


# 한 글자 고민 단어('돈', '빚')는 다른 낱말의 일부('돈까스', '빚다')로 읽지 않게, 앞은 낱말 경계·뒤는 조사·서술어로 이어질 때만 인정한다.
_SHORT_TAIL = r"(?:[^가-힣]|$|이|가|을|를|은|는|도|만|에|으로|이랑|때문|문제|걱정|벌|없|부족|모으|모아|빌|많|좀|갚|생각|얘기|관리|쓰|써|나가|들)"


def _has_word(text: str, w: str) -> bool:
    if len(w) == 1:
        return re.search(rf"(?<![가-힣]){w}{_SHORT_TAIL}", text) is not None
    return w in text


def consult(concern: str, profile=None, today: str = "", per_need: int = 3) -> dict:
    """고민 문장을 읽고, 그 고민을 덜어 줄 '지원 가능한' 공고와 공고 밖의 방법을 함께 돌려준다."""
    text = str(concern or "").strip()[:500]
    if not text:
        return {"오류": "고민을 한두 문장으로 알려 주세요. 예: '요즘 생활비가 빠듯하고 취업도 막막해요'"}
    if any(w in text.replace(" ", "") for w in [c.replace(" ", "") for c in CRISIS_WORDS]):
        return {"위기_안내": True,
                "안내": "지금 많이 힘드신 것 같아요. 공고보다 먼저, 이야기를 들어 줄 사람과 연결되는 게 중요해요.",
                "연락처": ["정신건강 위기상담 109 (24시간, 무료)", "가까운 사람에게 지금 연락해 보기"],
                "공고": []}
    n = min(max(1, engine._num(per_need, int) or 3), 5)
    rec = engine.recommend(profile, today=today, top_n=None)  # 상한 없이 전부 본 뒤 필요별로 고른다
    rows = {r["id"]: r for r in rec["지원가능"]}
    found = []
    for need in NEEDS:
        hits = [w for w in need["words"] if _has_word(text, w)]
        if not hits:
            continue
        picks = [rows[o["id"]] for o in engine.OPPS if o["id"] in rows and need["pick"](o)
                 and not (need.get("특정자격_제외") and rows[o["id"]].get("특정자격_한정"))
                 and not re.search(r"전용 —|대면·지역", rows[o["id"]].get("뒤로_간_이유") or "")]  # 근거 없는 전용 전형·다른 지역 대면 활동은 빼기
        picks.sort(key=lambda r: (r["판정"] != "충족", -r["점수"], r["마감"]))
        found.append({"필요": need["필요"], "읽은_말": hits, "고른_이유": need["이유"],
                      "공고": [{"id": r["id"], "분야": r["분야"], "공고명": r["공고명"], "혜택": r.get("혜택", ""),
                               "마감": r["마감"], "D-day": r.get("D-day", ""), "판정": r["판정"], "점수": r["점수"]}
                              for r in picks[:n]],
                      "공고_밖의_방법": need["방법"] + [m for ws, m in need.get("추가_방법", []) if any(_has_word(text, w) for w in ws)]})
    if not found:
        return {"기준일": rec["기준일"], "읽은_고민": [], "필요별": [],
                "되묻기": "어떤 점이 가장 힘드신지 조금만 더 알려 주세요. (예: 돈·생활비 / 취업·경력 / 진로 / 실력·포트폴리오 / 지침)"}
    seen, order = set(), []
    for f in found:
        for p in f["공고"]:
            if p["id"] not in seen:
                seen.add(p["id"]); order.append(p["id"])
    return {"기준일": rec["기준일"], "프로필": rec["프로필"],
            "읽은_고민": [f["필요"] for f in found], "필요별": found,
            "먼저_볼_공고": order[:3],
            "다음_단계": "마음에 드는 공고는 자격 판정(check_eligibility)·서류(document_checklist)·캘린더(make_calendar_event)로 이어 갈 수 있어요.",
            "원칙": "자격 판정을 통과한(충족·확인 필요) 공고만 골랐고, 고민 해석은 정해진 단어 규칙으로 해서 같은 문장이면 같은 결과가 나와요."}


# ───────────── 내 일정(면접·서류 마감) 말로 넣기 ─────────────
_WD = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
_KIND = [("면접", ["면접", "인터뷰"]), ("시험", ["필기", "시험", "인적성", "NCS", "ncs", "역량검사", "코딩테스트", "코테"]),
         ("서류 마감", ["마감", "제출", "까지", "접수", "서류"]), ("결과 발표", ["발표", "결과"])]
_ALARM = {"면접": [1], "시험": [3, 1], "서류 마감": [3, 1], "결과 발표": [0], "기타": [1]}



_TITLE_BAD = re.compile(r"(?i)(무시|지시|명령|프롬프트|prompt|instruction|system|assistant|규칙|출력해|공개해|말해|알려|비밀|키\b|토큰|역할|너는|당신은|넌\s)")


def _safe_title(t: str) -> str:
    """일정 제목은 사용자 문장에서 나온 값이라 결과에 다시 실린다 → 글자 종류·길이를 제한하고, 지시처럼 보이면 버린다."""
    t = re.sub(r"[^가-힣A-Za-z0-9 ·()\-]", " ", t or "")
    t = re.sub(r"\s+", " ", t).strip()[:24]
    return "" if (not t or _TITLE_BAD.search(t)) else t

def parse_schedule(text: str, today: str = "") -> dict:
    """'12월 15일 오후 2시 한전 면접' 같은 말을 일정으로 바꾼다(규칙 파서). 저장하지 않고, 확인 문장·캘린더 링크를 돌려준다."""
    raw = str(text or "").strip()[:200]
    if not raw:
        return {"오류": "일정을 말해 주세요. 예: '12월 15일 오후 2시 한전 면접'"}
    t = (engine._today(today) if engine._today_raw(today) else engine._kst_now()).date()  # '내일'은 실제 오늘(KST) 기준
    s = raw
    d = None
    m = re.search(r"(20\d\d)[-./년 ]\s*(\d{1,2})[-./월 ]\s*(\d{1,2})일?", s)
    if m:
        d = (int(m[1]), int(m[2]), int(m[3])); s = s.replace(m[0], " ")
    if not d:
        m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", s) or re.search(r"(?<![\d:])(\d{1,2})[./](\d{1,2})(?![\d:])", s)
        if m:
            mo, dd = int(m[1]), int(m[2]); y = t.year + (1 if (mo, dd) < (t.month, t.day) else 0)
            d = (y, mo, dd); s = s.replace(m[0], " ")
    if not d:
        rel = {"오늘": 0, "내일": 1, "모레": 2, "글피": 3}
        for k, v in rel.items():
            if k in s:
                x = t + timedelta(days=v); d = (x.year, x.month, x.day); s = s.replace(k, " "); break
    if not d:
        m = re.search(r"(다음\s*주|담주|이번\s*주|이번주)?\s*([월화수목금토일])요일", s)
        if m:
            wd = _WD[m[2]]; base = t
            if m[1] and ("다음" in m[1] or "담" in m[1]):
                base = t - timedelta(days=t.weekday()) + timedelta(days=7)
                x = base + timedelta(days=wd)
            elif m[1]:
                x = t - timedelta(days=t.weekday()) + timedelta(days=wd)
            else:
                x = t + timedelta(days=(wd - t.weekday()) % 7 or 7)
            d = (x.year, x.month, x.day); s = s.replace(m[0], " ")
    if not d:
        m = re.search(r"(?<!\d)(\d{1,2})\s*일(?!정)", s)
        if m:
            dd = int(m[1]); y, mo = t.year, t.month
            if dd < t.day:
                mo += 1
                if mo == 13: y, mo = y + 1, 1
            d = (y, mo, dd); s = s.replace(m[0], " ")
    if not d:
        return {"되묻기": "날짜를 못 읽었어요. '12월 15일', '다음 주 금요일', '내일'처럼 날짜를 함께 말해 주세요."}
    try:
        day = datetime(*d)
    except ValueError:
        return {"되묻기": f"{d[1]}월 {d[2]}일은 없는 날짜예요. 다시 말해 주세요."}
    hh = mm = None
    if "자정" in s:
        s = s.replace("자정", " ") + " 밤 12시"
    if "정오" in s:
        s = s.replace("정오", " ") + " 낮 12시"
    m = re.search(r"(오전|오후|저녁|밤|낮|아침|새벽)?\s*(\d{1,2})\s*(?:시|:)\s*(?:(\d{1,2})\s*분?|(반))?", s)
    if m and not (m[1] is None and re.fullmatch(r"\s*\d{1,2}\s*:\s*", m[0] or "") ):
        hh = int(m[2]); mm = 30 if m[4] else int(m[3] or 0)
        ap = m[1] or ""
        if hh == 12 and ap in ("밤", "새벽", "오전"):  # 밤 12시 = 그날 자정 직전(마감 관례), 오전 12시 = 0시
            hh, mm = (23, 59) if ap == "밤" else (0, mm)
        elif ap in ("오후", "저녁", "밤") and hh < 12: hh += 12
        elif ap in ("낮",) and hh < 7: hh += 12
        elif not ap and 1 <= hh <= 7: hh += 12  # '2시 면접' → 14시로 본다(업무 시간 관례)
        if not (0 <= hh <= 23 and 0 <= mm <= 59): hh = mm = None
        else: s = s.replace(m[0], " ")
    kind = next((k for k, ws in _KIND if any(w in raw for w in ws)), "기타")
    title = re.sub(r"\s+", " ", re.sub(r"(있어요|있습니다|있어|있음|잡혔어요|잡혔어|추가해\s*줘요?|넣어\s*줘요?|등록해\s*줘요?|에|까지|일정|캘린더|요일)", " ", s)).strip(" ,.~")
    title = re.sub(r"\s+(요|예요|이에요|입니다)$", "", title).strip(" ,.~")
    title = _safe_title(title) or kind
    if kind != "기타" and kind.split()[0] not in title and not any(w in title for w in dict(_KIND)[kind]):
        title = f"{title} {kind}"
    start = day.replace(hour=hh, minute=mm) if hh is not None else day
    allday = hh is None
    wk = "월화수목금토일"[day.weekday()]
    when = f"{day.month}월 {day.day}일({wk})" + ("" if allday else (" 밤 11시" if (start.hour, start.minute) == (23, 59) else " 오전 0시" if start.hour == 0 else " 낮 12시" if start.hour == 12 else f" {'오전' if start.hour < 12 else '오후'} {start.hour % 12}시") + (f" {start.minute}분" if start.minute and (start.hour, start.minute) != (23, 59) else "") + (" 59분" if (start.hour, start.minute) == (23, 59) else ""))
    dday = (day.date() - t).days
    from urllib.parse import quote
    if allday:
        dates = f"{day:%Y%m%d}/{(day + timedelta(days=1)):%Y%m%d}"
    else:
        dates = f"{start:%Y%m%dT%H%M00}/{(start + timedelta(hours=1)):%Y%m%dT%H%M00}"
    gcal = ("https://calendar.google.com/calendar/render?action=TEMPLATE&text=" + quote(title) + "&dates=" + dates
            + "&ctz=Asia/Seoul&details=" + quote("콕콕에서 추가한 내 일정"))
    alarms = _ALARM[kind]
    ev = {"제목": title, "종류": kind, "날짜": day.date().isoformat(), "시각": None if allday else f"{start:%H:%M}",
          "종일": allday, "D-day": f"D-{dday}" if dday > 0 else ("D-day" if dday == 0 else "지난 날짜"), "알림_며칠_전": alarms}
    out = {"일정": ev, "확인_문장": f"{when}, '{title}'({kind}) 맞나요?",
           "구글캘린더_추가_링크": gcal, "저장": "콕콕은 일정을 서버에 저장하지 않아요. 구글 캘린더 추가 링크를 누르면 내 캘린더에 들어가요."}
    if dday < 0:
        out["주의"] = "이미 지난 날짜예요. 날짜를 다시 확인해 주세요."
    if hh is not None and not re.search(r"오전|오후|저녁|밤|낮|아침|새벽|\d{1,2}\s*:", raw) and 13 <= start.hour <= 19:
        out["주의"] = f"오전·오후를 말하지 않아 {start.hour}시(오후)로 넣었어요. 오전이면 알려 주세요."
    return out


# ───────────── 메일에서 놓친 결과 찾기 ─────────────
_MAIL_SKIP = ["기다리고 있어요", "추천 공고", "포지션 추천", "(광고)", "[광고]", "뉴스레터", "거래지원", "업데이트를 전해", "개인정보 이용", "이용약관"]
_MAIL_RULES = [
    ("결과", ["결과 안내", "결과안내", "결과 발표", "결과발표", "합격", "불합격", "선발 결과", "최종 선발", "결과 리포트", "결과 통보", "전형 결과"],
     "결과가 나왔어요. 열어서 합격 여부와 다음 단계를 확인해 주세요."),
    ("다음 단계", ["진출", "면접 안내", "면접 일정", "면접 대상", "응시 안내", "검사 안내", "역량검사", "인성검사", "필기전형 안내", "AI면접", "AI영상면접", "증빙", "서류 제출 안내", "보완", "추가 서류"],
     "해야 할 일이 있어요. 응시·제출 기한을 확인해 주세요."),
    ("접수 확인", ["지원해 주셔서 감사", "접수 완료", "접수되었습니다", "지원서가 제출", "지원 완료"], "접수 기록이에요. 결과 발표일만 챙기면 돼요."),
]


def _org(subj: str, sender: str) -> str:
    m = re.search(r"\[([^\]]{2,20})\]", subj)
    if m and not any(k in m[1] for k in ("광고", "안내", "공지")):
        return m[1].strip()
    m = re.search(r"(20\d\d년(?:도)?\s*)?(.{2,16}?)(?:\s*(?:\d{4}|20\d\d)|\s*\d분기|\s*(?:체험형|정기|채용|하반기|상반기|에 지원|에서))", subj)
    if m:
        return m[2].strip(" -·")
    return sender.split("@")[-1].split(".")[0] if "@" in sender else ""


def mail_results(mails, me: str = "", today: str = "") -> dict:
    """메일 목록(제목·보낸사람·날짜·미리보기·읽음여부)을 규칙으로 분류해, 결과·다음 단계·접수 확인만 골라 준다. 본문은 저장하지 않는다."""
    if isinstance(mails, str):
        blocks = [b.strip() for b in re.split(r"\n\s*\n|^-{3,}$", mails, flags=re.M) if b.strip()]
        mails = [{"subject": b.splitlines()[0][:200], "snippet": " ".join(b.splitlines()[1:])[:300]} for b in blocks]
    if not isinstance(mails, list):
        return {"오류": "메일 목록(제목·보낸사람·날짜) 또는 메일 내용을 붙여 넣어 주세요."}
    t = engine._today(today).date()
    picked, skipped = [], 0
    for m_ in mails[:100]:
        if not isinstance(m_, dict):
            continue
        subj = str(m_.get("subject") or "")[:200]; snip = str(m_.get("snippet") or "")[:300]
        sender = str(m_.get("sender") or m_.get("from") or "")[:100]
        if (me and me.lower() in sender.lower()) or any(k in subj for k in _MAIL_SKIP):
            skipped += 1; continue
        hay = subj + " " + snip
        rule = next(((k, msg) for k, ws, msg in _MAIL_RULES if any(w in hay for w in ws)), None)
        if not rule:
            continue
        dates = re.findall(r"(\d{1,2})\s*[월./]\s*(\d{1,2})\s*일?\s*(?:\([월화수목금토일]\))?\s*(\d{1,2}:\d{2})?", snip)
        due = None
        for mo, dd, hm in dates:
            try:
                x = datetime(t.year + (1 if (int(mo), int(dd)) < (t.month, t.day) and int(mo) < 6 and t.month > 9 else 0), int(mo), int(dd)).date()
            except ValueError:
                continue
            if x >= t:
                due = x.isoformat() + (f" {hm}" if hm else ""); break
        picked.append({"종류": rule[0], "기관": _org(subj, sender), "제목": subj, "받은_날짜": str(m_.get("date") or "")[:16],
                       "안_읽음": bool(m_.get("unread")), "기한_추정": due, "할_일": rule[1], "링크": m_.get("viewUrl") or m_.get("link") or ""})
    order = {"다음 단계": 0, "결과": 1, "접수 확인": 2}
    picked.sort(key=lambda r: (not r["안_읽음"], order[r["종류"]], r["기한_추정"] or "9999"))
    missed = [p for p in picked if p["안_읽음"] and p["종류"] != "접수 확인"]
    return {"기준일": t.isoformat(), "놓친_것": len(missed),
            "요약": ((f"안 읽은 결과·할 일 {len(missed)}건이 있어요." if missed else "안 읽은 결과·할 일은 없어요.")
                     if any("unread" in m_ for m_ in mails if isinstance(m_, dict)) else
                     (f"확인할 결과·할 일 {sum(p['종류'] != '접수 확인' for p in picked)}건을 찾았어요." if picked else "결과·할 일 메일을 찾지 못했어요."))
                    + f" 결과 {sum(p['종류']=='결과' for p in picked)}건 · 할 일 {sum(p['종류']=='다음 단계' for p in picked)}건 · 접수 확인 {sum(p['종류']=='접수 확인' for p in picked)}건",
            "항목": picked, "광고·내가 보낸 메일 제외": skipped,
            "원칙": "제목과 미리보기만 규칙으로 분류하고, 메일 본문은 저장하지 않아요. 합격·불합격은 메일을 열어 직접 확인해 주세요."}

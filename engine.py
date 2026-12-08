"""콕콕 판정·점수 엔진 — LLM 없이 규칙 코드로만 계산한다(같은 입력 → 같은 출력)."""
from __future__ import annotations

import math
import re

import json
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import schools

DATA_PATH = os.environ.get(
    "KOKKOK_DATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "opportunities.json")
)
DEMO_TODAY = "2026-12-08"  # 데모 모드 기준일(재현성용). 실시간 모드는 실제 날짜를 넘긴다.

with open(DATA_PATH, encoding="utf-8") as f:
    OPPS: list[dict] = json.load(f)


def safe_id(x) -> str:
    """결과에 다시 싣는 id는 공고 id 형식(영문 1~2자+숫자)일 때만 그대로, 아니면 입력값을 싣지 않는다."""
    s = str(x or "").strip()
    return s if re.fullmatch(r"[A-Za-z]{1,2}\d{1,3}", s) else "(형식이 맞지 않는 값)"


def norm_id(i) -> str:
    """공고 id 표기 통일: 앞뒤 공백 제거·대문자('s01' → 'S01')."""
    return "" if i is None or isinstance(i, (dict, list, bool)) else str(i).strip().upper()


class _IdMap(dict):
    """id 대소문자를 가리지 않는 공고 사전(BY_ID['s01'] == BY_ID['S01'])."""

    def __getitem__(self, k):
        return super().__getitem__(norm_id(k))

    def get(self, k, default=None):
        return super().get(norm_id(k), default)

    def __contains__(self, k):
        return super().__contains__(norm_id(k))


BY_ID = _IdMap({o["id"]: o for o in OPPS})

PRESETS = {
    "A": {
        "name": "프로필 A — 광주 4학년 취준생",
        "residence": "광주", "school_region": "광주", "status": "졸업예정", "grade": 4,
        "age": 25, "major": "컴퓨터공학", "gpa": None, "unemployed": True,
        "certs": ["정보처리기사", "SQLD"], "interests": ["IT", "데이터", "AI", "공공기관"],
    },
    "B": {
        "name": "프로필 B — 서울 2학년 재학생",
        "residence": "서울", "school_region": "서울", "status": "재학", "grade": 2,
        "age": 21, "major": "경영학", "gpa": 3.8, "unemployed": True,
        "certs": [], "interests": ["마케팅", "정책", "창업", "영상"],
    },
}

REGION_ALIAS = {
    "광주": ["광주", "광주광역시", "전남광주"], "전남": ["전남", "전라남도", "전남광주"],
    "서울": ["서울", "서울특별시"], "경기": ["경기", "경기도"], "강원": ["강원", "강원도", "강원특별자치도"],
    "충남": ["충남", "충청남도"], "충북": ["충북", "충청북도"], "제주": ["제주", "제주특별자치도"],
    "부산": ["부산"], "울산": ["울산"], "경남": ["경남", "경상남도"],
    "대구": ["대구"], "인천": ["인천"], "대전": ["대전"], "세종": ["세종"],
    "전북": ["전북", "전라북도", "전북특별자치도"], "경북": ["경북", "경상북도"],
}


def _norm_region(r: str | None) -> str | None:
    if not r:
        return None
    r = r.strip()
    for k, al in REGION_ALIAS.items():
        if any(r.startswith(a) for a in al):
            return k
    return r


def _kst_now() -> datetime:
    return datetime.now(timezone(timedelta(hours=9))).replace(tzinfo=None)


def base_date() -> datetime:
    """기본 기준일: 환경 변수 KOKKOK_BASE_DATE(YYYY-MM-DD)가 있으면 그 날, 없으면 max(데모 기준일, 오늘 KST).
    같은 날 같은 입력이면 항상 같은 결과이고, 심사 시점에 이미 마감된 공고는 나오지 않는다."""
    env = os.environ.get("KOKKOK_BASE_DATE", "").strip()
    if env:
        try:
            return datetime.fromisoformat(env[:10])
        except ValueError:
            pass
    demo = datetime.fromisoformat(DEMO_TODAY)
    now = _kst_now().replace(hour=0, minute=0, second=0, microsecond=0)
    return max(demo, now)


def _valid_date(x) -> bool:
    try:
        datetime.fromisoformat(str(x).strip()[:10])
        return bool(x)
    except ValueError:
        return False


def _today_raw(today) -> datetime | None:
    if not today or isinstance(today, (dict, list, bool)):
        return None
    try:
        return datetime.fromisoformat(str(today).strip()[:10])
    except ValueError:
        return None


def today_mode(today) -> str:
    """기준일을 어떻게 정했는지 한 줄로 알려 준다(결과에 표시)."""
    t = _today_raw(today)
    if t is None:
        return "기본 기준일(today 형식 오류로 대체)" if today else "기본 기준일(데모 기준일과 오늘 KST 중 늦은 날)"
    if _today(today) != t:
        return "기본 기준일로 보정(지난 날짜·먼 미래 날짜는 받지 않음)"
    return "지정 기준일"


def _today(today: str | None) -> datetime:
    """today가 올바른 YYYY-MM-DD이고 '오늘(KST) 이후 ~ 2100년 이전'이면 그 날, 아니면 기본 기준일.
    에이전트가 지난 연도를 넣어 마감된 공고가 되살아나는 일을 막는다(KOKKOK_ALLOW_PAST=1이면 과거 허용: 테스트·재현용)."""
    t = _today_raw(today)
    if t is not None:
        floor = _kst_now().replace(hour=0, minute=0, second=0, microsecond=0)
        if (t >= floor or os.environ.get("KOKKOK_ALLOW_PAST") == "1") and t.year < 2100:
            return t
    return base_date()


def _deadline(o: dict) -> datetime | None:
    d = o.get("deadline")
    return datetime.fromisoformat(d) if d else None


def _num(v, kind):
    try:
        if isinstance(v, bool):
            return None
        x = kind(str(v).strip().replace("세", "").replace("학년", ""))
        if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
            return None
        return x
    except (TypeError, ValueError, OverflowError):
        return None


def resolve_profile(profile: dict | str | None) -> dict:
    """'A'/'B' 또는 dict. dict 안에 preset 키가 있으면 그 위에 덮어쓴다. 숫자 항목은 숫자로 바꾸고, 바꿀 수 없으면 버린다(→ 확인 필요)."""
    if isinstance(profile, str):
        p = profile.strip().upper().replace("프로필", "").strip()
        if p in PRESETS:
            return dict(PRESETS[p])
        if p:  # 자유 문장이면 조용히 A로 바꾸지 않고 문장을 읽는다
            import features
            got = features.parse_profile(profile[:300]).get("프로필") or {}
            if got:
                return resolve_profile({**got, "name": "자기소개에서 읽은 프로필"})
        return {"name": "정보 없음", "interests": []}  # 읽을 게 없으면 시연 프로필로 바꾸지 않는다
    if not isinstance(profile, dict) or not profile:
        return {"name": "정보 없음", "interests": []}  # 빈 프로필 → 모든 조건 '확인 필요'(시연 프로필 A로 몰래 바꾸지 않음)
    base = dict(PRESETS.get(str(profile.get("preset", "")).upper(), {}))
    base.update({k: v for k, v in profile.items() if v is not None})
    for k, kind in (("age", int), ("grade", int), ("gpa", float)):
        if k in base and base[k] is not None:
            base[k] = _num(base[k], kind)
    if "unemployed" in base and isinstance(base["unemployed"], str):
        base["unemployed"] = base["unemployed"].strip().lower() in ("true", "1", "예", "네", "미취업", "yes")
    if isinstance(base.get("interests"), str):
        base["interests"] = [x.strip() for x in base["interests"].replace("·", ",").split(",") if x.strip()]
    if not isinstance(base.get("interests"), list):
        base["interests"] = [] if base.get("interests") in (None, "") else [str(base["interests"])]
    base["interests"] = [str(x) for x in base["interests"] if x is not None and not isinstance(x, (dict, list))][:20]
    for k in ("residence", "residence_local", "school_region", "major", "name", "school"):
        if k in base and base[k] is not None:
            base[k] = str(base[k])[:60] if not isinstance(base[k], (dict, list, bool)) else None
    if base.get("school"):
        base["school"] = schools.canon(base["school"])
        if not base.get("school_main"):
            base["school_main"] = schools.main_of(base["school"])
        if not base.get("school_region") and schools.region_of(base["school"]):
            base["school_region"] = schools.region_of(base["school"])
    if "status" in base:
        raw = str(base["status"] or "")
        if re.search(r"대학원|석사|박사", raw) and not base.get("education"):
            base["education"] = "대학원"
        base["status"] = _norm_status(base["status"])
    for k in ("foreigner", "disabled"):  # 선택 항목: 사용자가 말한 경우에만 쓴다(없으면 추측하지 않음)
        if k in base:
            base[k] = _bool_or_none(base[k])
    if "military" in base:
        base["military"] = MILITARY_SYN.get(str(base["military"]).replace(" ", "")) if isinstance(base["military"], str) else None
    if "veteran" in base:
        base["veteran"] = _bool_or_none(base["veteran"])
    for k in ("wants", "licenses"):  # 찾는 종류(정렬용)·보유 면허(전용 전형 근거) — 목록이 아니면 쉼표로 나눈다
        if k in base:
            v = base[k]
            if isinstance(v, str):
                v = [x.strip() for x in re.split(r"[,·/]", v) if x.strip()]
            v = [str(x).strip() for x in v if isinstance(x, (str, int))] if isinstance(v, (list, tuple, set)) else []
            if k == "wants":
                v = [WANT_SYN.get(x, x) for x in v]
                v = list(dict.fromkeys(x for x in v if x in WANTS))
            base[k] = [x[:20] for x in v][:10]
    if "education" in base:
        base["education"] = {"대학원": "대학원", "대학원생": "대학원", "석사": "대학원", "박사": "대학원",
                             "고졸": "고졸", "고등학교졸업": "고졸"}.get(str(base["education"] or "").replace(" ", ""))
    if base.get("status") == "고졸" and not base.get("education"):
        base["education"] = "고졸"
    if base.get("gpa") is not None and _num(base.get("gpa_scale"), float) == 4.3 and 0 <= base["gpa"] <= 4.3:
        base["gpa"] = round(base["gpa"] * 4.5 / 4.3, 2)  # 4.3 만점 평점 → 4.5 만점
        base["gpa_scale"] = 4.5
    return base


def _bool_or_none(v):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower() if v is not None and not isinstance(v, (dict, list)) else ""
    if s in ("true", "1", "예", "네", "yes", "y", "있음", "해당"):
        return True
    if s in ("false", "0", "아니오", "아니요", "no", "n", "없음", "해당없음"):
        return False
    return None


MILITARY_SYN = {"복무중": "복무중", "군복무중": "복무중", "현역": "복무중", "입대": "복무중",
                "전역": "전역", "제대": "전역", "군필": "전역", "예비군": "전역",
                "미필": "미필", "면제": "면제", "해당없음": "해당없음"}


STATUS_SYN = {"재학": "재학", "재학생": "재학", "재학중": "재학", "재학 중": "재학", "대학생": "재학",
              "휴학": "휴학", "휴학생": "휴학", "휴학중": "휴학", "휴학 중": "휴학",
              "졸업": "졸업", "졸업생": "졸업", "졸업자": "졸업", "기졸업": "졸업",
              "졸업예정": "졸업예정", "졸업 예정": "졸업예정", "졸업예정자": "졸업예정", "졸업 예정자": "졸업예정",
              "군휴학": "휴학", "군 휴학": "휴학", "입대휴학": "휴학", "취업휴학": "휴학", "취업 휴학": "휴학", "일반휴학": "휴학",
              "수료": "수료", "수료생": "수료", "졸업유예": "수료", "졸업 유예": "수료", "졸업유예생": "수료", "학점이수": "수료",
              "대학원생": "재학", "석사과정": "재학", "박사과정": "재학",
              "고졸": "고졸", "고등학교졸업": "고졸", "고등학교 졸업": "고졸", "고교졸업": "고졸", "고교 졸업": "고졸"}


def _norm_status(v):
    """학적 동의어를 표준값으로. 모르는 값은 None(→ '확인 필요')."""
    if v is None or isinstance(v, (dict, list, bool)):
        return None
    s = str(v).strip()
    return STATUS_SYN.get(s) or STATUS_SYN.get(s.replace(" ", ""))


MAJOR_FAMILY = [  # 전공 키워드 → 공고 태그(관심 분야). 원문 판정이 아니라 추천 순서용.
    (("컴퓨터", "소프트웨어", "정보", "전자", "AI", "인공지능", "데이터", "통계"), {"IT", "AI", "데이터"}),
    (("간호", "보건", "의학", "약학", "치위생", "물리치료", "작업치료", "방사선", "임상병리", "식품영양"), {"보건"}),
    (("토목", "건축", "건설", "도시", "교통"), {"건설", "공공기관"}),
    (("환경", "산림", "생명", "농", "해양", "에너지", "화학"), {"환경"}),
    (("디자인", "미술", "시각", "영상", "미디어", "신문방송"), {"디자인", "영상"}),
    (("음악", "공연", "체육", "무용", "연극", "예술"), {"문화"}),
    (("교육",), {"교육"}),
    (("경영", "경제", "회계", "무역", "금융", "관광", "호텔"), {"마케팅", "금융"}),
    (("행정", "정치", "사회복지", "법학", "심리"), {"정책", "공공기관"}),
    (("국어", "국문", "영어", "영문", "일어", "중어", "문예", "사학", "철학", "문헌"), {"글쓰기"}),
    (("전기",), {"공공기관", "IT", "환경"}),
    (("기계", "산업", "신소재", "재료", "항공", "자동차"), {"공공기관"}),
]


def major_tags(major) -> set:
    m = str(major or "")
    out = set()
    for keys, tags in MAJOR_FAMILY:
        if any(k in m for k in keys):
            out |= tags
    return out


# ---------------------------------------------------------------- 판정
def school_match(o: dict, p: dict):
    """학교 한정 공고와 프로필 학교 비교: True(같은 학교)·'본교'(분교생이 본교 공고)·False(다른 학교)·None(학교 모름)."""
    want = [schools.canon(x) for x in ((o.get("conditions") or {}).get("schools") or [])]
    sc = p.get("school")
    if not sc:
        return None
    if sc in want:
        return True
    main = p.get("school_main") or schools.main_of(sc)
    if main and main in want:
        return "본교"
    return False


def _next_term(o: dict) -> bool:
    """다음 학기·다음 해 지원 공고인가(제목에 2027·1학기, 또는 자격이 '2027년 기준'). 졸업예정자·학년 판정에 쓴다."""
    t = o.get("title", "")
    if re.search(r"2027\s*(?:년도|년|학년도)?\s*(?:1학기)?\s*기준", o.get("eligibility_text", "")):
        return True
    return o.get("category") == "장학금" and ("2027" in t or "1학기" in t)


def _next_basis(o: dict) -> bool:
    """자격(학년·학적)을 다음 학기 기준으로 보는 공고인가. '현재 기준'·'2026년 12월' 같이 지금 기준을 밝히면 아님."""
    q = o.get("eligibility_text", "")
    if re.search(r"2027\s*(?:년도|년|학년도)?\s*(?:1학기)?\s*기준", q):
        return True
    if re.search(r"현재\s*기준|2026년\s*\d{1,2}월", q):
        return False
    return _next_term(o)


REGION_NAMES = {"서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"}

# 대학원생 제외 문구('대학원생 제외', '제외대상: 수료생, 졸업생, 대학원생')
GRAD_EXCLUDED = re.compile(r"대학원생[^.\n]{0,15}(?:제외|불가)|(?:제외|불가)\s*(?:대상)?\s*[:：]?[^.\n]{0,25}대학원생")
# 국적: 대한민국 국적 한정(외국인 불충족) / '대한민국 국민 누구나'처럼 국민 대상으로만 적힌 문구(외국인 확인 필요)
NAT_STRICT = re.compile(r"대한민국\s*국적|국적\s*(?:소지|보유)|국적자|한국인\s*(?:재학생|학생)|내국인|대한민국\s*국민으로서")
NAT_SOFT = re.compile(r"대한민국\s*(?:국민|청년)|국민\s*누구나|전\s*국민|국민\s*누구|대한민국\s*전\s*국민")

# 계열 이름으로 적힌 전공 조건(예: '이공계')을 학과명으로 판정할 때 쓰는 단어. (해당 단어, 명백히 다른 계열 단어)
MAJOR_GROUPS = {
    "이공계": (["공학", "공과", "컴퓨터", "소프트웨어", "전기", "전자", "기계", "화학", "화공", "물리", "수학", "통계", "생명", "생물",
               "신소재", "재료", "건축", "토목", "환경", "에너지", "원자력", "항공", "조선", "해양", "지구", "천문", "대기", "자연과학",
               "농", "식품", "산림", "약학", "의예", "간호", "반도체", "데이터", "인공지능", "AI", "정보통신", "IT"],
             ["경영", "경제", "회계", "무역", "국문", "국어", "영문", "영어", "사학", "철학", "법", "행정", "정치", "외교", "사회학",
              "심리", "교육", "미술", "음악", "체육", "디자인", "연극", "영화", "신문방송", "미디어", "문헌정보", "관광", "중문", "일문", "불문", "독문"]),
}


def check(o: dict, p: dict) -> dict:
    c = o.get("conditions") or {}
    quote_ = o.get("eligibility_text", "")
    items = []  # (조건, 결과, 이유)

    def add(name, result, why):
        items.append({"조건": name, "판정": result, "이유": why})

    st = p.get("status")
    allowed = c.get("status_allowed")
    if allowed and "무관" not in allowed:
        eff = list(allowed)
        if "재학" in allowed and not c.get("exclude_graduating"):
            eff.append("졸업예정")
        if c.get("exclude_graduating") and st == "졸업예정":
            add("학적", "불충족", "졸업예정자는 지원 대상에서 제외")
        elif st is None:
            add("학적", "확인 필요", "프로필에 학적 정보 없음")
        elif st == "고졸":
            if "졸업" in allowed and (c.get("grade_min") is not None or c.get("grade_max") is not None or c.get("degree_required")):
                add("학적", "불충족", "고등학교 졸업(대학 미진학) — 대학 학년·학위 기준이 있는 공고라 '졸업'은 대학 졸업을 뜻함")
            elif "졸업" in allowed:
                add("학적", "확인 필요", "고등학교 졸업(대학 미진학) — 이 공고의 '졸업'이 대학 졸업을 뜻하는지 확인 필요")
            else:
                add("학적", "불충족", f"고등학교 졸업(대학 미진학)은 허용 학적({'·'.join(allowed)}, 대학 기준)이 아님")
        elif st == "수료" and "수료" not in allowed:
            add("학적", "확인 필요", "수료·졸업유예 — 이 공고가 재학생으로 인정하는지 확인 필요(학교·공고마다 다름)")
        elif st == "졸업예정" and "졸업예정" not in allowed and "재학" in allowed and _next_term(o):
            add("학적", "확인 필요", "졸업예정 — 다음 학기에도 재학 중이어야 하는지 확인 필요(2월 졸업이면 대상이 아닐 수 있음)")
        elif st in eff:
            add("학적", "충족", f"{st} → 허용({'·'.join(allowed)})")
        elif st == "휴학" and "재학" in allowed and _next_basis(o):
            add("학적", "확인 필요", "지금은 휴학 — 다음 학기에 복학해 재학생이 되면 해당될 수 있음")
        else:
            add("학적", "불충족", f"{st}은(는) 허용 학적({'·'.join(allowed)})이 아님")
    g = p.get("grade")
    g_note = ""
    if g is not None and st == "재학" and _next_basis(o) and (c.get("grade_max") is not None or c.get("grade_min") is not None):
        if g < 4:  # 12월 재학생은 2027-1학기에 한 학년 올라감(4학년은 그대로 — 학년 상한)
            g, g_note = g + 1, f"(다음 학기 기준 {g + 1}학년으로 계산)"
    if st == "고졸":
        pass  # 대학 학년 조건은 위 학적 판정으로 끝냄
    elif c.get("grade_max") is not None:
        if g is None:
            add("학년", "확인 필요", "프로필에 학년 없음")
        elif g <= c["grade_max"]:
            add("학년", "충족", f"{g}학년 ≤ {c['grade_max']}학년{g_note}")
        else:
            add("학년", "불충족", f"{g}학년 > {c['grade_max']}학년 이하 조건{g_note}")
    if c.get("grade_min") is not None and st != "고졸":
        if g is None:
            add("학년(하한)", "확인 필요", "프로필에 학년 없음")
        elif g >= c["grade_min"]:
            add("학년(하한)", "충족", f"{g}학년 ≥ {c['grade_min']}학년{g_note}")
        else:
            add("학년(하한)", "불충족", f"{g}학년 < {c['grade_min']}학년 이상 조건{g_note}")
    if c.get("degree_required"):
        if st == "졸업":
            add("학위", "충족", "학사 학위 취득")
        else:
            add("학위", "불충족", "학사 학위 취득자 한정 — " + ("고졸은 불가" if st == "고졸" else "졸업예정·재학은 불가"))
    if p.get("education") == "대학원":
        txt = " ".join([quote_, c.get("other") or "", o.get("title", "")])
        if GRAD_EXCLUDED.search(txt):
            add("과정(대학원)", "불충족", "대학원생은 지원 대상에서 제외")
        elif re.search(r"대학원|석사|박사|대학\s*\(원\)", txt):
            pass  # 대학원생도 대상임을 원문이 밝힘
        elif re.search(r"학부\s*(?:생|재학생|과정|[1-6]\s*(?:~|학년))", txt):
            add("과정(대학원)", "불충족", "학부생 한정 — 대학원생은 해당하지 않음")
        elif allowed and "무관" not in allowed:
            add("과정(대학원)", "확인 필요", "대학원생도 대상인지 원문에 명시 없음 — 확인 필요")
    a = p.get("age")
    if c.get("age_min") is not None or c.get("age_max") is not None:
        lo, hi = c.get("age_min"), c.get("age_max")
        rng = f"만 {lo if lo is not None else ''}~{hi if hi is not None else ''}세"
        if a is None:
            add("나이", "확인 필요", "프로필에 나이 없음")
        elif a in (lo, hi) and re.search(r"출생|년생|태어난|\d{4}[.년]\s*\d{1,2}[.월]\s*\d{1,2}", quote_):
            add("나이", "확인 필요", f"만 {a}세 → {rng} 경계. 출생일로 정하는 공고라 생일에 따라 달라짐")
        elif (lo is None or a >= lo) and (hi is None or a <= hi):
            add("나이", "충족", f"만 {a}세 → {rng}")
        elif (hi is not None and hi < a <= hi + 3 and "제대군인" in (c.get("other") or "") + quote_
              and p.get("military") not in ("미필", "면제", "해당없음")):
            add("나이", "확인 필요", f"만 {a}세 → {rng} 밖이지만 제대군인은 복무기간만큼 연령이 늘어날 수 있음"
                + ("(전역 — 복무기간 확인)" if p.get("military") == "전역" else ""))
        else:
            add("나이", "불충족", f"만 {a}세 → {rng} 밖")
    if c.get("schools"):
        sc = p.get("school")
        sm = school_match(o, p)
        if sm is None:
            add("소속 학교", "확인 필요", f"{'·'.join(c['schools'])} 재학생 한정 — 프로필에 학교 정보 없음")
        elif sm == "본교":
            add("소속 학교", "확인 필요", f"{'·'.join(c['schools'])} 한정 — {sc}(캠퍼스)도 대상인지 확인 필요")
        elif sm:
            add("소속 학교", "충족", f"{sc} → {'·'.join(c['schools'])} 한정")
        else:
            add("소속 학교", "불충족", f"{'·'.join(c['schools'])} 재학생 한정 — {sc}은(는) 해당하지 않음")
    for key, label, pkey in (("region_residence", "거주지", "residence"), ("region_school", "학교 소재지", "school_region")):
        lst = c.get(key)
        if lst:
            want = {_norm_region(x) for x in lst}
            have = _norm_region(p.get(pkey))
            if have is None:
                add(label, "확인 필요", f"프로필에 {label} 없음")
            elif have in want and key == "region_residence" and c.get("region_local"):
                stems = [s for s in re.findall(r"([가-힣]{2,4}?)(?:시|군|구)(?![가-힣])", c["region_local"]) if s not in REGION_NAMES]
                mine = p.get("residence_local")
                if mine and stems and mine not in stems:
                    add(label, "불충족", f"{c['region_local']} 한정 — 거주지 {have} {mine}은(는) 해당하지 않음")
                elif mine and stems:
                    add(label, "확인 필요" if "(" in c["region_local"] else "충족", f"{have} {mine} → {c['region_local']}")
                else:
                    add(label, "확인 필요", f"{c['region_local']} 한정 — 프로필은 시·도({have})까지만 있어 {c['region_local']} 주민인지 확인 필요")
            elif have in want:
                add(label, "충족", f"{have} → {'·'.join(lst)}")
            else:
                add(label, "불충족", f"{have} → {'·'.join(lst)} 한정")
    if c.get("majors"):
        m = p.get("major") or ""
        cat = [k for k in c["majors"] if k in MAJOR_GROUPS]
        if not m:
            add("전공", "확인 필요", "프로필에 전공 없음")
        elif cat and any(w in m for k in cat for w in MAJOR_GROUPS[k][0]):
            add("전공", "충족", f"{m} → {'·'.join(c['majors'])}")
        elif cat and not any(w in m for k in cat for w in MAJOR_GROUPS[k][1]):
            add("전공", "확인 필요", f"{m}이(가) {'·'.join(cat)}에 드는지는 학교 학과 분류로 확인 필요")
        elif any(k in m for k in c["majors"]):
            add("전공", "충족", f"{m} → {'·'.join(c['majors'])}")
        else:
            add("전공", "불충족", f"{m}은(는) {'·'.join(c['majors'])} 계열 한정 조건에 해당하지 않음")
    if c.get("gpa_min") is not None:
        gpa = p.get("gpa")
        if gpa is None:
            add("성적", "확인 필요", f"평점 {c['gpa_min']}/4.5 이상 조건 — 프로필에 성적 없음")
        elif gpa >= c["gpa_min"]:
            add("성적", "충족", f"{gpa} ≥ {c['gpa_min']}")
        elif c.get("gpa_warning_min") is not None and gpa >= c["gpa_warning_min"]:
            add("성적", "확인 필요", f"{gpa} < {c['gpa_min']}이지만 {c.get('gpa_warning_note') or '예외 기준'} — 해당 여부 확인 필요")
        else:
            add("성적", "불충족", f"{gpa} < {c['gpa_min']}")
    if c.get("unemployed_required"):
        u = p.get("unemployed")
        if u is None:
            add("취업 여부", "확인 필요", "미취업자 한정 — 프로필에 정보 없음")
        else:
            add("취업 여부", "충족" if u else "불충족", "미취업" if u else "취업자는 불가")
    if c.get("full_time_required") and st == "재학":
        add("근무 가능 시간", "확인 필요", "평일 전일근무가 필요한 공고 — 재학 중이면 수업과 겹치는지 확인 필요")
    elif p.get("military") == "복무중" and (c.get("full_time_required") or o.get("category") == "인턴"):
        add("근무 가능 시간", "확인 필요", "군 복무 중 — 근무 기간에 참여할 수 있는지 확인 필요")
    if c.get("disability_required"):
        d = p.get("disabled")
        if d is None:
            add("장애인 전형", "확인 필요", "장애인 전형 전용 — 장애인복지법상 장애인(등록) 해당 여부 확인 필요")
        elif d:
            add("장애인 전형", "충족", "장애 있음 → 장애인 전형 대상(등록 장애인 증빙 필요)")
        else:
            add("장애인 전형", "불충족", "장애인 전형 전용 — 해당하지 않음")
    if p.get("foreigner") is True:
        txt = quote_ + " " + (c.get("other") or "")
        if re.search(r"외국인\s*(?:포함|유학생|도|등록)|국내\s*거주\s*외국인", txt):
            pass  # 외국인도 대상임을 원문이 밝힘
        elif NAT_STRICT.search(txt):
            add("국적", "불충족", "대한민국 국적 한정 — 외국인은 지원 불가")
        elif NAT_SOFT.search(txt):
            add("국적", "확인 필요", "'대한민국 국민' 대상으로 적힌 공고 — 외국인도 참여할 수 있는지 확인 필요")
    if c.get("needs_check"):
        add("응시자격 세부", "확인 필요", str(c["needs_check"])[:120])
    if c.get("income_required"):
        add("소득", "확인 필요", "소득 기준은 공식 모의계산·서류로만 확정 가능")

    other = c.get("other") or ""
    if any(k in other for k in ("의무종사", "의무 종사", "환수")):
        seg = next((x.strip() for x in re.split(r"[.·]\s", other) if any(k in x for k in ("의무", "환수"))), other)
        add("수혜 후 의무", "확인 필요", "받은 뒤 지켜야 할 의무가 있음 — " + seg[:100])
    elif any(k in other for k in ("보유자만", "소지자", "면허", "이수자", "추천 필요", "한정", "공인영어")
             + (() if p.get("foreigner") is not None else ("국적",))):  # 국적을 밝힌 프로필은 위 '국적' 판정으로 끝냄
        add("기타 조건", "확인 필요", other[:120])

    results = [i["판정"] for i in items]
    if "불충족" in results:
        verdict = "불충족"
    elif "확인 필요" in results:
        verdict = "확인 필요"
    else:
        verdict = "충족"
    return {"판정": verdict, "근거_원문": quote_, "조건별": items, "참고": c.get("other")}


# ---------------------------------------------------------------- 점수
BROAD_TAGS = {"공공기관"}  # 공고 상당수에 붙는 넓은 태그 — 이것만 맞으면 '관심 일치'로 보지 않는다

# 특정 전형·자격 전용(장애인 제한경쟁, 보훈, 면허·자격증 소지, 공인영어, 지망생, 추천, 특정 학년 등)으로 걸린 '확인 필요'
SPECIAL_RE = re.compile(r"장애인|보훈|국가유공자|면허|자격증|소지자|보유자|공인\s*영어|공인\s*외국어|이수자|지망생|추천\s*필요|추천서|추천을\s*받"
                        r"|[1-6]\s*(?:~\s*[1-6]\s*)?학년|\d차\s*(?:이상\s*)?합격|예술활동증명")


def special_track(items: list[dict]) -> bool:
    """판정 '확인 필요'가 특정 전형·자격 전용 조건(기타 조건·응시자격 세부·장애인 전형)에서 나왔는가. 우선선발·우대 문구는 빼고 본다."""
    for i in items:
        if i["판정"] != "확인 필요":
            continue
        if i["조건"] == "장애인 전형":
            return True
        if i["조건"] in ("기타 조건", "응시자격 세부"):
            for seg in re.split(r"[.,;]\s*|\s/\s", i["이유"]):
                if SPECIAL_RE.search(seg) and not re.search(r"우선|우대|가점|특별선발", seg):
                    return True
    return False


def score(o: dict, p: dict, verdict: str) -> dict:
    amt = o.get("benefit_max_krw")
    if amt is None:
        b = 10
    elif amt >= 3_000_000:
        b = 30
    elif amt >= 1_000_000:
        b = 24
    elif amt >= 500_000:
        b = 18
    elif amt >= 100_000:
        b = 12
    else:
        b = 8
    w = o.get("winners")
    if w is None:
        s = 12
    elif w >= 100:
        s = 25
    elif w >= 30:
        s = 20
    elif w >= 10:
        s = 15
    elif w >= 3:
        s = 10
    else:
        s = 5
    if o.get("lottery"):
        s = min(25, s + 3)
    e = {"form": 25, "short": 20, "document": 12, "interview": 8}.get(o.get("effort"), 12)
    tags = set(o.get("tags") or [])
    interests = set(p.get("interests") or []) | major_tags(p.get("major"))
    if (tags & interests) - BROAD_TAGS:
        i = 20
    elif tags & interests:
        i = 12  # '공공기관'처럼 넓은 태그 하나만 맞으면 관심 가중을 줄인다
    elif "전공무관" in tags:
        i = 10
    else:
        i = 5
    pen = 10 if verdict == "확인 필요" else 0
    total = b + s + e + i - pen
    return {"점수": total, "식": f"혜택 {b} + 선발 {s} + 준비 {e} + 관심 {i} − 확인필요 {pen} = {total}",
            "혜택": b, "선발": s, "준비": e, "관심": i, "감점": pen}


# ---------------------------------------------------------------- 추천 적합도(정렬·노출 규칙 — 판정에는 쓰지 않음)
# 찾는 종류(wants). '취업'은 넓은 목표라 약하게(관심과 겹칠 때만 앞쪽) 본다.
WANTS = ["장학금", "인턴", "공모전", "교육", "대외활동", "지원사업", "생활비", "자격증", "취업지원", "취업"]
WANT_SYN = {"채용": "인턴", "체험형 인턴": "인턴", "일자리": "인턴", "공모": "공모전", "대회": "공모전", "훈련": "교육",
            "부트캠프": "교육", "서포터즈": "대외활동", "청년정책": "지원사업", "청년 정책": "지원사업", "주거": "생활비",
            "교통비": "생활비", "월세": "생활비", "응시료": "자격증", "어학": "자격증", "취업 준비": "취업", "구직": "취업"}
SOFT_WANTS = {"취업"}
CATEGORY_WANT = {"장학금": "장학금", "인턴": "인턴", "공모전": "공모전", "지원사업": "지원사업"}
_EDU_RE = re.compile(r"과정|교육|훈련|부트캠프|캠프|아카데미|학업반|수강|프로그램|스터디|준비반")
_ACT_RE = re.compile(r"서포터즈|기자단|홍보단|홍보대사|프렌즈|멘토|봉사|체험단|크루|대사|버디|메이트|아미")
_LIVING_RE = re.compile(r"생활|월세|주거|교통|의료|병원|심리상담|문화패스|생계|식비")
_CERT_RE = re.compile(r"자격증|응시료|토익|어학\s*시험|시험\s*비")
_JOBAID_RE = re.compile(r"면접|정장|증명사진|취업\s*지원|취업지원|구직")
# 전일제·구직자 대상(체험형 인턴, 평일 종일 국비 과정, 일경험 등). 방학 단기 행정체험·현장실습은 학생용이라 뺀다.
_JOB_RE = re.compile(r"내일배움카드\s*(?:발급|소지)|양성\s*과정|KDT|부트캠프|직업\s*훈련|일경험|주\s*5일|전일\s*(?:제|근무)")
_JOB_TITLE_RE = re.compile(r"국민취업지원|내일배움카드")
_SHORT_STUDENT_RE = re.compile(r"방학|동계|하계|행정체험|아르바이트|현장실습")
_LOCAL_RE = re.compile(r"구민|군민|시민|도민|생활권|주민등록|거주\s*여부|주소")
CORE_KEYS = ("status", "grade", "age", "residence", "school", "major")
LOOSE = 10  # 관심·전공·찾는 종류 어느 것과도 맞지 않는 묶음


def want_match(o: dict, w: str) -> bool:
    """공고가 찾는 종류(w)에 드는가. 분야(category)와 태그·제목 단어로만 본다(판정과 무관)."""
    cat, tags, title = o.get("category"), set(o.get("tags") or []), o.get("title", "")
    other = (o.get("conditions") or {}).get("other") or ""
    if w in ("장학금", "인턴", "공모전"):
        return cat == w or (w == "인턴" and re.search(r"인턴|일경험", title) is not None)
    if w == "지원사업":  # 청년 지원사업·정책: 교내 프로그램과 서포터즈·멘토 같은 대외활동은 뺀다
        return cat == "지원사업" and not (o.get("conditions") or {}).get("schools") and _ACT_RE.search(title) is None
    if w == "교육":
        return cat == "지원사업" and _EDU_RE.search(title) is not None
    if w == "대외활동":
        return cat != "공모전" and ("봉사" in tags or _ACT_RE.search(title) is not None)
    if w == "생활비":
        return "생활비" in tags or (cat != "공모전" and _LIVING_RE.search(title) is not None)
    if w == "자격증":
        return cat != "공모전" and _CERT_RE.search(title) is not None
    if w == "취업지원":
        return cat == "지원사업" and ("취업" in tags or _JOBAID_RE.search(title) is not None)
    if w == "취업":
        return cat == "인턴" or job_track(o) or ("취업" in tags and cat != "공모전")
    return False


def job_track(o: dict) -> bool:
    """체험형 인턴·전일제 근무·구직자 대상 국비 과정인가(학기 중 학생에게는 맞지 않는 공고)."""
    c = o.get("conditions") or {}
    title = o.get("title", "")
    if c.get("schools") or (_SHORT_STUDENT_RE.search(title) and not c.get("full_time_required")):
        return False  # 교내 프로그램(그 학교 학생용)·방학 단기 행정체험·현장실습은 학생 대상
    return (o.get("category") == "인턴" or bool(c.get("full_time_required")) or _JOB_TITLE_RE.search(title) is not None
            or _JOB_RE.search(title + " " + (c.get("other") or "")) is not None)


def job_ok(p: dict, wants: list) -> bool:
    """전일제 인턴·구직자 과정을 상위에 보여 줄 프로필인가."""
    if p.get("military") == "복무중":
        return False
    if "인턴" in wants:
        return True
    st = p.get("status")
    if st in ("졸업", "졸업예정", "휴학", "고졸", "수료"):
        return True
    if p.get("unemployed") is False:
        return False
    if st == "재학":
        g = p.get("grade")
        return bool(p.get("unemployed")) and g is not None and g >= 4
    return bool(p.get("unemployed"))


_EXCL_LICENSE = re.compile(r"면허(?:증)?\s*(?:소지|보유)|면허\s*(?:필수|필요|소지자)")
_EXCL_VETERAN = re.compile(r"보훈\s*(?:대상자?|전형)|국가유공자\s*(?:본인|자녀|유족)?\s*(?:한정|전형|전용|만)")


def exclusive_kind(o: dict) -> str | None:
    """장애인 전형·면허 소지·보훈 대상 전용 공고인가(우선선발·우대·가점 문구는 빼고 본다)."""
    c = o.get("conditions") or {}
    if c.get("disability_required"):
        return "장애인 전형"
    for seg in re.split(r"[.;]\s*|\s/\s", (c.get("other") or "") + ". " + (c.get("needs_check") or "")):
        if re.search(r"우선|우대|가점|특별선발", seg):
            continue
        if _EXCL_LICENSE.search(seg):
            return "면허"
        if _EXCL_VETERAN.search(seg):
            return "보훈"
    return None


def exclusive_evidence(o: dict, p: dict, kind: str) -> bool:
    """프로필에 전용 전형 근거가 있는가(장애 여부·보유 면허 이름·보훈 대상)."""
    if kind == "장애인 전형":
        return p.get("disabled") is True
    if kind == "보훈":
        return p.get("veteran") is True
    if kind == "면허":
        txt = ((o.get("conditions") or {}).get("other") or "") + " " + o.get("eligibility_text", "")
        have = [str(x) for x in (p.get("licenses") or []) + (p.get("certs") or []) if x]
        return any(len(h) >= 2 and h.replace(" 면허", "") in txt for h in have)
    return False


# 특정 시험 합격·자격 소지·과정 이수·추천이 있어야 지원할 수 있는 공고(우대·가점 문구는 뺌)
_PREREQ_RE = re.compile(r"\d차\s*(?:이상\s*)?합격|합격자|(?:자격|면허|자격증|면허증)\s*(?:소지|보유)자?|(?<!학기\s)(?<!학점\s)(?<!학기)(?<!학점)(?:과정\s*)?(?:이수자|수료자)|예술활동증명|지망생")


def prereq(o: dict) -> str | None:
    """선행 자격(시험 합격·자격 소지·이수·추천)이 있어야 하는 공고면 그 문구 조각, 아니면 None. 면허·보훈·장애인 전형은 exclusive_kind가 따로 본다."""
    c = o.get("conditions") or {}
    for seg in re.split(r"[.;,]\s*|\s/\s", (c.get("needs_check") or "") + ". " + o.get("eligibility_text", "")):
        if re.search(r"우선|우대|가점|특별선발|가능|포함|불가|제외|않", seg):
            continue
        m = _PREREQ_RE.search(seg)
        if m and re.search(r"이수자|수료자", m.group(0)) and re.search(r"학기|학점", seg):
            continue  # '2개 학기 이상 이수자'·'6학점 이상 이수자'는 일반 재학생 조건
        if m:
            s = seg.strip()
            k = s.find(m.group(0))
            return "선행 자격(" + _cut(s[max(0, k - 18):k + len(m.group(0))].strip(), 30) + ")"
    return None


def prereq_evidence(o: dict, p: dict) -> bool:
    if (prereq(o) or "").find("지망생") >= 0:  # 분야 지망생 전용: 관심·전공이 그 분야와 맞으면 근거로 봄
        return bool((set(o.get("tags") or []) & (set(p.get("interests") or []) | major_tags(p.get("major")))) - BROAD_TAGS)
    have = [str(x) for x in (p.get("licenses") or []) + (p.get("certs") or []) if x]
    txt = ((o.get("conditions") or {}).get("needs_check") or "") + " " + o.get("eligibility_text", "")
    return any(len(h) >= 2 and h in txt for h in have)


def local_regions(o: dict) -> set:
    """특정 시·도에서만 할 수 있는 대면 활동·지역 한정 공고의 시·도 집합(없으면 빈 집합).
    데이터 in_person_region이 있으면 그것, 없으면 거주 조건 없이 '확인할 점'에 구민·생활권 같은 지역 한정이 적힌 공고의 지역 표기."""
    v = o.get("in_person_region")
    if v:
        return {_norm_region(x) for x in v}
    c = o.get("conditions") or {}
    reg = (o.get("region") or "").strip()
    if c.get("region_residence") or not reg or reg.startswith("전국"):
        return set()
    if "출신" in reg:  # '부산·울산·경남(출신 고교)'처럼 출신 지역 한정
        return {_norm_region(x) for x in re.split(r"[·,\s]", reg.split("(")[0]) if x}
    if _LOCAL_RE.search(c.get("needs_check") or "") or re.search(r"도내|관내|구내|군내", o.get("title", "")):
        return {_norm_region(re.split(r"[\s(·]", reg)[0])}
    return set()


def _nationwide(o: dict) -> bool:
    c = o.get("conditions") or {}
    return not (c.get("region_residence") or c.get("region_school") or c.get("schools") or c.get("region_local")
                or local_regions(o)) and (o.get("region") or "전국").startswith("전국")


def _fit(o: dict, p: dict, wants: list, empty: bool) -> dict:
    """정렬 묶음(rank)과 뒤로 보내는 이유(back). rank가 작을수록 앞: 0 전용 전형 근거 있음 · 1~3 찾는 종류 일치(관심 직접·전공 계열·그 밖)
    · 4~5 넓은 목표 '취업' 일치+관심 · 6 관심(직접 말한 것) · 7 '취업'만 · 8 전공 계열 · 9 '공공기관' 같은 넓은 관심 · 10 무관."""
    tags = set(o.get("tags") or [])
    explicit = set(p.get("interests") or [])
    major = major_tags(p.get("major"))
    int_exp = bool((tags & explicit) - BROAD_TAGS)
    int_maj = bool((tags & major) - BROAD_TAGS)
    strong = [w for w in wants if w not in SOFT_WANTS and want_match(o, w)]
    soft = any(w in SOFT_WANTS and want_match(o, w) for w in wants)
    kind = exclusive_kind(o)
    evid = bool(kind) and exclusive_evidence(o, p, kind)
    if evid:
        rank = 0
    elif strong and int_exp:
        rank = 1
    elif strong and int_maj:
        rank = 2
    elif strong:
        rank = 3
    elif soft and int_exp:
        rank = 4
    elif soft and int_maj:
        rank = 5
    elif int_exp:
        rank = 6
    elif soft:
        rank = 7
    elif int_maj:
        rank = 8
    elif tags & explicit & BROAD_TAGS:
        rank = 9
    else:
        rank = LOOSE
    if any(w not in SOFT_WANTS for w in wants) and not strong and rank > 0:
        rank = max(rank, 4)  # 찾는 종류가 있으면 다른 분야는 뒤 묶음(관심 일치여도)
    back = None
    c = o.get("conditions") or {}
    allowed = c.get("status_allowed") or []
    sw = [w for w in wants if w not in SOFT_WANTS]
    pre = prereq(o)
    loc = local_regions(o)
    res = _norm_region(p.get("residence"))
    if kind and not evid:
        back = f"{kind} 전용 — 프로필에 해당 근거가 없어 기본 목록에서 뺌"
    elif job_track(o) and not job_ok(p, wants) and not evid:
        why = ("군 복무 중" if p.get("military") == "복무중" else "재직 중" if p.get("unemployed") is False
               else f"재학 {p.get('grade')}학년" if p.get("status") == "재학" and p.get("grade") else "학적·취업 여부 정보 없음"
               if p.get("status") is None else "재학 중")
        back = f"전일제 인턴·구직자 과정 — {why}이라 기본 목록에서 뺌(인턴·채용을 찾는다고 하면 보여 줌)"
    elif loc and (p.get("military") == "복무중" or not ({res, _norm_region(p.get("school_region"))} & loc)):
        back = (f"{'·'.join(sorted(x for x in loc if x))}에서 하는 대면·지역 활동 — "
                + ("군 복무 중" if p.get("military") == "복무중" else f"거주지({res or '모름'})와 달라") + " 기본 목록에서 뺌")
    elif pre and not prereq_evidence(o, p):
        back = f"{pre} 전용 — 프로필에 해당 근거가 없어 기본 목록에서 뺌"
    elif (p.get("status") is None and p.get("unemployed") is False and allowed and "무관" not in allowed
          and set(allowed) <= {"재학", "휴학", "졸업예정", "수료"}):
        back = "대학 재학·휴학생 대상 — 재직 중이라고 해서 기본 목록에서 뺌(학생이면 학적을 알려 주기)"
    elif sw and "공모전" not in sw and o.get("category") == "공모전" and not strong and not int_exp:
        back = f"찾는 종류({'·'.join(sw)})가 아닌 공모전 — 기본 목록에서 뺌"
    elif empty and not _nationwide(o):
        back = "프로필이 비어 있어 전국 대상 공고만 먼저 보여 줌"
    elif empty and wants and not (strong or soft):
        back = "프로필이 비어 있어 찾는 종류와 맞는 공고만 먼저 보여 줌"
    return {"rank": rank, "wm": len(strong), "want": bool(strong) or soft, "strong": strong, "back": back}


def _brief(o: dict, today: datetime) -> dict:
    dl = _deadline(o)
    dday = None if dl is None else (dl.date() - today.date()).days
    return {"id": o["id"], "분야": o["category"], "공고명": o["title"], "주최": o["organizer"],
            "혜택": o["benefit_text"], "마감": o.get("deadline") or "상시", "D-day": ("상시" if dday is None else f"D-{dday}" if dday > 0 else "D-day" if dday == 0 else "마감"),
            "지역": o.get("region"), "링크": o["url"], "출처": o.get("source") or "기관 원문",
            "원문확인일": o.get("source_checked"), "교내_한정": (o.get("conditions") or {}).get("schools") or []}


def _cut(x: str, n: int) -> str:
    x = x or ""
    return x if len(x) <= n else x[: n - 1] + "…"


def recommend(profile=None, category: str = "", today: str = "", top_n: int = 10, exclude_ids=None, keyword: str = "",
              detail: bool = False, show_all: bool = False) -> dict:
    p = resolve_profile(profile)
    t = _today(today)
    cut = deadline_cutoff(today)
    category = category if isinstance(category, str) else ""
    keyword = keyword if isinstance(keyword, str) else ""
    wants = list(p.get("wants") or [])
    if CATEGORY_WANT.get(category) and CATEGORY_WANT[category] not in wants:
        wants.append(CATEGORY_WANT[category])  # 분야를 직접 고르면 그 분야를 찾는 것으로 본다(인턴이면 전일제 제한도 풂)
    empty = not any(p.get(k) is not None for k in CORE_KEYS)
    ex = {norm_id(x) for x in (exclude_ids or []) if not isinstance(x, (dict, list))} if isinstance(exclude_ids, (list, tuple, set)) else set()
    ok, need, no = [], [], []
    hidden_school = 0
    for o in OPPS:
        if o["id"] in ex:
            continue
        if (o.get("conditions") or {}).get("schools") and school_match(o, p) in (None, False):
            hidden_school += 1  # 다른 학교·학교 모름 → 교내 공고는 목록에서 뺀다(잡음 방지)
            continue
        if category and category not in o["category"]:
            continue
        if keyword and keyword not in (o["title"] + o["organizer"] + " ".join(o.get("tags") or [])):
            continue
        dl = _deadline(o)
        if dl and (dl.date() < t.date() or (cut is not None and dl < cut)):
            continue  # 마감일이 지났거나, 마감 당일 마감 시각(KST)이 지난 공고
        ch = check(o, p)
        sc = score(o, p, ch["판정"])
        fit = _fit(o, p, wants, empty)
        if (fit["back"] is None and _next_basis(o) and (p.get("status") == "졸업예정" or (p.get("status") == "재학" and p.get("grade") == 4))
                and set((o.get("conditions") or {}).get("status_allowed") or []) & {"재학", "휴학"}
                and not set((o.get("conditions") or {}).get("status_allowed") or []) & {"졸업", "졸업예정"}):
            fit["back"] = "다음 학기(2027-1) 재학생 대상 — 4학년·졸업예정이라 2월에 졸업하면 해당하지 않아 기본 목록에서 뺌"
        if fit["back"] is None and any(i["조건"] == "과정(대학원)" and i["판정"] == "확인 필요" for i in ch["조건별"]):
            fit["back"] = "대학원생도 대상인지 원문에 없음 — 대학원생이라 기본 목록에서 뺌(학부생 대상일 수 있음)"
        row = {**_brief(o, t), "판정": ch["판정"], "점수": sc["점수"], "점수식": sc["식"], "관심일치": sc["관심"] == 20,
               "요청일치": fit["want"], "정렬_묶음": fit["rank"],
               "특정자격_한정": ch["판정"] == "확인 필요" and special_track(ch["조건별"]),
               "_rank": fit["rank"], "_wm": fit["wm"], "_strong": fit["strong"], "_back": fit["back"],
               "근거_원문": ch["근거_원문"] if detail else _cut(ch["근거_원문"], 140),
               "조건별": ch["조건별"] if detail else [i for i in ch["조건별"] if i["판정"] != "충족"]}
        (ok if ch["판정"] == "충족" else need if ch["판정"] == "확인 필요" else no).append(row)

    def key(r):
        d = r["마감"] if r["마감"] != "상시" else "9999"
        return (r["_rank"], -r["_wm"], 1 if r["특정자격_한정"] else 0, -r["점수"], d, r["공고명"])

    n = None if top_n is None else min(max(1, _num(top_n, int) or 6), 50)
    front, back = [], []
    loose = 0  # 관심·전공·요청 어느 것과도 맞지 않는 공고 수(상위 노출 제한)
    cap = 2 if n is None or n <= 6 else max(2, n // 3)
    sw0 = [w for w in wants if w not in SOFT_WANTS]
    want_hits = sum(1 for r in ok + need if r["_back"] is None and r["_strong"]) if sw0 else 0
    if want_hits >= 3:  # 찾는 종류와 맞는 공고가 3건 이상이면 무관한 공고로 빈칸을 채우지 않는다
        cap = 0
    for r in sorted(ok + need, key=key):
        if r["_back"] is None and r["_rank"] >= 9:  # 무관 + '공공기관' 같은 넓은 태그만 맞은 공고
            loose += 1
            if loose > cap:
                r["_back"] = (f"관심·전공·찾는 종류와 맞지 않는 공고 — 상위 노출은 {cap}건까지" if cap else "찾는 종류와 맞는 공고가 충분해 관심·전공과 무관한 공고는 기본 목록에서 뺌")
        if r["_back"] is None and empty and len(front) >= 3:
            r["_back"] = "프로필이 비어 있어 최대 3건만 먼저 보여 줌"
        (back if r["_back"] else front).append(r)
    for r in front + back:
        r["기본목록"] = r["_back"] is None
        if r["_back"]:
            r["뒤로_간_이유"] = r["_back"]
    if top_n is None or show_all or keyword:  # 내부 호출(캘린더·상담·임박 알림)·show_all·검색어는 뒤로 보낸 공고까지 전부(기본 목록 먼저)
        allrows = front + back
        cand = allrows if top_n is None else allrows[:n]
    else:
        cand = front[:n]
        sw = [w for w in wants if w not in SOFT_WANTS]
        if len(sw) >= 2:  # 찾는 종류가 여럿이면 종류마다 최소 자리(최대 2건)를 먼저 잡는다(예: 공모전이랑 장학금)
            per = max(1, min(2, n // len(sw)))
            keep = []
            for w in sw:
                keep += [r["id"] for r in front if w in r["_strong"] and r["id"] not in keep][:per]
            keep = keep[:n]
            keep += [r["id"] for r in front if r["id"] not in keep][: n - len(keep)]
            cand = [r for r in front if r["id"] in set(keep)]
    shown = {r["id"] for r in cand}
    more = [{"id": r["id"], "분야": r["분야"], "공고명": r["공고명"], "판정": r["판정"], "마감": r["마감"], "뒤로_간_이유": r["_back"]}
            for r in back if r["id"] not in shown]
    sw = [w for w in wants if w not in SOFT_WANTS]
    fit_n = sum(1 for r in front if (r["_strong"] if sw else r["_rank"] < LOOSE))
    label = "·".join(w for w in wants if w not in SOFT_WANTS) or "·".join(p.get("interests") or []) or ""
    guide = ""
    if not cand:
        guide = (f"'{category if category in ('공모전', '장학금', '인턴', '지원사업') else '선택한'}' 분야는 지금 조건에 맞는 열린 공고가 없어요. 다른 분야나 전체로 다시 찾아볼 수 있어요." if category
                 else "지금 조건에 맞는 열린 공고가 없어요. 제외 사유를 보면 어떤 조건이 걸렸는지 알 수 있어요.")
    elif n is not None and not empty and fit_n < n:
        guide = ((f"조건에 맞는 {label + ' ' if label else ''}공고가 지금은 {fit_n}건뿐이에요." if fit_n
                  else f"조건에 맞는 {label + ' ' if label else ''}공고가 지금은 없어요.")
                 + ("" if label else " 관심 분야나 찾는 종류(장학금·공모전·인턴·교육 등)를 알려 주면 더 맞게 골라요.")
                 + (f" 관심과 거리가 있거나 조건이 맞지 않을 수 있는 공고 {len(more)}건은 '더 보기'라고 하면 이유와 함께 보여 드려요." if more else ""))
    if "지원사업" in wants and not empty:
        guide = (guide + " " if guide else "") + "지역 청년정책은 온통청년(youthcenter.go.kr)에서도 더 찾아볼 수 있어요."
    excl = [{"id": r["id"], "공고명": r["공고명"],
             "사유": next((i for i in r["조건별"] if i["판정"] == "불충족"), None)} for r in sorted(no, key=key)][: (999 if detail else 5)]
    for r in ok + need + no:
        for k in ("_rank", "_wm", "_strong", "_back"):
            r.pop(k, None)
    profile_guide = ("" if not empty else
                     "프로필 정보가 없어 자격 조건을 판정하지 못했어요. 학적(재학·휴학·졸업예정 등)·학년·나이·사는 곳·학교·전공을 알려 주면 "
                     "바로 판정해서 맞는 공고를 골라 드려요. 그전까지는 " + (f"{label} 중 " if label else "")
                     + "전국 누구나 볼 수 있는 공고만 최대 3건 보여 드려요.")
    return {
        **({"프로필_안내": profile_guide} if empty else {}),
        "기준일": t.date().isoformat(), "모드": today_mode(today),
        **({"기준시각": cut.strftime("%Y-%m-%d %H:%M") + " KST(마감 당일 이 시각 이후 마감 공고 제외)"} if cut is not None else {}),
        "안내": guide,
        "데이터": DATA_NOTE,
        "학교_안내": school_note(p, hidden_school),
        **({} if empty else {"프로필_안내": ""}),
        "프로필": p, "지원가능": cand,
        "제외": excl,
        "집계": {"충족": len(ok), "확인필요": len(need), "불충족": len(no), "지원가능_전체": len(ok) + len(need),
                "이번_결과": len(cand), "이번_결과_충족": sum(r["판정"] == "충족" for r in cand),
                "이번_결과_확인필요": sum(r["판정"] == "확인 필요" for r in cand),
                "남은_지원가능": max(0, len(ok) + len(need) - len(cand)), "뒤로_보낸": len(back)},
        "더_보기": ({"남은_지원가능": max(0, len(ok) + len(need) - len(cand)), "뒤로_보낸": len(back)}
                  if len(ok) + len(need) > len(cand) else {}),
        "더_보기_목록": more if detail else more[:5],
        "정렬규칙": SORT_RULE,
    }


SORT_RULE = ("찾는 종류(장학금·인턴·공모전·교육·지원사업 등)와 맞는 공고 먼저, 그다음 직접 말한 관심 분야 → 전공 계열 → 그 밖 순서예요. "
             "장애인 전형·면허·보훈 대상 전용 공고는 해당한다고 말했을 때만 보여 드리고, 전일제 인턴·구직자 과정은 인턴을 찾거나 "
             "졸업(예정)·휴학·미취업일 때 보여 드려요. 다른 시·도에서 직접 가야 하는 활동은 빼고, 관심과 맞지 않는 공고는 6건 중 2건까지만 넣어요. "
             "같은 묶음 안에서는 점수 높은 순 → 마감 빠른 순이에요. 뺀 공고는 '더 보기'라고 하면 이유와 함께 보여 드려요.")


def deadline_cutoff(today) -> datetime | None:
    """마감 시각 비교에 쓸 실제 시각(KST). today에 시각이 있으면('2026-12-11T19:00') 그 시각,
    today를 비웠고 기준일이 실제 오늘(KST)이면 지금 시각. 날짜만 있으면 None(날짜 단위 비교만)."""
    s = today.strip() if isinstance(today, str) else ""
    if len(s) > 10:
        try:
            dt = datetime.fromisoformat(s.replace(" ", "T")[:16])
        except ValueError:
            return None
        return dt if _today(s[:10]).date() == dt.date() else None
    if not s and not os.environ.get("KOKKOK_BASE_DATE", "").strip():
        now = _kst_now()
        if base_date().date() == now.date():
            return now
    return None


SCHOOL_PACKS = sorted({schools.canon(x) for o in OPPS for x in ((o.get("conditions") or {}).get("schools") or [])})
DATA_NOTE = (f"실제 공고 {len(OPPS)}건 · 원문 확인 "
             f"{max((o.get('source_checked') or '') for o in OPPS) or '-'} 기준")


# 교내 공지를 직접 조사한 학교(지역 거점국립대 10곳 + 조선대 파일럿). 조사일은 SURVEY_DATE.
SURVEYED = ["서울대학교", "부산대학교", "경북대학교", "경상국립대학교", "충남대학교", "충북대학교", "강원대학교",
            "전북대학교", "전남대학교", "제주대학교", "조선대학교"]
SURVEY_DATE = "2026-12-07"


def school_note(p: dict, hidden: int = 0) -> str:
    """교내 공고 지원 범위를 정직하게 알려 준다."""
    sc = p.get("school")
    packs = "·".join(x.replace("대학교", "대") for x in SCHOOL_PACKS)
    if sc and (sc in SCHOOL_PACKS or (p.get("school_main") or schools.main_of(sc)) in SCHOOL_PACKS):
        return f"{sc} 교내 공고도 함께 판정했어요."
    main = p.get("school_main") or schools.main_of(sc) if sc else None
    if sc and (sc in SURVEYED or main in SURVEYED):
        return (f"{sc} 교내 공지는 {SURVEY_DATE}에 확인했지만 지금 신청할 수 있는 교내 공고가 없었어요. "
                f"새 공지는 학교 장학팀·학생처에서 확인해 주세요. 전국·지역 공고는 모두 판정했어요.")
    if sc:
        return (f"{sc} 교내 장학·프로그램은 콕콕에 아직 없어요(교내 공고는 {packs}만 수록). "
                f"교내 혜택은 학교 장학팀·학생처 공지를 확인해 주세요. 전국·지역 공고는 모두 판정했어요.")
    if hidden:
        return f"학교를 알려 주면 교내 공고({packs})도 판정해요."
    return ""


def checklist(opp_id: str) -> dict:
    o = BY_ID[opp_id]
    return {"공고명": o["title"], "제출방법": o.get("how_to_apply"), "서류": o.get("documents") or [],
            "링크": o["url"], "마감": o.get("deadline")}


def calendar(opp_id: str, reminders: list[int] | None = None, today: str = "") -> dict:
    o = BY_ID[opp_id]
    dl = _deadline(o)
    if not dl:
        return {"공고명": o["title"], "안내": "상시 접수라 마감 일정이 없습니다."}
    t = _today(today)
    rem = sorted({r for r in (reminders or [7, 3, 1]) if isinstance(r, int) and 0 <= r <= 60} or {7, 3, 1}, reverse=True)
    rem = [r for r in rem if (dl - timedelta(days=r)).date() >= t.date()]
    start = dl.strftime("%Y%m%dT%H%M00")
    end = (dl + timedelta(minutes=30)).strftime("%Y%m%dT%H%M00")
    title = f"[콕콕] {o['title']} 마감"
    details = f"{o['benefit_text']}\n신청: {o.get('how_to_apply') or ''}\n원문: {o['url']}"
    gcal = ("https://calendar.google.com/calendar/render?action=TEMPLATE"
            f"&text={quote(title)}&dates={start}/{end}&ctz=Asia/Seoul&details={quote(details)}")
    alarms = "".join(
        f"BEGIN:VALARM\nTRIGGER:-P{r}D\nACTION:DISPLAY\nDESCRIPTION:{title} D-{r}\nEND:VALARM\n" for r in rem)
    ics = ("BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//kokkok//KR\nBEGIN:VEVENT\n"
           f"UID:{o['id']}@kokkok\nDTSTART;TZID=Asia/Seoul:{start}\nDTEND;TZID=Asia/Seoul:{end}\n"
           f"SUMMARY:{title}\nURL:{o['url']}\n{alarms}END:VEVENT\nEND:VCALENDAR")
    return {"제목": title, "일시": dl.strftime("%Y-%m-%d %H:%M"),
            "알림": [f"D-{r} ({(dl - timedelta(days=r)).strftime('%m/%d')})" for r in rem],
            "구글캘린더_추가_링크": gcal, "ics": ics}


def briefing(ids: list[str], profile=None, today: str = "") -> str:
    t = _today(today)
    p = resolve_profile(profile)
    lines = [f"📌 이번 주 콕 {len(ids)}건 · {t.date().isoformat()} 기준"]
    vs = []
    for n, i in enumerate(ids, 1):
        o = BY_ID[i]
        ch = check(o, p)
        sc = score(o, p, ch["판정"])
        b = _brief(o, t)
        vs.append(ch["판정"])
        mark = "" if ch["판정"] == "충족" else f" · {ch['판정']}"
        lines.append(f"{n}. {sc['점수']}점 {o['title']} · {b['D-day']}{mark} · {o['url']}")
    need = vs.count("확인 필요")
    if need:
        lines.append(f"— 콕콕이 저장된 자격 원문과 대조했어요. '확인 필요' {need}건은 원문에서 조건을 직접 확인해 주세요")
    else:
        lines.append("— 콕콕이 저장된 자격 원문과 대조했어요")
    return "\n".join(lines)

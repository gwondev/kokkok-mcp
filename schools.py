"""전국 대학 이름 인식 — 자기소개 문장에서 학교를 찾아 정식 명칭·소재 시도를 돌려준다(규칙 코드, LLM 없음).

- 데이터: universities.json (4년제 일반대·교대·과기원·주요 분교 캠퍼스 + 광주·전남 전문대)
- 목록에 있는 학교: 정식 명칭과 소재 시도를 함께 돌려준다.
- 목록에 없는 학교: 'OO대학교'라고 쓰면 이름만 인식하고 소재지는 추측하지 않는다(판정에서 '확인 필요').
"""
from __future__ import annotations

import json
import os
import re

_PATH = os.environ.get("KOKKOK_UNIV", os.path.join(os.path.dirname(os.path.abspath(__file__)), "universities.json"))
try:
    with open(_PATH, encoding="utf-8") as f:
        UNIVS: list[dict] = json.load(f)
except (OSError, ValueError):
    UNIVS = []

BY_NAME = {u["name"]: u for u in UNIVS}

# 이름 앞에 한글이 붙어 있어도 학교명으로 인정하는 글자(조사·어미). '동서울대'의 '동'처럼 다른 학교명의 일부는 제외.
_JOIN_OK = set("는은이가도에의를을서요고며면랑와과")
_STOP = ("지방", "전문", "명문", "사이버", "방송", "대학", "교육", "국립", "사립", "같은", "우리", "다른", "어느", "무슨")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


_ALIASES: list[tuple[re.Pattern, dict]] = []
for _u in UNIVS:
    for _a in {_u["name"], *(_u.get("aliases") or [])}:
        if _a and (len(_norm(_a)) >= 3 or (_a.isascii() and len(_a) >= 3)):
            # 별칭 안의 띄어쓰기 자리만 띄어쓰기를 허용('고려대 세종' = '고려대세종'), 별칭에 없는 띄어쓰기는 불허('광주 대학' ≠ '광주대')
            _pat = r"\s*".join(re.escape(x) for x in _a.split())
            _ALIASES.append((re.compile(_pat, re.I if _a.isascii() else 0), _u, len(_norm(_a))))
_ALIASES.sort(key=lambda x: -x[2])


def find(text: str) -> dict | None:
    """문장에서 학교를 찾는다. {'name', 'region', 'campus_of', 'matched', 'known'} 또는 None."""
    raw = str(text or "")
    for pat, u, _ in _ALIASES:
        for m in pat.finditer(raw):
            i, j = m.span()
            prev = raw[i - 1] if i > 0 else ""
            if prev and re.match(r"[가-힣A-Za-z]", prev) and prev not in _JOIN_OK:
                continue  # '동서울대'의 '서울대'처럼 다른 이름의 일부
            if raw[j:].startswith(("입구", "왕", "병원", "공원", "역 ")) or (u["name"].isascii() is False and re.match(r"[A-Za-z]", raw[j:j + 1] or " ")):
                continue
            return {"name": u["name"], "region": u.get("region"), "campus_of": u.get("campus_of"),
                    "matched": m.group(0), "known": True}
    # 목록에 없는 학교: 'OO대학교' 정식 표기만 인정(소재지는 추측하지 않음)
    m = re.search(r"(?<![가-힣A-Za-z])([가-힣A-Za-z]{2,12}?(?:대학교|과학기술원))", raw)
    if m and not m.group(1).startswith(_STOP):
        return {"name": m.group(1), "region": None, "campus_of": None, "matched": m.group(1), "known": False}
    return None


def canon(name: str | None) -> str | None:
    """프로필에 들어온 학교 이름을 정식 명칭으로 바꾼다('부산대' → '부산대학교'). 모르면 그대로."""
    if not name:
        return name
    if name in BY_NAME:
        return name
    hit = find(name)
    return hit["name"] if hit else name


def main_of(name: str | None) -> str | None:
    """분교·캠퍼스면 본교 정식 명칭, 아니면 None."""
    u = BY_NAME.get(name or "")
    return u.get("campus_of") if u else None


def region_of(name: str | None) -> str | None:
    u = BY_NAME.get(name or "")
    return u.get("region") if u else None

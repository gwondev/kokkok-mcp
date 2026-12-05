"""콕콕 외부 연동 — 키는 환경 변수(빌더 MCP 시크릿)로만 받는다. 키가 없으면 동작 대신 안내를 돌려준다.

- 온통청년 청년정책 API(한국고용정보원): YOUTH_API_KEY
- 카카오톡 '나에게 보내기'(카카오 디벨로퍼스): KAKAO_REST_API_KEY, KAKAO_REFRESH_TOKEN, (선택) KAKAO_CLIENT_SECRET
- 공고 원문 실시간 확인: 키 불필요
"""
from __future__ import annotations

import json
import os
import re
import time

import httpx

import engine

UA = {"User-Agent": "Mozilla/5.0 (compatible; kokkok-mcp/1.2; +https://github.com/gwondev/kokkok-mcp)"}
YOUTH_URL = "https://www.youthcenter.go.kr/go/ythip/getPlcy"


# ---------------------------------------------------------------- 온통청년 청년정책
def _ymd(s: str | None) -> str | None:
    s = (s or "").strip()
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if re.fullmatch(r"\d{8}", s) else (s or None)


def youth_policies(keyword: str = "", region: str = "", age: int | None = None, page_size: int = 10) -> dict:
    key = os.environ.get("YOUTH_API_KEY")
    if not key:
        return {"상태": "미연결", "안내": "온통청년 API 키(YOUTH_API_KEY)가 서버에 설정되지 않아 실시간 정책 검색을 할 수 없다. "
                "내장 공고는 recommend·search_opportunities로 조회할 수 있다.", "출처": "https://www.youthcenter.go.kr"}
    params = {"apiKeyNm": key, "pageNum": 1, "pageSize": max(1, min(int(page_size or 10), 30)), "rtnType": "json"}
    if keyword:
        params["plcyNm"] = keyword[:50]
    try:
        r = httpx.get(YOUTH_URL, params=params, headers=UA, timeout=12)
        data = r.json()
    except Exception as e:  # noqa: BLE001
        return {"상태": "오류", "안내": f"온통청년 API 호출 실패({type(e).__name__}). 잠시 뒤 다시 시도한다."}
    res = data.get("result") or {}
    items = res.get("youthPolicyList") or data.get("youthPolicyList") or []
    if not items and keyword:  # 정책명에 없으면 키워드 필드로 재시도
        params.pop("plcyNm", None)
        params["plcyKywdNm"] = keyword[:50]
        try:
            items = (httpx.get(YOUTH_URL, params=params, headers=UA, timeout=12).json().get("result") or {}).get("youthPolicyList") or []
        except Exception:  # noqa: BLE001
            items = []
    out = []
    for it in items:
        lo = int(it.get("sprtTrgtMinAge") or 0) or None
        hi = int(it.get("sprtTrgtMaxAge") or 0) or None
        if age is not None and ((lo and age < lo) or (hi and age > hi)):
            continue
        org = it.get("sprvsnInstCdNm") or it.get("operInstCdNm") or ""
        if region and region not in (org + (it.get("rgtrInstCdNm") or "") + (it.get("plcyNm") or "")) and it.get("zipCd") and len(str(it.get("zipCd"))) < 6:
            continue
        out.append({"정책번호": it.get("plcyNo"), "정책명": it.get("plcyNm"), "분야": "/".join(x for x in (it.get("lclsfNm"), it.get("mclsfNm")) if x),
                    "주관기관": org, "지원내용": (it.get("plcySprtCn") or "")[:200], "대상연령": f"{lo or ''}~{hi or ''}세" if (lo or hi) else "제한 없음/확인 필요",
                    "신청기간": it.get("aplyYmd") or "상시/확인 필요", "사업기간": " ~ ".join(x for x in (_ymd(it.get("bizPrdBgngYmd")), _ymd(it.get("bizPrdEndYmd"))) if x),
                    "추가자격": (it.get("addAplyQlfcCndCn") or "")[:200], "신청링크": it.get("aplyUrlAddr") or it.get("refUrlAddr1"),
                    "원문": f"https://www.youthcenter.go.kr/youthPolicy/ythPlcyTotalSearch/ythPlcyDetail/{it.get('plcyNo')}" if it.get("plcyNo") else None})
    return {"상태": "연결", "출처": "온통청년(한국고용정보원) 청년정책 API — 실시간", "검색어": keyword, "건수": len(out), "정책": out,
            "참고": "온통청년 정책은 소득·지역 세부 요건이 많아 판정은 '확인 필요'로 보고 원문을 확인한다."}


# ---------------------------------------------------------------- 카카오톡 나에게 보내기
_TOKEN: dict = {"v": None, "exp": 0.0}


def _kakao_token() -> str | None:
    if _TOKEN["v"] and time.time() < _TOKEN["exp"] - 60:
        return _TOKEN["v"]
    rest, refresh = os.environ.get("KAKAO_REST_API_KEY"), os.environ.get("KAKAO_REFRESH_TOKEN")
    if not rest or not refresh:
        return None
    form = {"grant_type": "refresh_token", "client_id": rest, "refresh_token": refresh}
    if os.environ.get("KAKAO_CLIENT_SECRET"):
        form["client_secret"] = os.environ["KAKAO_CLIENT_SECRET"]
    r = httpx.post("https://kauth.kakao.com/oauth/token", data=form, timeout=10)
    j = r.json()
    if "access_token" not in j:
        raise RuntimeError(j.get("error_description") or j.get("error") or f"HTTP {r.status_code}")
    _TOKEN["v"], _TOKEN["exp"] = j["access_token"], time.time() + int(j.get("expires_in", 3600))
    return _TOKEN["v"]


def kakao_memo(text: str, link: str = "") -> dict:
    try:
        tok = _kakao_token()
    except Exception as e:  # noqa: BLE001
        return {"상태": "오류", "안내": f"카카오 토큰 갱신 실패: {str(e)[:120]}"}
    if not tok:
        return {"상태": "미연결", "안내": "카카오 연동 키(KAKAO_REST_API_KEY·KAKAO_REFRESH_TOKEN)가 서버에 없어 보내지 않았다. "
                "share_briefing 결과 문구를 카카오톡에 붙여 넣으면 된다.", "보낼_문구": text[:1000]}
    url = link or "https://www.youthcenter.go.kr"
    body = text.strip()
    if len(body) > 200:
        body = body[:197] + "…"
    tmpl = {"object_type": "text", "text": body, "link": {"web_url": url, "mobile_web_url": url}, "button_title": "원문 보기"}
    try:
        r = httpx.post("https://kapi.kakao.com/v2/api/talk/memo/default/send",
                       headers={"Authorization": f"Bearer {tok}"},
                       data={"template_object": json.dumps(tmpl, ensure_ascii=False)}, timeout=10)
        ok = r.status_code == 200 and r.json().get("result_code") == 0
    except Exception as e:  # noqa: BLE001
        return {"상태": "오류", "안내": f"카카오톡 전송 실패({type(e).__name__})"}
    return {"상태": "전송 완료" if ok else "전송 실패", "받는_곳": "서버에 연결된 카카오 계정의 '나와의 채팅'", "보낸_글자수": len(body),
            **({} if ok else {"응답": r.text[:200]})}


# ---------------------------------------------------------------- 원문 실시간 확인
DATE_PATS = [r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", r"(\d{1,2})\s*[.\/월]\s*(\d{1,2})\s*일?"]


def verify_source(opportunity_id: str) -> dict:
    o = engine.BY_ID.get(opportunity_id)
    if not o:
        return {"오류": f"없는 공고 id: {opportunity_id}"}
    dl = engine._deadline(o)
    words = [w for w in re.split(r"[\s·()\[\]「」『』<>,]+", o["title"]) if len(w) >= 2 and not w.isdigit()][:6]
    try:
        r = httpx.get(o["url"], headers=UA, timeout=10, follow_redirects=True)
        html = r.text
    except Exception as e:  # noqa: BLE001
        return {"공고명": o["title"], "원문": o["url"], "접속": f"실패({type(e).__name__})",
                "판단": "원문 사이트에 접속하지 못했다. 저장된 정보(" + (o.get("source_checked") or "") + " 확인)를 기준으로 안내하고 원문 확인을 권한다."}
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    hit = [w for w in words if w in text]
    dl_found = None
    if dl:
        cands = {dl.strftime("%Y.%m.%d"), dl.strftime("%Y-%m-%d"), dl.strftime("%Y. %m. %d"), f"{dl.month}월 {dl.day}일",
                 f"{dl.month}.{dl.day}", f"{dl.month:02d}.{dl.day:02d}", f"{dl.year}년 {dl.month}월 {dl.day}일"}
        dl_found = any(c in text for c in cands)
    ratio = len(hit) / max(1, len(words))
    closed = bool(re.search(r"접수\s*마감|모집\s*마감|마감되었|종료된\s*(?:공고|모집)", text))
    verdict = ("원문 일치" if ratio >= 0.5 and (dl_found or dl is None) else
               "제목 일치·마감일 표기 확인 필요" if ratio >= 0.5 else "원문 내용 확인 필요(페이지 구조상 자동 확인 불가)")
    return {"공고명": o["title"], "원문": str(r.url), "접속": f"HTTP {r.status_code}", "제목_단어_일치": f"{len(hit)}/{len(words)}",
            "마감일_표기_발견": dl_found, "마감_문구_감지": closed, "판단": verdict + (" · 페이지에 '마감' 문구가 있어 조기 마감 여부를 확인한다" if closed else ""),
            "저장된_마감": o.get("deadline"), "저장_확인일": o.get("source_checked")}

"""공식 공공데이터 동기화 (GitHub Actions에서 실행) — 콕콕 서버는 이 결과를 실시간으로 부르지 않는다.

흐름: 공식 API → 원본 응답 저장(sync/raw/*.json) → 사람이 검수 → opportunities.json 스냅샷 반영
- 키는 환경 변수(GitHub Secrets)로만 받는다. 키 값은 어떤 파일·로그에도 남기지 않는다.
- 한 소스가 실패해도 나머지는 계속 받는다(실패는 sync/raw/_status.json에 기록).

소스
1) 재정경제부 공공기관 채용정보 조회서비스(알리오)  — DATA_GO_KR_KEY
2) 한국장학재단 학자금지원정보(대학생, 파일데이터 자동 OpenAPI) — DATA_GO_KR_KEY
3) 고용24 국민내일배움카드 훈련과정 — WORK24_TRAINING_KEY
4) 온통청년 청년정책(한국고용정보원) — YOUTH_API_KEY
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sync", "raw")
KST = dt.timezone(dt.timedelta(hours=9))
TODAY = dt.datetime.now(KST).date()
STATUS: dict = {"실행시각_KST": dt.datetime.now(KST).isoformat(timespec="seconds"), "소스": {}}


def _mask(s: str) -> str:
    for k in ("DATA_GO_KR_KEY", "WORK24_TRAINING_KEY", "YOUTH_API_KEY"):
        v = os.environ.get(k)
        if v:
            s = s.replace(v, "***").replace(urllib.parse.quote(v, safe=""), "***")
    return s


def get(url: str, params: dict, timeout: int = 30) -> tuple[int, str]:
    q = urllib.parse.urlencode(params, safe=":")
    req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": "kokkok-sync/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:2000]
    except Exception as e:  # noqa: BLE001
        return 0, f"{type(e).__name__}: {e}"


def save(name: str, obj) -> None:
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def parse(body: str):
    try:
        return json.loads(body)
    except ValueError:
        return {"_비JSON": _mask(body[:3000])}


# ───────── 1) 알리오 채용정보 ─────────
def alio(key: str) -> None:
    base = "https://apis.data.go.kr/1051000/recruitment"
    rows, pages, last = [], 0, None
    for page in range(1, 31):  # 최대 3,000건
        code, body = get(f"{base}/list", {"serviceKey": key, "resultType": "json", "numOfRows": 100, "pageNo": page,
                                          "ongoingYn": "Y"})
        pages += 1
        j = parse(body)
        last = {"http": code, "keys": list(j.keys()) if isinstance(j, dict) else type(j).__name__}
        items = []
        if isinstance(j, dict):
            res = j.get("result") or j.get("response", {}).get("body", {}).get("items") or j.get("items") or []
            if isinstance(res, dict):
                res = res.get("item") or res.get("items") or []
            items = res if isinstance(res, list) else []
        if page == 1:
            save("alio_list_page1_raw.json", j)
        if not items:
            break
        rows.extend(items)
        if len(items) < 100:
            break
        time.sleep(0.3)
    save("alio_list.json", rows)
    # 체험형 인턴만 상세 조회(응시자격 원문 확보)
    def is_intern(r: dict) -> bool:
        t = json.dumps(r, ensure_ascii=False)
        return ("체험형" in t) or ("청년인턴" in t and "채용형" not in t)
    interns = [r for r in rows if is_intern(r)]
    details = []
    for r in interns[:80]:
        sn = r.get("recrutPblntSn") or r.get("sn") or r.get("recrutPbancSn")
        if not sn:
            continue
        code, body = get(f"{base}/detail", {"serviceKey": key, "resultType": "json", "sn": sn})
        details.append({"sn": sn, "http": code, "data": parse(body)})
        time.sleep(0.3)
    save("alio_intern_details.json", details)
    STATUS["소스"]["알리오"] = {"페이지": pages, "전체": len(rows), "체험형후보": len(interns), "상세": len(details), "마지막응답": last}


# ───────── 2) 한국장학재단 학자금지원정보(대학생) ─────────
def kosaf(key: str) -> None:
    # 파일데이터 자동변환 OpenAPI(odcloud). uddi는 공공데이터포털 활용신청 화면 기준.
    url = "https://api.odcloud.kr/api/15028252/v1/uddi:5f7d9941-264f-4e3b-be06-94e9e863a54e"
    rows, last = [], None
    for page in range(1, 21):
        code, body = get(url, {"serviceKey": key, "page": page, "perPage": 500, "returnType": "JSON"})
        j = parse(body)
        last = {"http": code, "keys": list(j.keys()) if isinstance(j, dict) else type(j).__name__,
                "msg": (j.get("msg") or j.get("message") or "") if isinstance(j, dict) else ""}
        data = j.get("data", []) if isinstance(j, dict) else []
        if page == 1:
            save("kosaf_page1_raw.json", j)
        if not data:
            break
        rows.extend(data)
        if len(data) < 500:
            break
        time.sleep(0.3)
    save("kosaf.json", rows)
    STATUS["소스"]["한국장학재단"] = {"전체": len(rows), "마지막응답": last}


# ───────── 3) 고용24 국민내일배움카드 훈련과정 ─────────
def work24(key: str) -> None:
    url = "https://www.work24.go.kr/cm/openApi/call/hr/callOpenApiSvcInfo310L01.do"
    start = TODAY.strftime("%Y%m%d")
    end = (TODAY + dt.timedelta(days=120)).strftime("%Y%m%d")
    rows, last = [], None
    for page in range(1, 11):
        code, body = get(url, {"authKey": key, "returnType": "JSON", "outType": "1", "pageNum": page, "pageSize": 100,
                               "srchTraStDt": start, "srchTraEndDt": end, "sort": "ASC", "sortCol": "TRNG_BGDE",
                               "crseTracseSe": "C0061"})  # C0061: K-디지털 트레이닝(공식 코드표 기준, 실패 시 raw로 확인)
        j = parse(body)
        if page == 1:
            save("work24_page1_raw.json", j)
        lst = []
        if isinstance(j, dict):
            lst = j.get("srchList") or j.get("returnJSON", {}) or []
            if isinstance(lst, str):
                try:
                    lst = json.loads(lst).get("srchList", [])
                except ValueError:
                    lst = []
            if isinstance(lst, dict):
                lst = lst.get("srchList", [])
        last = {"http": code, "keys": list(j.keys()) if isinstance(j, dict) else type(j).__name__}
        if not lst:
            break
        rows.extend(lst)
        if len(lst) < 100:
            break
        time.sleep(0.3)
    save("work24_training.json", rows)
    STATUS["소스"]["고용24_훈련과정"] = {"전체": len(rows), "마지막응답": last}


# ───────── 4) 온통청년 청년정책 ─────────
def youth(key: str) -> None:
    url = "https://www.youthcenter.go.kr/go/ythip/getPlcy"
    rows, last = [], None
    for page in range(1, 31):  # 최대 3,000건
        code, body = get(url, {"apiKeyNm": key, "pageNum": page, "pageSize": 100, "rtnType": "json"})
        j = parse(body)
        res = j.get("result", {}) if isinstance(j, dict) else {}
        lst = (res.get("youthPolicyList") if isinstance(res, dict) else None) or []
        last = {"http": code, "keys": list(j.keys()) if isinstance(j, dict) else type(j).__name__,
                "msg": _mask(str(j.get("resultMessage") or j.get("resultMsg") or ""))[:200] if isinstance(j, dict) else "",
                "전체건수": (res.get("pagging") or {}).get("totCount") if isinstance(res, dict) else None}
        if page == 1:
            save("youth_page1_raw.json", j)
        if not lst:
            break
        rows.extend(lst)
        if len(lst) < 100:
            break
        time.sleep(0.3)
    save("youth_policies.json", rows)
    # 대학생·졸업예정 청년이 지금 신청할 수 있을 법한 것만 따로 표시(검수 후보)
    def open_now(it: dict) -> bool:
        ap = str(it.get("aplyYmd") or "")
        ends = re.findall(r"(\d{8})", ap)
        return (not ends) or max(ends) >= TODAY.strftime("%Y%m%d")
    save("youth_open_candidates.json", [it for it in rows if open_now(it)])
    STATUS["소스"]["온통청년"] = {"전체": len(rows), "신청가능후보": sum(1 for it in rows if open_now(it)), "마지막응답": last}


def main() -> int:
    dk, wk = os.environ.get("DATA_GO_KR_KEY", "").strip(), os.environ.get("WORK24_TRAINING_KEY", "").strip()
    yk = os.environ.get("YOUTH_API_KEY", "").strip()
    for name, fn, key in (("알리오", alio, dk), ("한국장학재단", kosaf, dk), ("고용24_훈련과정", work24, wk), ("온통청년", youth, yk)):
        if not key:
            STATUS["소스"][name] = {"오류": "키 없음"}
            continue
        try:
            fn(key)
        except Exception as e:  # noqa: BLE001
            STATUS["소스"][name] = {"오류": _mask(f"{type(e).__name__}: {e}")[:300]}
    save("_status.json", STATUS)
    print(json.dumps(STATUS, ensure_ascii=False, indent=1))
    # 키가 어떤 산출물에도 들어가지 않았는지 확인
    for fn_ in os.listdir(OUT):
        txt = open(os.path.join(OUT, fn_), encoding="utf-8").read()
        if any(k and k in txt for k in (dk, wk, yk)):
            print("키 노출 감지 — 산출물 삭제", fn_)
            os.remove(os.path.join(OUT, fn_))
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

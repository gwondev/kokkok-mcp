"""콕콕 README·Knowledge 문서에 쓰는 숫자를 코드·데이터에서 직접 계산한다(손으로 세지 않음).

사용:
  /tmp/kvenv/bin/python /home/claude/work/docs/readme_metrics.py            # 표로 출력
  /tmp/kvenv/bin/python /home/claude/work/docs/readme_metrics.py --json     # JSON 출력
  /tmp/kvenv/bin/python /home/claude/work/docs/readme_metrics.py --check    # README.md에 지금 숫자가 그대로 적혀 있는지 검사
환경 변수 KOKKOK_REPO로 레포 위치를 바꿀 수 있다(기본 /home/claude/kokkok-mcp).
레포 파일은 읽기만 한다(바이트코드·pytest 캐시도 쓰지 않음).
"""
from __future__ import annotations

import collections
import inspect
import json
import os
import re
import subprocess
import sys
from urllib.parse import urlparse

REPO = os.environ.get("KOKKOK_REPO", "/home/claude/kokkok-mcp")
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
os.environ.setdefault("KAKAO_ENABLED", "false")  # 계산 중 실수로라도 전송하지 않음
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))

import engine  # noqa: E402
import features  # noqa: E402
import integrations  # noqa: E402
import schools  # noqa: E402
import server  # noqa: E402

AGENT_TOOLS = ["parse_profile", "consult_concern", "recommend", "check_eligibility", "get_opportunity",
               "plan_applications", "make_calendar_event", "add_my_schedule", "verify_source", "send_kakao_memo"]
COND_LABEL = {
    "status_allowed": "학적", "exclude_graduating": "졸업예정자 제외 명시", "grade_max": "학년 상한", "grade_min": "학년 하한",
    "age_min": "나이 하한", "age_max": "나이 상한", "schools": "소속 학교(교내 공고)", "region_residence": "거주지",
    "region_school": "학교 소재지", "majors": "전공", "gpa_min": "성적", "gpa_warning_min": "성적 경고 구간",
    "unemployed_required": "미취업", "income_required": "소득", "needs_check": "응시자격 세부(확인 필요 고정)",
    "degree_required": "학위", "other": "기타 조건 문장", "gpa_warning_note": "성적 경고 구간 설명", "full_time_required": "전일근무(재학생만 확인 필요)",
}


def opp_metrics() -> dict:
    O = engine.OPPS
    cat = collections.Counter(o["category"] for o in O)
    src = collections.Counter(o.get("source") or "기관 원문" for o in O)
    checked = collections.Counter(o.get("source_checked") for o in O)
    doms = {urlparse(o["url"]).netloc.lower().removeprefix("www.") for o in O}
    dls = sorted(o["deadline"] for o in O if o.get("deadline"))
    cond = collections.Counter(k for o in O for k, v in (o.get("conditions") or {}).items() if v not in (None, [], "", False))
    school_opps = [o for o in O if (o.get("conditions") or {}).get("schools")]
    by_school = collections.Counter(schools.canon(s) for o in school_opps for s in o["conditions"]["schools"])
    region_first = collections.Counter(("전국" if (o.get("region") or "").startswith("전국") else re.split(r"[\s(·]", o.get("region") or "-")[0]) for o in O)
    ids_by_prefix = collections.Counter(re.match(r"[A-Z]+", o["id"]).group(0) for o in O)
    return {
        "공고_수": len(O),
        "분야별": dict(cat.most_common()),
        "출처별": dict(src.most_common()),
        "원문_확인일별": dict(sorted(checked.items())),
        "DATA_NOTE(엔진 응답 문구)": engine.DATA_NOTE,
        "출처_도메인_수": len(doms),
        "마감_없음(상시)": sum(1 for o in O if not o.get("deadline")),
        "가장_이른_마감": dls[0] if dls else None,
        "가장_늦은_마감": dls[-1] if dls else None,
        "조건_종류별_공고_수": {COND_LABEL.get(k, k): n for k, n in cond.most_common()},
        "지역(첫_표기)": dict(region_first.most_common()),
        "id_접두어별": dict(ids_by_prefix.most_common()),
        "학교_한정_공고_수": len(school_opps),
        "교내공지(U)_수": sum(1 for o in O if o["id"].startswith("U")),
        "교내공지(U)_학교별": dict(collections.Counter(schools.canon(s) for o in O if o["id"].startswith("U")
                                                   for s in (o.get("conditions") or {}).get("schools") or []).most_common()),
        "지역_표기_공고가_없는_시도": [r for r in features.REGIONS if r not in region_first],
        "거주지_한정_공고": sum(1 for o in O if (o.get("conditions") or {}).get("region_residence")),
        "학교소재지_한정_공고": sum(1 for o in O if (o.get("conditions") or {}).get("region_school")),
        "학교_한정_공고_학교별": dict(by_school.most_common()),
        "교내공고_수록_학교(SCHOOL_PACKS)": engine.SCHOOL_PACKS,
        "교내공지_조사_학교(SURVEYED)": engine.SURVEYED,
        "교내공지_조사일": engine.SURVEY_DATE,
        "조사했지만_수록_공고_없는_학교": [s for s in engine.SURVEYED if s not in engine.SCHOOL_PACKS],
        "조사_밖에서_수록된_학교": [s for s in engine.SCHOOL_PACKS if s not in engine.SURVEYED],
    }


def univ_metrics() -> dict:
    U = schools.UNIVS
    return {"학교_수": len(U), "분교·캠퍼스_항목": sum(1 for u in U if u.get("campus_of")),
            "본교·단일캠퍼스_항목": sum(1 for u in U if not u.get("campus_of")),
            "시도_수": len({u.get("region") for u in U if u.get("region")}),
            "별칭_수": sum(len(u.get("aliases") or []) for u in U)}


def tool_metrics() -> dict:
    tools = server.mcp._tool_manager.list_tools()
    rows = []
    for t in tools:
        a = t.annotations
        rows.append({"name": t.name, "title": t.title, "agent": t.name in AGENT_TOOLS,
                     "readOnly": a.readOnlyHint, "idempotent": a.idempotentHint, "openWorld": a.openWorldHint,
                     "required": t.parameters.get("required", []), "params": list(t.parameters.get("properties", {}))})
    names = [r["name"] for r in rows]
    return {"서버_도구_수": len(rows), "에이전트_연결_도구_수": sum(r["agent"] for r in rows),
            "에이전트_연결인데_서버에_없는_도구": [n for n in AGENT_TOOLS if n not in names],
            "보조_도구_수": sum(not r["agent"] for r in rows),
            "읽기전용_도구_수": sum(bool(r["readOnly"]) for r in rows),
            "쓰기(readOnly=False)_도구": [r["name"] for r in rows if not r["readOnly"]],
            "외부접속(openWorld=True)_도구": [r["name"] for r in rows if r["openWorld"]],
            "도구": rows}


def limit_metrics() -> dict:
    rec_default = inspect.signature(engine.recommend).parameters["top_n"].default
    srv_sig = inspect.signature(server.recommend)
    return {
        "서버_버전": server.VERSION,
        "데모_기준일(DEMO_TODAY)": engine.DEMO_TODAY,
        "현재_기본_기준일": engine.base_date().date().isoformat(),
        "KOKKOK_BASE_DATE_설정": os.environ.get("KOKKOK_BASE_DATE") or "(없음)",
        "/api/chat_IP당_분당": server.CHAT_PER_MIN, "/api/chat_IP당_하루": server.CHAT_PER_DAY,
        "/api/chat_전체_분당": server.CHAT_GLOBAL_PER_MIN,
        "카카오_분당": integrations.KAKAO_PER_MIN, "카카오_하루": integrations.KAKAO_PER_DAY,
        "recommend_top_n_기본(MCP)": srv_sig.parameters["top_n"].default,
        "recommend_top_n_기본(engine 직접)": rec_default,
        "입력_글자_한도": dict(server._LONG, 그밖_문자열=2000),
        "준비시간(시간)": features.EFFORT_HOURS,
        "고정_목록": {"교내_조사_학교_수": len(engine.SURVEYED)},
    }


def test_metrics() -> dict:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    out = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--collect-only", "-q", "tests"],
                         cwd=REPO, env=env, capture_output=True, text=True).stdout
    ids = [l for l in out.splitlines() if "::" in l]
    per = collections.Counter(l.split("::")[0].split("/")[-1] for l in ids)
    run = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "tests"],
                         cwd=REPO, env=env, capture_output=True, text=True).stdout.strip().splitlines()
    import test_robust  # noqa: E402  (tests 폴더)
    weird = sum(len(test_robust._cases(n)) for n in test_robust.TOOLS if n not in test_robust.NETWORK)
    return {"테스트_수": len(ids), "파일별": dict(per), "실행_결과": run[-1] if run else "",
            "이상입력_호출_수(test_robust)": weird,
            "이상입력_대상_도구_수": sum(1 for n in test_robust.TOOLS if n not in test_robust.NETWORK),
            "이상입력_제외_네트워크_도구": sorted(test_robust.NETWORK)}


def gold_metrics() -> dict:
    import gold_eval
    out = {}
    for name in ("gold", "holdout"):
        if not os.path.exists(os.path.join(REPO, "tests", "gold", f"{name}.json")):
            continue
        r = gold_eval.evaluate(name) if "name" in inspect.signature(gold_eval.evaluate).parameters else gold_eval.evaluate()
        r.pop("불일치", None)
        out[name] = r
    out["첫_측정(개발용 gold, 코드 상수 DEV_FIRST)"] = getattr(gold_eval, "DEV_FIRST", None)
    out["첫_측정(검증용 holdout, 코드 상수 BLIND_FIRST)"] = getattr(gold_eval, "BLIND_FIRST", None)
    return out


def collect() -> dict:
    sys.path.insert(0, os.path.join(REPO, "tests"))
    return {"공고": opp_metrics(), "학교목록": univ_metrics(), "도구": tool_metrics(), "한도·기본값": limit_metrics(),
            "테스트": test_metrics(), "정확도": gold_metrics()}


def check_readme(m: dict) -> list[str]:
    """README.md에 지금 계산값이 그대로 들어 있는지 확인할 문구 목록."""
    o, t, l, te, g, u = m["공고"], m["도구"], m["한도·기본값"], m["테스트"], m["정확도"], m["학교목록"]
    want = [f"{o['공고_수']}건", f"도구 {t['서버_도구_수']}개", f"{t['에이전트_연결_도구_수']}개",
            f"{u['학교_수']}곳", f"{te['테스트_수']}개", f"{g['gold']['일치율'] * 100:.1f}%", f"{g['gold']['쌍']}쌍",
            f"분당 {l['/api/chat_IP당_분당']}회", f"하루 {l['/api/chat_IP당_하루']}회", f"분당 {l['/api/chat_전체_분당']}회",
            f"분당 {l['카카오_분당']}회", f"하루 {l['카카오_하루']}회", f"v{l['서버_버전']}",
            f"{o['학교_한정_공고_수']}건", f"{o['출처_도메인_수']}개"]
    if "holdout" in g:
        want += [f"{g['holdout']['일치율'] * 100:.1f}%", f"{g['holdout']['쌍']}쌍"]
    want += [f"| {k} | {v} |" for k, v in o["분야별"].items()]
    want += [f"| {k} | {v} |" for k, v in o["출처별"].items()]
    text = open(os.path.join(REPO, "README.md"), encoding="utf-8").read()
    return [w for w in want if w not in text]


if __name__ == "__main__":
    m = collect()
    if "--check" in sys.argv:
        miss = check_readme(m)
        print("README 숫자 검사:", "모두 있음" if not miss else "없는 문구 → " + ", ".join(miss))
        sys.exit(1 if miss else 0)
    if "--json" in sys.argv:
        print(json.dumps(m, ensure_ascii=False, indent=1, default=str))
    else:
        for sec, d in m.items():
            print(f"\n## {sec}")
            for k, v in d.items():
                if k == "도구":
                    for r in v:
                        print(f"  - {r['name']:22} 에이전트={'O' if r['agent'] else '-'} readOnly={r['readOnly']} "
                              f"openWorld={r['openWorld']} 필수={r['required']} 인자={r['params']}")
                else:
                    print(f"  {k}: {v}")

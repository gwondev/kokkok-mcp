"""실패 내성·결정성 테스트: 모든 MCP 도구에 이상한 입력을 넣어도 예외 없이 dict/str을 돌려주고, 같은 입력이면 같은 결과가 나와야 한다."""
import asyncio
import json
import os

os.environ.setdefault("KOKKOK_BASE_DATE", "2026-12-08")
os.environ["KAKAO_ENABLED"] = "false"  # 테스트에서 실제 발송 금지

import server  # noqa: E402

WEIRD = ["", " ", "abc", "-1", "0", "99999", "없는값", "A" * 5000, "😀🔥", "'; DROP TABLE", "2026-13-45", "null"]

TOOLS = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
NETWORK = {"verify_source", "youth_policy_search", "send_kakao_memo"}


def call(name, args):
    res = asyncio.run(server.mcp.call_tool(name, args))
    return res


def _cases(name):
    props = TOOLS[name].inputSchema.get("properties", {})
    out = [{}]
    for k, sch in props.items():
        for w in WEIRD:
            out.append({k: w})
        out.append({k: None})
        out.append({k: 12345})
        out.append({k: ["X99", "", None]})
        out.append({k: {"a": 1}})
    return out


def test_no_tool_crashes_on_weird_input():
    bad = []
    for name in TOOLS:
        if name in NETWORK:
            continue
        for args in _cases(name):
            try:
                out = str(call(name, args))
            except Exception as e:  # noqa: BLE001 — 입구 거절(validation error)도 실패로 본다
                bad.append((name, json.dumps(args, ensure_ascii=False)[:80], type(e).__name__, str(e)[:120]))
                continue
            if "처리 중 문제가 생겼어요" in out:  # 안전망에 걸렸다 = 숨은 버그
                bad.append((name, json.dumps(args, ensure_ascii=False)[:80], "safety-net", out[:160]))
    assert not bad, "\n".join(map(str, bad[:30]))


def test_same_input_same_output():
    cases = [
        ("recommend", {"profile": "A"}), ("recommend", {"profile": "B", "category": "장학금"}),
        ("check_eligibility", {"opportunity_id": "S04", "profile": "A"}),
        ("consult_concern", {"concern": "생활비가 빠듯하고 취업도 막막해요"}),
        ("add_my_schedule", {"text": "12월 15일 오후 2시 한전 면접", "today": "2026-12-05"}),
        ("check_mail_results", {"mail_text": "[IBK 기업은행] AI역량검사 응시 안내\n12월 9일 18:00까지", "today": "2026-12-05"}),
        ("plan_applications", {"profile": "A"}), ("due_soon", {"profile": "A", "within_days": 30}),
        ("parse_profile", {"text": "광주 사는 컴공 4학년 25살 취준생"}),
    ]
    for name, args in cases:
        a = [str(call(name, args)) for _ in range(3)]
        assert a[0] == a[1] == a[2], name

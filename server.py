"""콕콕 MCP 서버 — Streamable HTTP(/mcp) + 데모 웹 화면(/) + 에이전트 호출 프록시(/api/chat)."""
from __future__ import annotations

import json
import os
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse

import engine

PORT = int(os.environ.get("PORT", "8000"))
WEB_DIR = os.path.dirname(os.path.abspath(__file__))

mcp = FastMCP(
    "kokkok",
    instructions=(
        "콕콕: 대학생·졸업예정자·청년에게 지금 지원할 수 있는 공모전·장학금·체험형 인턴·청년 지원사업을 "
        "자격 원문 근거와 함께 골라 주는 도구 모음. 판정과 점수는 규칙 코드로 계산되므로 같은 입력이면 항상 같은 결과다."
    ),
    host="0.0.0.0",
    port=PORT,
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

PROFILE_DOC = (
    "profile: 'A'·'B'(미리 정의된 시연 프로필) 또는 객체. 객체 키 — preset('A'|'B', 선택), residence(거주 시·도, 예 '광주'), "
    "school_region(학교 소재 시·도), status('재학'|'휴학'|'졸업예정'|'졸업'), grade(학년 숫자), age(만 나이), major(전공), "
    "gpa(4.5 만점 평점), unemployed(미취업 여부 true/false), interests(관심 분야 목록: IT, 데이터, AI, 창업, 디자인, 영상, 글쓰기, "
    "마케팅, 정책, 공공기관, 금융, 환경, 사회공헌). 모르는 값은 넣지 않는다(넣지 않으면 '확인 필요'로 판정)."
)


@mcp.tool(description=(
    "사용자 프로필에 맞는 공고를 추천한다. 모든 공고의 자격 조건을 규칙 코드로 판정(충족/확인 필요/불충족)하고 "
    "콕 점수(100점 고정 산식)를 계산해 마감 빠른 순→점수 순으로 돌려준다. 불충족 공고는 '제외'에 첫 불충족 사유와 함께 담긴다. "
    "추천·'지원 가능한 거'·'이번 주 뭐 낼까' 요청이면 반드시 이 도구를 먼저 부른다. "
    + PROFILE_DOC +
    " category: '공모전'|'장학금'|'인턴'|'지원사업'|''(전체). today: 'YYYY-MM-DD'(비우면 데모 기준일 2026-12-08 고정 — 재현성용; "
    "사용자가 '실시간'·'오늘 기준'이라고 하면 오늘 날짜를 넣는다). top_n: 최대 개수(기본 10). exclude_ids: 사용자가 관심 없다고 한 공고 id 목록. "
    "keyword: 제목·주최·태그 검색어(선택)."
))
def recommend(profile: Any = "A", category: str = "", today: str = "", top_n: int = 10,
              exclude_ids: list[str] | None = None, keyword: str = "") -> dict:
    return engine.recommend(profile, category, today, top_n, exclude_ids, keyword)


@mcp.tool(description=(
    "공고 하나에 대해 사용자가 지원 가능한지 조건별로 판정한다(학적·학년·학위·나이·거주지·학교 소재지·전공·성적·취업 여부·소득). "
    "'이거 나 돼?', 'n번 지원 가능해?' 같은 요청에 쓴다. 결과의 근거_원문을 큰따옴표로 인용해 답한다. "
    + PROFILE_DOC + " opportunity_id: 공고 id(예 'S03'). today: 비우면 데모 기준일."
))
def check_eligibility(opportunity_id: str, profile: Any = "A", today: str = "") -> dict:
    o = engine.BY_ID.get(opportunity_id)
    if not o:
        return {"오류": f"없는 공고 id: {opportunity_id}"}
    p = engine.resolve_profile(profile)
    ch = engine.check(o, p)
    sc = engine.score(o, p, ch["판정"])
    t = engine._today(today)
    return {**engine._brief(o, t), **ch, "점수": sc["점수"], "점수식": sc["식"]}


@mcp.tool(description=(
    "공고를 검색한다(판정 없이 목록만). query는 제목·주최·태그·자격 문장에서 찾는다. category로 분야를 거를 수 있다. "
    "'IT 공모전 뭐 있어?', '광주 인턴 있어?'처럼 둘러보기 요청에 쓴다. 마감 지난 공고는 빼고 마감순으로 준다."
))
def search_opportunities(query: str = "", category: str = "", today: str = "") -> list[dict]:
    t = engine._today(today)
    res = []
    for o in engine.OPPS:
        if category and category not in o["category"]:
            continue
        hay = " ".join([o["title"], o["organizer"], o.get("region") or "", " ".join(o.get("tags") or []), o.get("eligibility_text", "")])
        if query and not all(q in hay for q in query.split()):
            continue
        dl = engine._deadline(o)
        if dl and dl.date() < t.date():
            continue
        res.append(engine._brief(o, t))
    return sorted(res, key=lambda r: r["마감"] if r["마감"] != "상시" else "9999")


@mcp.tool(description="공고 상세(자격 원문, 조건, 혜택, 제출 방법, 제출 서류, 원문 링크)를 돌려준다. opportunity_id 예: 'C07'.")
def get_opportunity(opportunity_id: str) -> dict:
    return engine.BY_ID.get(opportunity_id) or {"오류": f"없는 공고 id: {opportunity_id}"}


@mcp.tool(description=(
    "공고의 제출 서류 체크리스트와 제출 방법을 돌려준다. 'n번 서류 뭐 필요해?'에 쓴다. 공고 데이터에 있는 서류만 돌려주므로 "
    "결과에 없는 서류를 지어내지 않는다."
))
def document_checklist(opportunity_id: str) -> dict:
    if opportunity_id not in engine.BY_ID:
        return {"오류": f"없는 공고 id: {opportunity_id}"}
    return engine.checklist(opportunity_id)


@mcp.tool(description=(
    "공고 마감 일정을 캘린더에 넣을 수 있게 만든다: 구글 캘린더 '바로 추가' 링크, .ics 파일 내용(톡캘린더·아이폰·아웃룩 가져오기용), "
    "D-7·D-3·D-1 알림(기준일 이전 알림은 뺌). 'n번 마감 넣어 줘', '일정 등록해 줘'에 쓴다. 링크를 그대로 사용자에게 준다."
))
def make_calendar_event(opportunity_id: str, reminders_days: list[int] | None = None, today: str = "") -> dict:
    if opportunity_id not in engine.BY_ID:
        return {"오류": f"없는 공고 id: {opportunity_id}"}
    return engine.calendar(opportunity_id, reminders_days, today)


@mcp.tool(description=(
    "고른 공고들로 카카오톡 '나에게 보내기'·단톡방 공유에 붙여 넣을 짧은 브리핑 문구를 만든다(점수·공고명·D-day·링크). "
    "'카톡으로 보내 줘', '친구한테 공유할 문구'에 쓴다."
))
def share_briefing(opportunity_ids: list[str], profile: Any = "A", today: str = "") -> str:
    ids = [i for i in opportunity_ids if i in engine.BY_ID]
    return engine.briefing(ids, profile, today)


@mcp.tool(description="미리 정의된 시연 프로필 A·B의 내용과 콕 점수 산식·판정 규칙 설명을 돌려준다. 사용자가 규칙을 물으면 쓴다.")
def rules_and_presets() -> dict:
    return {
        "프로필": engine.PRESETS,
        "판정": "조건별로 충족/확인 필요/불충족. 하나라도 불충족이면 제외, 정보가 없으면 확인 필요(추측 금지). 졸업예정자는 '재학' 허용 공고에 포함(제외 명시 공고 빼고). 소득 요건은 항상 확인 필요.",
        "점수": "혜택(최대 금액 구간 8~30) + 선발(인원 구간 5~25, 추첨 +3) + 준비(폼25·짧은 글20·문서12·면접8) + 관심(태그 일치20·전공무관10·그 밖5) − 확인필요 10",
        "정렬": "마감 빠른 순 → 점수 높은 순 → 공고명",
        "데모 기준일": engine.DEMO_TODAY,
        "공고 수": len(engine.OPPS),
    }


# ---------------------------------------------------------------- 웹 화면 + 프록시
@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request):
    return PlainTextResponse("ok")


@mcp.custom_route("/", methods=["GET"])
async def index(_: Request):
    path = os.path.join(WEB_DIR, "index.html")
    if os.path.exists(path):
        return FileResponse(path, media_type="text/html; charset=utf-8")
    return PlainTextResponse("kokkok mcp server")


@mcp.custom_route("/api/opportunities", methods=["GET"])
async def api_opps(_: Request):
    return JSONResponse([engine._brief(o, engine._today("")) | {"id": o["id"]} for o in engine.OPPS])


@mcp.custom_route("/api/chat", methods=["POST"])
async def api_chat(request: Request):
    url = os.environ.get("AGENT_URL")
    key = os.environ.get("AGENT_API_KEY")
    if not url or not key:
        return JSONResponse({"error": "AGENT_URL/AGENT_API_KEY 환경 변수가 없습니다."}, status_code=503)
    body = await request.json()
    msg = str(body.get("message", ""))[:4000]
    payload: dict[str, Any] = {"input_value": msg, "input_type": "chat", "output_type": "chat"}
    if body.get("session_id"):
        payload["session_id"] = str(body["session_id"])[:100]
    async with httpx.AsyncClient(timeout=180) as c:
        r = await c.post(url, json=payload, headers={"x-api-key": key, "Content-Type": "application/json"})
    try:
        data = r.json()
        text = data["outputs"][0]["outputs"][0]["results"]["message"]["text"]
    except Exception:
        return JSONResponse({"error": f"에이전트 응답 오류 {r.status_code}", "raw": r.text[:500]}, status_code=502)
    return JSONResponse({"text": text, "session_id": data.get("session_id")})


def main():
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()

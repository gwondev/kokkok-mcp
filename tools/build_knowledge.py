"""opportunities.json → knowledge/콕콕_공고원문_{분야}.md (빌더 Knowledge 업로드용 참고 문서).
판정·점수·마감 계산은 MCP 도구가 하고, 이 문서는 자격 원문을 설명할 때만 쓴다.
사용: python tools/build_knowledge.py"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATS = ["공모전", "장학금", "인턴", "지원사업"]


def main():
    ops = json.load(open(os.path.join(ROOT, "opportunities.json"), encoding="utf-8"))
    for cat in CATS:
        items = [o for o in ops if o["category"] == cat]
        lines = [f"# 콕콕 공고 원문 — {cat} ({len(items)}건)", "",
                 f"이 문서는 콕콕 MCP 서버 데이터(opportunities.json)의 {cat} 공고 자격 원문을 그대로 옮긴 참고 자료다. "
                 "판정·점수·마감 계산은 반드시 MCP 도구 결과를 따르고, 이 문서는 설명 보강에만 쓴다. "
                 "마감이 지난 공고는 도구 결과에 나오지 않는다.", ""]
        for o in items:
            sc = (o.get("conditions") or {}).get("schools") or []
            lines += [f"## {o['id']} {o['title']}",
                      f"- 주최: {o.get('organizer') or ''}",
                      f"- 마감: {o.get('deadline') or '상시'}",
                      f"- 지역: {o.get('region') or '전국'}"]
            if sc:
                lines.append(f"- 교내 한정: {', '.join(sc)} 학생만 (다른 학교 학생에게는 추천하지 않음)")
            lines += [f"- 혜택: {o.get('benefit_text') or ''}",
                      f"- 자격 원문: {o.get('eligibility_text') or ''}",
                      f"- 신청 방법: {o.get('how_to_apply') or ''}",
                      f"- 출처: {o.get('source') or ''} (원문 확인 {o.get('source_checked') or ''})",
                      f"- 원문 링크: {o['url']}", ""]
        with open(os.path.join(ROOT, "knowledge", f"콕콕_공고원문_{cat}.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        print(cat, len(items))


if __name__ == "__main__":
    main()

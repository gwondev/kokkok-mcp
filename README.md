# 콕콕 MCP 서버 (kokkok-mcp)

> 내 조건에 딱 맞는 기회만, 콕. — 2026 Be My Agent 공모전 출품작 '콕콕'의 MCP 서버

대학생·졸업예정자·청년이 **지금 지원할 수 있는** 공모전·장학금·체험형 인턴·청년 지원사업을 골라 줍니다.
자격 판정과 점수는 **LLM이 아니라 규칙 코드**로 계산하므로, 누가 몇 번을 실행해도 같은 입력이면 같은 결과가 나옵니다.

## MCP 도구 (Streamable HTTP, `/mcp`)
| 도구 | 하는 일 |
|---|---|
| `recommend` | 프로필로 전체 공고를 판정(충족/확인 필요/불충족) → 콕 점수 → 마감순 추천 + 제외 사유 |
| `check_eligibility` | 공고 하나를 조건별(학적·학년·학위·나이·거주지·학교·전공·성적·취업·소득)로 판정 |
| `search_opportunities` | 검색어·분야로 공고 둘러보기 |
| `get_opportunity` | 공고 상세(자격 원문·혜택·서류·원문 링크) |
| `document_checklist` | 제출 서류 체크리스트 |
| `make_calendar_event` | 구글 캘린더 바로 추가 링크 + .ics + D-7/3/1 알림 |
| `share_briefing` | 카카오톡 공유용 브리핑 문구 |
| `rules_and_presets` | 판정 규칙·점수 산식·시연 프로필 |
| `parse_profile` | 자기소개 문장 → 판정용 프로필(규칙 파서, 빠진 항목 안내) |
| `compare_opportunities` | 공고 2~5개 같은 기준으로 나란히 비교 |
| `plan_applications` | 마감 역산 준비 일정표·주별 부담·과부하 경고 |
| `draft_inquiry` | '확인 필요' 조건 → 주최 측 문의 메일 초안(보내지 않음) |
| `due_soon` | N일 안 마감 지원 가능 공고 + 알림 문구 |
| `verify_source` | 공고 원문에 실시간 접속해 제목·마감일·마감 문구 확인 |
| `youth_policy_search` | 온통청년(한국고용정보원) 청년정책 API 실시간 검색 |
| `send_kakao_memo` | 카카오톡 '나와의 채팅'으로 브리핑 전송 |

## 콕 점수 (100점)
혜택(8~30) + 선발 가능성(5~25, 추첨 +3) + 준비 부담(폼 25·짧은 글 20·문서 12·면접 8) + 관심 분야(일치 20·전공무관 10·그 밖 5) − 확인 필요 10

## 데이터
`opportunities.json` — 2026-12-04 원문을 확인해 모은 실제 공고 39건(공모전 14·장학금 10·인턴 8·지원사업 7). 데모 기준일 2026-12-08(재현성), 실시간 모드는 오늘 날짜.

## 외부 연동 (키는 빌더 MCP 시크릿으로만 주입, 저장소에 없음)
| 환경 변수 | 용도 |
|---|---|
| `YOUTH_API_KEY` | 온통청년 청년정책 API (youthcenter.go.kr OPEN API) |
| `KAKAO_REST_API_KEY`, `KAKAO_REFRESH_TOKEN`, `KAKAO_CLIENT_SECRET`(선택) | 카카오톡 메시지 API '나에게 보내기' (talk_message 동의) |
| `AGENT_URL`, `AGENT_API_KEY` | 데모 웹 `/api/chat` → Be My Agent 운영 엔드포인트 |

키가 없으면 해당 도구는 실행 대신 '미연결' 안내를 돌려주고, 나머지 도구는 그대로 동작합니다.

## 재현성·보안 (v1.5)
- 기준일: `today`를 비우면 데모 기준일(2026-12-08)과 오늘(KST) 중 늦은 날 → 같은 날 같은 입력이면 같은 결과, 이미 마감된 공고는 나오지 않음. `KOKKOK_BASE_DATE`로 고정 가능.
- 입력 방어: 잘못된 날짜·숫자·프로필 형식은 예외 대신 기본값으로 보정하고 응답에 `보정`·`무시된_id`로 표시.
- 카카오톡 전송: 공고 id로 서버가 문구를 조립(임의 문구·링크 불가), 분당 3회·하루 30회 제한, `KAKAO_ENABLED=false`로 끌 수 있음.
- `/api/chat`: IP당 분당 5회·하루 100회 제한, 잘못된 요청은 400.
- 원문 확인: 리다이렉트 3회·응답 1MB 제한, 내부 주소 차단.
- 테스트: `python -m pytest -q tests` (재현성·마감 제외·이상 입력·프로필 파서).

## 데모 웹
`/` 메신저형 데모 화면, `/api/chat`은 환경 변수 `AGENT_URL`·`AGENT_API_KEY`로 Be My Agent 운영 엔드포인트를 호출합니다(키는 저장소에 두지 않습니다).

## 실행
```
docker build -t kokkok-mcp . && docker run -p 8000:8000 kokkok-mcp
```

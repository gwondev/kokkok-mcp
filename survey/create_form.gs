/**
 * 콕콕 사용자 설문 — 구글 폼 자동 생성 스크립트 (Google Apps Script)
 *
 * 쓰는 법
 *   1) script.google.com → 새 프로젝트 → 이 파일 전체를 Code.gs에 붙여 넣기
 *   2) 아래 CONFIG 값만 확인·수정
 *   3) 함수 선택 칸에서 createKokkokSurvey 를 고르고 [실행] → 권한 허용
 *   4) [실행 로그]에 찍힌 폼 편집 URL · 응답 URL · 스프레드시트 URL 확인
 *   한 번 실행할 때마다 폼과 스프레드시트가 새로 하나씩 만들어져요. 두 번 실행하지 마세요.
 *   (중간에 오류가 나면 드라이브에서 만들어진 폼·시트를 지우고 다시 실행)
 *
 * 원본: form_spec.json (spec_version 1.0, 2026-12-06) — 맨 아래 SPEC 객체가 그 내용 그대로예요.
 *       문구를 고치고 싶으면 SPEC 안의 글자를 고치면 돼요. 구조(섹션·분기)는 건드리지 않는 게 안전해요.
 *
 * 쓰는 서비스: FormApp, SpreadsheetApp(응답 시트 만들기), Logger — 모두 Apps Script 기본 제공, 외부 라이브러리 없음.
 *
 * ─────────────────────────────────────────────────────────────────────
 * 수동 설정 필요 (Apps Script로는 못 하거나, 계정 종류에 따라 다를 수 있는 것)
 * ─────────────────────────────────────────────────────────────────────
 *  [1] 설문 마감 자동 종료 — form_spec의 accepting_responses_until
 *      구글 폼에는 '날짜가 되면 자동으로 응답 받기 끄기' 기능이 없어요.
 *      방법: CONFIG.SURVEY_DEADLINE 날짜에 폼 편집 화면 → [응답] 탭 → '응답 받기' 스위치를 끄기.
 *
 *  [2] 게시·응답자 범위 확인
 *      최근 구글 폼은 '게시' 단계가 따로 있어요. 스크립트가 지원되는 환경이면 게시까지 해 두지만,
 *      실행 로그에 '게시 상태 확인 필요'가 찍히면 폼 편집 화면 오른쪽 위 [게시] 버튼을 눌러 주세요.
 *      [게시] 옆 '응답자' 설정이 '링크가 있는 모든 사용자'인지도 확인해 주세요
 *      (학교·회사 Workspace 계정이면 '조직 내 사용자만'으로 잡힐 수 있어요 → 카톡 친구가 못 열어요).
 *
 *  [3] 응답 시트 공유는 '제한됨' 그대로 두기
 *      새 스프레드시트는 기본이 '제한됨(나만)'이라 따로 할 일은 없어요. 공유 버튼만 누르지 마세요(survey.md 5장).
 *
 *  [4] 미리보기 시험 제출 4갈래 → 시험 응답 삭제
 *      휴학/졸업 × 직접/추천 네 갈래로 미리보기(눈 모양 아이콘)에서 한 번씩 제출해 분기를 확인하고,
 *      실제 발송 전에 [응답] 탭 → 더보기(⋮) → '모든 응답 삭제', 연결된 시트에서도 시험 행을 지워 주세요.
 *
 *  [5] 추천 정원이 찼을 때 '추천 보상 마감' 표시
 *      운영 중에 하는 일이라 스크립트에 넣지 않았어요.
 *      방법: 폼 편집 → '기프티콘 받기' 섹션 설명 맨 위에 '※ 추천 보상 마감' 한 줄 추가.
 *
 *  [6] 폼 테마(색·글꼴·머리글 이미지)
 *      FormApp에 테마 설정 기능이 없어요. 원하면 폼 편집 화면 위쪽 팔레트 아이콘에서 직접 바꿔 주세요.
 */

// ─────────────────────────────────────────────────────────────────────
// CONFIG — 값만 바꾸면 돼요. 폼 본문에 들어가는 자리표시자([[...]])가 이 값으로 바뀌어요.
// 기본값은 survey.md / form_spec.json의 권장값이에요.
// ─────────────────────────────────────────────────────────────────────
const CONFIG = {
  // 만든 폼·응답 시트를 넣을 드라이브 폴더(3. 비 마이 에이전트 공모전 콕콕(2026)). 비우면 내 드라이브 루트에 생겨요.
  TARGET_FOLDER_ID: '1KV_wVD_dW0K0LL-BH19B8c9PzdH4n1X2',

  // [[콕콕 체험 링크]] — 응답자가 써 볼 콕콕 웹 주소. S1 안내와 S5 설명에 들어가요.
  // ※ 아직 확정된 주소가 아니에요(임시 기본값). 배포 주소가 정해지면 바꿔 주세요.
  KOKKOK_URL: 'https://kokkok.gwon.run',

  // [[설문 마감일]] — 응답 받기를 끄는 날. 폼 본문에는 들어가지 않고, 실행 로그 알림과 발송 문구(message.md)용이에요.
  // 예: '12월 14일(일) 밤 12시'
  SURVEY_DEADLINE: '12월 10일(목) 밤 12시',

  // [[발송 시점]] — 확인 메시지 "기프티콘은 [[발송 시점]] 안에 보낼게요"에 들어가요.
  // 권장값 '응답 확인 후 하루' → "기프티콘은 응답 확인 후 하루 안에 보낼게요."
  SEND_TIMING: '응답 확인 후 하루',

  // [[추천 정원]] — 비컴공 추천 보상 선착순 인원 = 10 − 성권이 직접 보낸 비컴공 인원.
  // 기본값 10은 '직접 보낸 비컴공 0명'일 때 값이에요. 직접 보낸 인원을 빼서 고쳐 주세요(0~10 정수).
  REFERRAL_QUOTA: 10,

  // [[파기 기한]] — 연락처 파기 기한. 문장: "늦어도 [[파기 기한]]까지 파기"
  // 권장: 설문 마감 후 14일 이내(발송이 끝나면 바로). 날짜를 정했으면 '12월 28일'처럼 바꿔도 돼요.
  DISPOSAL_DEADLINE: '설문 마감 후 14일',

  // [[익명 데이터 보관 기한]] — 이름·연락처를 뺀 응답의 보관 기한. 문장: "익명 상태로 [[익명 데이터 보관 기한]]까지"
  // 권장: 공모전 결과 발표 후 삭제.
  ANON_RETENTION: '공모전 결과 발표일',

  // 응답 스프레드시트 이름 (form_spec.settings.link_to_sheets.new_spreadsheet_name)
  SPREADSHEET_NAME: '콕콕 설문 응답 (원본 — 연락처 포함, 발송 후 파기)',
};

/** 자리표시자 → CONFIG 값 */
function placeholderMap_() {
  return {
    '[[콕콕 체험 링크]]': CONFIG.KOKKOK_URL,
    '[[설문 마감일]]': CONFIG.SURVEY_DEADLINE,
    '[[발송 시점]]': CONFIG.SEND_TIMING,
    '[[추천 정원]]': String(CONFIG.REFERRAL_QUOTA),
    '[[파기 기한]]': CONFIG.DISPOSAL_DEADLINE,
    '[[익명 데이터 보관 기한]]': CONFIG.ANON_RETENTION,
  };
}

// 실행 중 모은 경고(로그 끝에 한꺼번에 출력)
const WARNINGS_ = [];

// ─────────────────────────────────────────────────────────────────────
// 실행 함수 — 이것 하나만 실행하면 돼요.
// ─────────────────────────────────────────────────────────────────────
function createKokkokSurvey() {
  checkConfig_();

  const sections = SPEC.sections;
  const firstSectionId = sections[0].id;

  // 1) 폼 만들기 + 설정
  const form = FormApp.create(fill_(SPEC.form.title));
  form.setDescription(fill_(SPEC.form.description));
  applySettings_(form, SPEC.form.settings);

  // 2) 섹션·문항 (form_spec 순서 그대로)
  const pages = {};     // 섹션 id → PageBreakItem
  const branching = []; // 선택지마다 이동할 섹션이 있는 문항 — 모든 섹션을 만든 뒤 선택지를 넣어요
  let itemCount = 0;

  sections.forEach(function (sec, i) {
    if (i === 0) {
      // 첫 섹션은 폼 첫 페이지라 페이지 나눔이 없어요. '제목 및 설명' 블록으로 안내문을 넣어요.
      const header = form.addSectionHeaderItem().setTitle(fill_(sec.title));
      if (sec.description) header.setHelpText(fill_(sec.description));
    } else {
      const pb = form.addPageBreakItem().setTitle(fill_(sec.title));
      if (sec.description) pb.setHelpText(fill_(sec.description));
      pages[sec.id] = pb;
    }
    sec.items.forEach(function (it) {
      addItem_(form, it, branching);
      itemCount++;
    });
  });

  // 3) 답변 기준 섹션 이동 (Q1 → S2B/S3, G1 → S8/S9/제출)
  branching.forEach(function (b) {
    const choices = b.spec.options.map(function (o) {
      const label = fill_(o.label);
      return o.go_to ? b.item.createChoice(label, navTarget_(o.go_to, pages, firstSectionId))
                     : b.item.createChoice(label);
    });
    b.item.setChoices(choices);
  });

  // 4) 섹션이 끝난 뒤 이동 (after_section). 예: S2 → S3(휴학 섹션 건너뜀), S8 → 제출(S9로 넘어가지 않게)
  applySectionNavigation_(form, sections, pages, firstSectionId);

  // 5) 응답 스프레드시트 연결
  const ss = SpreadsheetApp.create(CONFIG.SPREADSHEET_NAME || SPEC.form.spreadsheet_name);
  if (CONFIG.TARGET_FOLDER_ID) {
    const folder = DriveApp.getFolderById(CONFIG.TARGET_FOLDER_ID);
    DriveApp.getFileById(form.getId()).moveTo(folder);
    DriveApp.getFileById(ss.getId()).moveTo(folder);
  }
  form.setDestination(FormApp.DestinationType.SPREADSHEET, ss.getId());
  removeEmptyDefaultSheet_(ss.getId());

  // 6) 게시 (지원되는 환경에서만) + 남은 자리표시자 점검
  publish_(form);
  checkLeftoverPlaceholders_(form);

  // 7) 결과 출력
  const publishedUrl = form.getPublishedUrl();
  let shortUrl = '';
  try { shortUrl = form.shortenFormUrl(publishedUrl); } catch (e) { /* 짧은 주소는 선택 */ }

  Logger.log('콕콕 설문 폼을 만들었어요. 입력 칸 %s개, 섹션 %s개', itemCount, sections.length);
  Logger.log('폼 편집 URL: %s', form.getEditUrl());
  Logger.log('응답 URL(설문 링크): %s', publishedUrl);
  if (shortUrl) Logger.log('응답 URL(짧은 주소): %s  ← message.md의 [[설문 링크]]에 넣으면 돼요', shortUrl);
  Logger.log('응답 스프레드시트 URL: %s', ss.getUrl());
  Logger.log('설문 마감일(%s)에 [응답] 탭에서 \'응답 받기\'를 직접 꺼 주세요. 구글 폼은 자동 종료 기능이 없어요.', CONFIG.SURVEY_DEADLINE);
  Logger.log('발송 전에 미리보기로 휴학/졸업 × 직접/추천 네 갈래를 시험 제출하고, 시험 응답은 지워 주세요.');
  if (WARNINGS_.length) {
    Logger.log('── 확인이 필요한 항목 %s개 ──', WARNINGS_.length);
    WARNINGS_.forEach(function (w) { Logger.log('- ' + w); });
  }
}

// ─────────────────────────────────────────────────────────────────────
// 폼 설정 (form_spec.form.settings)
// ─────────────────────────────────────────────────────────────────────
function applySettings_(form, s) {
  // 이메일 주소 수집 끔 — 새 API(setEmailCollectionType)가 있으면 그것을, 없으면 예전 API를 써요.
  if (typeof form.setEmailCollectionType === 'function' && FormApp.EmailCollectionType) {
    form.setEmailCollectionType(s.collect_email_addresses
      ? FormApp.EmailCollectionType.VERIFIED
      : FormApp.EmailCollectionType.DO_NOT_COLLECT);
  } else {
    form.setCollectEmail(!!s.collect_email_addresses);
  }
  // 응답 1회로 제한 끔 — 켜면 구글 로그인이 필요해져 카톡 인앱 브라우저에서 이탈이 늘어요.
  form.setLimitOneResponsePerUser(!!s.limit_to_1_response);
  form.setAllowResponseEdits(!!s.allow_response_editing);        // 제출 후 수정 끔
  form.setProgressBar(!!s.show_progress_bar);                    // 진행률 표시
  form.setShuffleQuestions(!!s.shuffle_question_order);          // 질문 순서 섞기 끔
  form.setShowLinkToRespondAgain(!!s.show_link_to_submit_another_response); // '다른 응답 제출' 링크 끔
  form.setIsQuiz(!!s.is_quiz);                                   // 퀴즈 아님
  form.setConfirmationMessage(fill_(s.confirmation_message));    // 확인 메시지
  // 응답 요약(차트)을 응답자에게 보여 주지 않음 — 다른 사람 응답이 보이지 않게(구글 기본값과 같음)
  form.setPublishingSummary(false);
  form.setAcceptingResponses(true);
  // 로그인 요구 끔 — Workspace(학교·회사) 계정에서만 의미가 있고, 개인 계정에선 오류가 날 수 있어 무시해요.
  try { form.setRequireLogin(false); } catch (e) { /* 개인 계정: 해당 없음 */ }
}

// ─────────────────────────────────────────────────────────────────────
// 문항 만들기
// ─────────────────────────────────────────────────────────────────────
function addItem_(form, it, branching) {
  const hasGoTo = (it.options || []).some(function (o) { return !!o.go_to; });
  const labels = (it.options || []).map(function (o) { return fill_(o.label); });
  let item;

  switch (it.type) {
    case 'CHECKBOXES':
      item = form.addCheckboxItem();
      if (hasGoTo) throw new Error(it.id + ': 체크박스는 섹션 이동을 쓸 수 없어요(구글 폼 제약).');
      item.setChoiceValues(labels);
      if (it.other_option) item.showOtherOption(true);
      break;
    case 'MULTIPLE_CHOICE':
      item = form.addMultipleChoiceItem();
      if (hasGoTo) branching.push({ item: item, spec: it });
      else item.setChoiceValues(labels);
      if (it.other_option) item.showOtherOption(true);
      break;
    case 'DROPDOWN':
      item = form.addListItem();
      if (hasGoTo) branching.push({ item: item, spec: it });
      else item.setChoiceValues(labels);
      if (it.other_option) WARNINGS_.push(it.id + ': 드롭다운은 \'기타\' 칸을 지원하지 않아 뺐어요.');
      break;
    case 'SHORT_ANSWER':
      item = form.addTextItem();
      break;
    case 'PARAGRAPH':
      item = form.addParagraphTextItem();
      break;
    case 'LINEAR_SCALE':
      item = form.addScaleItem()
        .setBounds(it.scale.min, it.scale.max)          // 아래 끝 0 또는 1, 위 끝 3~10
        .setLabels(fill_(it.scale.min_label || ''), fill_(it.scale.max_label || ''));
      break;
    default:
      throw new Error(it.id + ': 알 수 없는 문항 유형 ' + it.type);
  }

  item.setTitle(itemTitle_(it));
  if (it.description) item.setHelpText(fill_(it.description));
  item.setRequired(!!it.required);
  if (it.validation) applyValidation_(item, it);
  return item;
}

/** 문항 번호가 숫자(1, 2, … 또는 '1-1')면 "14. 제목"처럼 앞에 붙여요. Q10 보기가 '14번'을 가리키기 때문이에요. */
function itemTitle_(it) {
  const n = it.number;
  const numbered = typeof n === 'number' || /^[0-9]/.test(String(n || ''));
  return (numbered ? n + '. ' : '') + fill_(it.title);
}

// ─────────────────────────────────────────────────────────────────────
// 응답 확인(검증)
//   text  : 숫자 범위(number) · 정규식(regex) · 길이(length)
//   checkbox: 선택 개수
// ─────────────────────────────────────────────────────────────────────
function applyValidation_(item, it) {
  const v = it.validation;
  let b;

  if (v.type === 'checkbox') {
    if (it.type !== 'CHECKBOXES') throw new Error(it.id + ': 체크박스 검증은 체크박스 문항에만 쓸 수 있어요.');
    b = FormApp.createCheckboxValidation();
    if (v.rule === 'select_at_least') b.requireSelectAtLeast(v.value);
    else if (v.rule === 'select_at_most') b.requireSelectAtMost(v.value);
    else if (v.rule === 'select_exactly') b.requireSelectExactly(v.value);
    else throw new Error(it.id + ': 알 수 없는 체크박스 검증 ' + v.rule);
  } else {
    const isParagraph = it.type === 'PARAGRAPH';
    if (!isParagraph && it.type !== 'SHORT_ANSWER') throw new Error(it.id + ': 글자 검증은 단답형·장문형에만 쓸 수 있어요.');
    b = isParagraph ? FormApp.createParagraphTextValidation() : FormApp.createTextValidation();

    if (v.type === 'regex') {
      if (v.rule === 'matches') b.requireTextMatchesPattern(v.pattern);
      else if (v.rule === 'not_matches') b.requireTextDoesNotMatchPattern(v.pattern);
      else if (v.rule === 'contains') b.requireTextContainsPattern(v.pattern);
      else if (v.rule === 'not_contains') b.requireTextDoesNotContainPattern(v.pattern);
      else throw new Error(it.id + ': 알 수 없는 정규식 검증 ' + v.rule);
    } else if (v.type === 'length') {
      if (v.rule === 'min_char_count') b.requireTextLengthGreaterThanOrEqualTo(v.value);
      else if (v.rule === 'max_char_count') b.requireTextLengthLessThanOrEqualTo(v.value);
      else throw new Error(it.id + ': 알 수 없는 길이 검증 ' + v.rule);
    } else if (v.type === 'number') {
      if (isParagraph) throw new Error(it.id + ': 숫자 검증은 단답형에만 쓸 수 있어요.');
      // value: between/not_between이면 [최소, 최대], 그 밖에는 숫자 하나
      if (v.rule === 'is_number') b.requireNumber();
      else if (v.rule === 'whole_number') b.requireWholeNumber();
      else if (v.rule === 'between') b.requireNumberBetween(v.value[0], v.value[1]);
      else if (v.rule === 'not_between') b.requireNumberNotBetween(v.value[0], v.value[1]);
      else if (v.rule === 'greater_than') b.requireNumberGreaterThan(v.value);
      else if (v.rule === 'greater_than_or_equal') b.requireNumberGreaterThanOrEqualTo(v.value);
      else if (v.rule === 'less_than') b.requireNumberLessThan(v.value);
      else if (v.rule === 'less_than_or_equal') b.requireNumberLessThanOrEqualTo(v.value);
      else if (v.rule === 'equal_to') b.requireNumberEqualTo(v.value);
      else if (v.rule === 'not_equal_to') b.requireNumberNotEqualTo(v.value);
      else throw new Error(it.id + ': 알 수 없는 숫자 검증 ' + v.rule);
    } else {
      throw new Error(it.id + ': 알 수 없는 검증 유형 ' + v.type);
    }
  }

  if (v.error_text) b.setHelpText(fill_(v.error_text));
  item.setValidation(b.build());
}

// ─────────────────────────────────────────────────────────────────────
// 섹션 이동
// ─────────────────────────────────────────────────────────────────────
/** 'S3' → 그 섹션의 PageBreakItem, 'SUBMIT' → 제출, 첫 섹션 → 처음으로 */
function navTarget_(target, pages, firstSectionId) {
  if (target === 'SUBMIT') return FormApp.PageNavigationType.SUBMIT;
  if (target === 'CONTINUE') return FormApp.PageNavigationType.CONTINUE;
  if (target === 'RESTART' || target === firstSectionId) return FormApp.PageNavigationType.RESTART;
  const pb = pages[target];
  if (!pb) throw new Error('이동할 섹션을 찾지 못했어요: ' + target);
  return pb;
}

/**
 * 섹션 X가 끝난 뒤 어디로 갈지(after_section)는, Apps Script에서는 X 바로 다음 PageBreakItem에 setGoToPage로 넣어요.
 * (구글 폼 화면의 'X 섹션 이후 ○○(으)로 이동' 칸과 같은 설정)
 * 같은 섹션에 '답변 기준 이동' 문항이 있으면 그 문항의 이동이 우선해요.
 */
function applySectionNavigation_(form, sections, pages, firstSectionId) {
  sections.forEach(function (sec, i) {
    const target = sec.after_section;
    const next = sections[i + 1];
    if (!target || target.indexOf('branch_by_') === 0) return; // 분기 문항이 이동을 정함
    if (!next) {                                                // 마지막 섹션: 기본이 제출
      if (target !== 'SUBMIT') warnLastSectionNav_(target);
      return;
    }
    if (target === next.id) return;                            // 순서대로 다음 섹션 = 기본 동작
    pages[next.id].setGoToPage(navTarget_(target, pages, firstSectionId));
  });
}

function warnLastSectionNav_(target) {
  WARNINGS_.push('마지막 섹션 다음 이동(' + target + ')은 Apps Script로 정할 수 없어요. 폼 편집 화면에서 마지막 섹션 아래 \'섹션 이후\' 칸을 직접 바꿔 주세요.');
}

// ─────────────────────────────────────────────────────────────────────
// 보조 함수
// ─────────────────────────────────────────────────────────────────────
/** 자리표시자를 CONFIG 값으로 바꿔요. */
function fill_(text) {
  if (text === undefined || text === null) return '';
  let out = String(text);
  const map = placeholderMap_();
  Object.keys(map).forEach(function (k) { out = out.split(k).join(map[k]); });
  return out;
}

/** CONFIG 값 점검 — 막지는 않고 경고만 남겨요(추천 정원 형식이 틀리면 멈춤). */
function checkConfig_() {
  const q = CONFIG.REFERRAL_QUOTA;
  if (typeof q !== 'number' || q !== Math.floor(q) || q < 0 || q > 10) {
    throw new Error('CONFIG.REFERRAL_QUOTA는 0~10 사이 정수여야 해요. 지금 값: ' + q);
  }
  const labels = {
    KOKKOK_URL: '[[콕콕 체험 링크]]', SURVEY_DEADLINE: '[[설문 마감일]]', SEND_TIMING: '[[발송 시점]]',
    DISPOSAL_DEADLINE: '[[파기 기한]]', ANON_RETENTION: '[[익명 데이터 보관 기한]]',
  };
  Object.keys(labels).forEach(function (k) {
    const v = String(CONFIG[k] || '');
    if (!v.trim()) WARNINGS_.push('CONFIG.' + k + ' ' + labels[k] + ' 값이 비어 있어요.');
    else if (v.indexOf('○') >= 0) WARNINGS_.push('CONFIG.' + k + ' ' + labels[k] + ' 값이 아직 예시(○)예요: ' + v);
  });
  if (q === 10) {
    WARNINGS_.push('추천 정원이 기본값 10명이에요(직접 보낸 비컴공 0명 기준). 직접 보낸 비컴공 인원만큼 빼야 하면 \'기프티콘 받기\' 섹션 설명의 숫자를 고쳐 주세요.');
  }
}

/** 폼 문구에 [[...]]가 남아 있는지 점검해요. */
function checkLeftoverPlaceholders_(form) {
  const texts = [form.getTitle(), form.getDescription(), form.getConfirmationMessage()];
  form.getItems().forEach(function (it) { texts.push(it.getTitle(), it.getHelpText()); });
  const left = {};
  texts.forEach(function (t) {
    (String(t || '').match(/\[\[[^\]]+\]\]/g) || []).forEach(function (m) { left[m] = true; });
  });
  Object.keys(left).forEach(function (m) {
    WARNINGS_.push('폼 문구에 자리표시자 ' + m + '가 남아 있어요. CONFIG에 값을 추가하거나 폼에서 직접 고쳐 주세요.');
  });
}

/** 최근 구글 폼의 '게시' 단계 — FormApp에 setPublished가 있으면 게시까지 해요. */
function publish_(form) {
  if (typeof form.setPublished !== 'function') {
    WARNINGS_.push('게시 상태 확인 필요: 폼 편집 화면에서 [게시] 버튼이 보이면 눌러 주세요(응답자: 링크가 있는 모든 사용자).');
    return;
  }
  try {
    form.setPublished(true);
  } catch (e) {
    WARNINGS_.push('게시 상태 확인 필요: 자동 게시에 실패했어요(' + e.message + '). 폼 편집 화면에서 [게시]를 눌러 주세요.');
  }
}

/** 새 스프레드시트에 기본으로 생기는 빈 시트(시트1)를 지워요. 응답 탭만 남게. */
function removeEmptyDefaultSheet_(ssId) {
  try {
    SpreadsheetApp.flush();
    const ss = SpreadsheetApp.openById(ssId);
    const sheets = ss.getSheets();
    if (sheets.length < 2) return;
    sheets.forEach(function (sh) {
      if (!sh.getFormUrl() && sh.getLastRow() === 0 && ss.getSheets().length > 1) ss.deleteSheet(sh);
    });
  } catch (e) {
    // 지우지 못해도 응답 수집에는 지장 없어요.
  }
}

// ─────────────────────────────────────────────────────────────────────
// SPEC — form_spec.json(1.0)의 폼 설정·섹션·문항을 그대로 옮긴 것.
//   sections[].after_section: 섹션이 끝난 뒤 이동할 섹션('SUBMIT' = 제출, 'branch_by_…' = 분기 문항이 정함)
//   options[].go_to: 이 보기를 고르면 이동할 섹션
//   validation: regex(matches) · length(min_char_count) · checkbox(select_at_least) 등
// ─────────────────────────────────────────────────────────────────────
const SPEC = {
  "form": {
    "title": "콕콕 써 보고 답하는 설문 (5분)",
    "description": "콕콕은 자기소개나 고민을 한두 문장으로 말하면, 공모전·장학금·인턴·청년 지원사업 중 지원 자격이 되는 것만 골라 공고 원문 근거와 함께 보여 주는 AI 도우미예요. 2026 Be My Agent 공모전에 출품했고, 실제로 써 본 분들의 의견을 모으고 있어요.",
    "settings": {
      "collect_email_addresses": false,
      "limit_to_1_response": false,
      "allow_response_editing": false,
      "show_progress_bar": true,
      "shuffle_question_order": false,
      "show_link_to_submit_another_response": false,
      "is_quiz": false,
      "confirmation_message": "고마워요! 기프티콘은 [[발송 시점]] 안에 보낼게요. 응답은 공모전 기획서·영상에 숫자(통계)와 이름 없는 후기 인용으로만 쓰여요. 궁금한 점은 성권에게 카톡 주세요."
    },
    "spreadsheet_name": "콕콕 설문 응답 (원본 — 연락처 포함, 발송 후 파기)"
  },
  "sections": [
    {
      "id": "S1",
      "title": "시작 전에 읽어 주세요",
      "description": "■ 순서\n① 먼저 콕콕을 써 봐요 (3~5분): [[콕콕 체험 링크]]\n   자기소개나 고민을 한두 문장으로 보내면 돼요. 답이 오기까지 1분 정도 걸려요.\n   ▶ 이렇게 쓰면 가장 잘 알아들어요: \"○○대 ○○학과 ○학년(또는 휴학·졸업예정), ○○(시·군·구) 살아요, ○○살. ○○(장학금·인턴·공모전·지원사업) 찾아요.\"\n   ▶ 예시 1) \"조선대 컴퓨터공학과 3학년이고 광주 살아요. 23살이고 장학금이랑 인턴 찾아 줘.\"\n   ▶ 예시 2) \"부산대 경영학과 4학년 졸업예정, 부산 해운대 살아요, 25살. 공기업 체험형 인턴 있어요?\"\n   ▶ 예시 3) \"서울 사는 24살 휴학생인데 생활비가 빠듯해요. 지원받을 수 있는 거 있을까요?\"\n   보낸 문장은 아래 설문 첫 문항에 그대로 붙여 넣어 주세요.\n   학교·학년·나이·사는 지역 정도면 충분해요. 이름·전화번호·주민번호·성적 증명 같은 건 콕콕에 넣지 마세요.\n② 결과 화면을 열어 둔 채로 이 설문에 답해 주세요 (4~5분, 15문항).\n\n■ 보상\n설문을 끝까지 내면 메가커피 아메리카노(HOT) 기프티콘 1잔을 보내 드려요. 응답 내용과 상관없이 모두 드려요.\n좋게 말해 주지 않아도 돼요. 불편했던 점, 틀린 판정이 오히려 가장 도움이 돼요. 부정적인 후기도 빼지 않고 '개선 사례'로 써요.\n\n■ 응답은 이렇게 쓰여요\n- 2026 Be My Agent 공모전 기획서와 소개 영상에 숫자(통계)와 이름 없는 후기 인용으로 들어가요.\n- 응답은 구글 폼·구글 시트(구글 서버)에 저장되고, 학적·나이·학과·학교·지역 응답으로 콕콕 판정 엔진을 다시 돌려 같은 결과가 나오는지 대조하는 데 써요.\n- 학자금 지원구간·소득·성적처럼 민감한 정보는 묻지 않아요.\n\n■ 개인정보 수집·이용 안내\n- 설문 응답(필수): 학적, 지금 상황, 만 나이, 학과, 학교와 사는 곳(시·군·구), 콕콕 사용 경험 — 목적: 콕콕 실사용 평가·엔진 재현 대조 / 보관: 이름·연락처를 뗀 익명 상태로 [[익명 데이터 보관 기한]]까지\n- 기프티콘 발송 정보(마지막 섹션, 선택): 이름, (추천으로 온 경우) 휴대폰 번호와 추천인 이름 — 목적: 기프티콘 발송·중복 확인·추천 보상 확인 / 보관: 발송이 끝나면 바로, 늦어도 [[파기 기한]]까지 파기\n- 동의하지 않을 권리가 있어요. 동의하지 않으면 이 창을 닫으면 되고, 그 경우 아무것도 저장되지 않아요(대신 설문 참여와 기프티콘은 어려워요).\n- 수집·이용 책임: 이성권(콕콕 제작자, 조선대 컴퓨터공학과) — 문의는 카톡으로.",
      "after_section": "S2",
      "items": [
        {
          "id": "C1",
          "number": "동의",
          "title": "위 안내를 읽었고, 설문 응답의 수집·이용에 동의해요.",
          "type": "CHECKBOXES",
          "required": true,
          "validation": {
            "type": "checkbox",
            "rule": "select_at_least",
            "value": 1,
            "error_text": "동의해야 다음으로 넘어갈 수 있어요."
          },
          "options": [
            {
              "label": "동의해요"
            }
          ]
        }
      ]
    },
    {
      "id": "S2",
      "title": "나에 대해 ① 학적",
      "description": "콕콕 판정 엔진을 같은 조건으로 다시 돌려 보는 데 써요.",
      "after_section": "S3",
      "items": [
        {
          "id": "Q1",
          "number": 1,
          "title": "지금 학적은 어떻게 되나요?",
          "description": "4학년이라도 2027년 2월에 졸업할 예정이면 '졸업예정'을 골라 주세요.",
          "type": "DROPDOWN",
          "required": true,
          "options": [
            {
              "label": "재학 — 1학년",
              "go_to": "S3"
            },
            {
              "label": "재학 — 2학년",
              "go_to": "S3"
            },
            {
              "label": "재학 — 3학년",
              "go_to": "S3"
            },
            {
              "label": "재학 — 4학년 (2027년 2월 졸업 예정 아님)",
              "go_to": "S3"
            },
            {
              "label": "재학 — 5학년 이상",
              "go_to": "S3"
            },
            {
              "label": "휴학 — 일반휴학",
              "go_to": "S2B"
            },
            {
              "label": "휴학 — 군휴학",
              "go_to": "S2B"
            },
            {
              "label": "휴학 — 취업 준비 휴학",
              "go_to": "S2B"
            },
            {
              "label": "휴학 — 기타",
              "go_to": "S2B"
            },
            {
              "label": "수료·졸업유예",
              "go_to": "S3"
            },
            {
              "label": "졸업예정 (2027년 2월)",
              "go_to": "S3"
            },
            {
              "label": "졸업 — 2026년",
              "go_to": "S3"
            },
            {
              "label": "졸업 — 2025년",
              "go_to": "S3"
            },
            {
              "label": "졸업 — 2024년 이전",
              "go_to": "S3"
            }
          ]
        }
      ]
    },
    {
      "id": "S2B",
      "title": "휴학 중이라면",
      "after_section": "S3",
      "items": [
        {
          "id": "Q1-1",
          "number": "1-1",
          "title": "복학하면 몇 학년이 되나요?",
          "type": "MULTIPLE_CHOICE",
          "required": true,
          "options": [
            {
              "label": "1학년"
            },
            {
              "label": "2학년"
            },
            {
              "label": "3학년"
            },
            {
              "label": "4학년"
            },
            {
              "label": "5학년 이상"
            },
            {
              "label": "잘 모르겠어요"
            }
          ]
        }
      ]
    },
    {
      "id": "S3",
      "title": "나에 대해 ②",
      "after_section": "S4",
      "items": [
        {
          "id": "Q2",
          "number": 2,
          "title": "요즘 해당하는 상황을 모두 골라 주세요.",
          "type": "CHECKBOXES",
          "required": true,
          "other_option": true,
          "options": [
            {
              "label": "취업 준비 (공채·자소서·필기 등)"
            },
            {
              "label": "인턴·현장실습 찾는 중"
            },
            {
              "label": "장학금 찾는 중"
            },
            {
              "label": "공모전·대외활동 찾는 중"
            },
            {
              "label": "생활비·주거비 고민"
            },
            {
              "label": "자격증·어학 준비"
            },
            {
              "label": "창업에 관심"
            },
            {
              "label": "재직 중 (아르바이트 제외)"
            },
            {
              "label": "특별히 없음"
            }
          ]
        },
        {
          "id": "Q3",
          "number": 3,
          "title": "만 나이를 숫자로 적어 주세요.",
          "description": "2026년 12월 기준 만 나이예요. 올해 생일이 아직 안 지났으면 (2026 − 태어난 해 − 1).",
          "type": "SHORT_ANSWER",
          "required": true,
          "validation": {
            "type": "regex",
            "rule": "matches",
            "pattern": "^(1[5-9]|[2-4][0-9])$",
            "error_text": "숫자만 적어 주세요 (예: 24)."
          }
        },
        {
          "id": "Q4",
          "number": 4,
          "title": "학과(전공)는 무엇인가요?",
          "description": "복수전공이면 주전공을 먼저, 쉼표로 이어서 적어 주세요. 예) 컴퓨터공학과, 경영학과",
          "type": "SHORT_ANSWER",
          "required": true,
          "validation": {
            "type": "length",
            "rule": "min_char_count",
            "value": 2,
            "error_text": "학과 이름을 적어 주세요."
          }
        },
        {
          "id": "Q5",
          "number": 5,
          "title": "학교(캠퍼스)와 지금 사는 곳(시·군·구)을 / 로 나눠 적어 주세요.",
          "description": "예) 조선대 / 광주 동구,  고려대 세종캠퍼스 / 세종\n졸업했다면 졸업한 학교를 적어 주세요. 학교 소재지와 거주 지역 조건을 판정할 때 써요.",
          "type": "SHORT_ANSWER",
          "required": true,
          "validation": {
            "type": "regex",
            "rule": "matches",
            "pattern": "^[^/]{2,}/[^/]{2,}$",
            "error_text": "'학교 / 사는 곳'처럼 가운데에 / 를 하나 넣어 주세요. 예) 조선대 / 광주 동구"
          }
        }
      ]
    },
    {
      "id": "S4",
      "title": "콕콕을 쓰기 전, 평소에는",
      "description": "콕콕을 알기 전의 평소 모습을 떠올려 답해 주세요.",
      "after_section": "S5",
      "items": [
        {
          "id": "Q6",
          "number": 6,
          "title": "공모전·장학금·인턴·지원사업 공고를 찾고 자격 조건을 읽는 데 일주일에 보통 얼마나 쓰나요?",
          "type": "MULTIPLE_CHOICE",
          "required": true,
          "options": [
            {
              "label": "거의 찾아보지 않는다"
            },
            {
              "label": "30분 미만"
            },
            {
              "label": "30분 ~ 1시간"
            },
            {
              "label": "1 ~ 2시간"
            },
            {
              "label": "2 ~ 4시간"
            },
            {
              "label": "4시간 이상"
            }
          ]
        },
        {
          "id": "Q7",
          "number": 7,
          "title": "지난 1년 동안, 마감일이나 자격 조건을 늦게 알아서 지원하지 못한 공고가 있었나요?",
          "type": "MULTIPLE_CHOICE",
          "required": true,
          "options": [
            {
              "label": "없었다"
            },
            {
              "label": "1번"
            },
            {
              "label": "2~3번"
            },
            {
              "label": "4번 이상"
            },
            {
              "label": "잘 기억나지 않는다"
            }
          ]
        }
      ]
    },
    {
      "id": "S5",
      "title": "콕콕을 써 본 결과",
      "description": "콕콕 결과 화면을 다시 열어 두고 답해 주세요: [[콕콕 체험 링크]]\n판정은 충족(지원 가능) · 확인 필요 · 불충족 세 가지로 나와요.",
      "after_section": "S6",
      "items": [
        {
          "id": "Q7-9",
          "number": null,
          "title": "콕콕에 보낸 자기소개(첫 메시지)를 그대로 붙여 넣어 주세요.",
          "description": "같은 문장을 넣으면 같은 결과가 나오는 구조라, 이 문장으로 받은 결과를 다시 확인해 대조해요. 이름·전화번호는 지우고 붙여 넣어 주세요.",
          "type": "PARAGRAPH",
          "required": true
        },
        {
          "id": "Q8",
          "number": 8,
          "title": "콕콕이 맨 처음 보여 준 공고의 이름은 무엇이었나요?",
          "description": "정확하지 않아도 괜찮아요. 결과 화면을 다시 보고 적어도 돼요. 실제로 받은 결과로 엔진을 다시 돌려 대조하려고 물어요.\n예) ○○장학재단 장학생 선발, ○○시 청년인턴",
          "type": "SHORT_ANSWER",
          "required": true,
          "validation": {
            "type": "length",
            "rule": "min_char_count",
            "value": 2,
            "error_text": "공고 이름을 기억나는 만큼 적어 주세요."
          }
        },
        {
          "id": "Q9",
          "number": 9,
          "title": "콕콕이 '충족'(지원 가능)으로 보여 준 공고 중, 콕콕을 쓰기 전에는 몰랐던 공고는 몇 개였나요?",
          "type": "MULTIPLE_CHOICE",
          "required": true,
          "options": [
            {
              "label": "0개 (모두 이미 알던 공고였다)"
            },
            {
              "label": "1개"
            },
            {
              "label": "2개"
            },
            {
              "label": "3~4개"
            },
            {
              "label": "5개 이상"
            },
            {
              "label": "'충족' 공고가 하나도 없었다"
            }
          ]
        },
        {
          "id": "Q10",
          "number": 10,
          "title": "판정과, 판정 옆에 붙은 자격 원문 인용을 보고 어땠나요?",
          "description": "가장 가까운 것 하나를 골라 주세요. 판정이 원문과 다르거나 틀린 곳이 하나라도 있었다면 넷째 보기를 골라 주세요.",
          "type": "MULTIPLE_CHOICE",
          "required": true,
          "options": [
            {
              "label": "원문 인용과 대조해 봤고, 판정이 원문과 맞았다"
            },
            {
              "label": "원문 인용은 훑어봤고, 판정이 그럴듯해 보였다"
            },
            {
              "label": "원문 인용을 봐도 판정이 맞는지 판단하기 어려웠다"
            },
            {
              "label": "판정이 원문과 다르거나 틀린 곳이 있었다 (어디였는지 14번에 적어 주세요)"
            },
            {
              "label": "판정이나 원문 인용을 자세히 보지 않았다"
            }
          ]
        },
        {
          "id": "Q11",
          "number": 11,
          "title": "같은 내용으로 한 번 더 물어봤을 때 결과는 어땠나요?",
          "description": "여유가 되면 같은 자기소개를 한 번 더 보내 보고 답해 주세요. 해 보지 않았다면 마지막 보기를 골라 주세요.",
          "type": "MULTIPLE_CHOICE",
          "required": true,
          "options": [
            {
              "label": "추천 공고와 판정이 모두 같았다"
            },
            {
              "label": "문장 표현만 달랐고, 공고와 판정은 같았다"
            },
            {
              "label": "공고나 판정이 일부 달랐다"
            },
            {
              "label": "공고나 판정이 많이 달랐다"
            },
            {
              "label": "다시 물어보지 않았다"
            }
          ]
        },
        {
          "id": "Q12",
          "number": 12,
          "title": "콕콕이 보여 준 공고에 대해 지금은 어떤 상태인가요?",
          "description": "지원하거나 캘린더에 추가한 공고 기준으로 골라 주세요.",
          "type": "MULTIPLE_CHOICE",
          "required": true,
          "options": [
            {
              "label": "이미 지원했거나 캘린더에 추가했다"
            },
            {
              "label": "지원하거나 캘린더에 추가할 생각이다"
            },
            {
              "label": "아직 모르겠다"
            },
            {
              "label": "지원하거나 추가할 생각은 없다"
            }
          ]
        }
      ]
    },
    {
      "id": "S6",
      "title": "추천과 의견",
      "description": "여기 적은 글은 이름 없이 기획서·영상에 인용될 수 있어요. 좋은 말이 아니어도 그대로 써요.",
      "after_section": "S7",
      "items": [
        {
          "id": "Q13",
          "number": 13,
          "title": "비슷한 상황의 친구나 지인에게 콕콕을 추천할 가능성은 얼마나 되나요?",
          "type": "LINEAR_SCALE",
          "required": true,
          "scale": {
            "min": 0,
            "max": 10,
            "min_label": "전혀 추천하지 않을 것 같다",
            "max_label": "꼭 추천할 것 같다"
          }
        },
        {
          "id": "Q14",
          "number": 14,
          "title": "고쳤으면 하는 점이 있다면 적어 주세요.",
          "description": "틀린 판정, 헷갈린 설명, 없어서 아쉬운 공고, 느린 점 무엇이든 좋아요. 틀린 판정이었다면 공고 이름도 같이 적어 주세요.",
          "type": "PARAGRAPH",
          "required": false
        },
        {
          "id": "Q15",
          "number": 15,
          "title": "써 본 솔직한 후기를 한두 줄로 남겨 주세요.",
          "description": "좋았던 점, 별로였던 점 모두 괜찮아요.",
          "type": "PARAGRAPH",
          "required": true
        }
      ]
    },
    {
      "id": "S7",
      "title": "기프티콘 받기",
      "description": "■ 기프티콘 발송 정보 수집·이용 안내\n- 항목: 이름, (추천으로 온 경우) 휴대폰 번호와 추천인 이름\n- 목적: 기프티콘 발송, 중복 응답 확인, 추천 보상 확인\n- 보관: 발송이 끝나면 바로 파기(늦어도 [[파기 기한]]까지). 설문 분석에는 쓰지 않아요.\n- 동의하지 않아도 설문 응답은 그대로 반영되고, 이 경우 기프티콘은 보내지 못해요.\n\n■ 추천 보상\n컴퓨터 계열이 아닌 친구가 추천으로 와서 설문을 끝내면, 그 친구와 추천해 준 사람 모두에게 1잔씩 보내요. 선착순 [[추천 정원]]명까지예요(설문 제출 시각 순).",
      "after_section": "branch_by_G1",
      "items": [
        {
          "id": "G1",
          "number": "발송",
          "title": "이 설문을 어떻게 받았고, 기프티콘은 어떻게 받을까요?",
          "type": "MULTIPLE_CHOICE",
          "required": true,
          "options": [
            {
              "label": "성권에게 직접 받았어요 — 위 안내에 동의하고, 그 카톡으로 받을게요",
              "go_to": "S8"
            },
            {
              "label": "친구 추천으로 왔어요 — 위 안내에 동의하고, 휴대폰 번호로 받을게요",
              "go_to": "S9"
            },
            {
              "label": "기프티콘은 받지 않을게요 (발송 정보 입력 안 함)",
              "go_to": "SUBMIT"
            }
          ]
        }
      ]
    },
    {
      "id": "S8",
      "title": "받을 사람 이름",
      "description": "성권이 보낸 카톡으로 기프티콘을 보내요.",
      "after_section": "SUBMIT",
      "items": [
        {
          "id": "G2",
          "number": "발송",
          "title": "이름을 적어 주세요.",
          "description": "카톡 프로필 이름과 다르면 성권이 알아볼 수 있는 이름으로 적어 주세요.",
          "type": "SHORT_ANSWER",
          "required": true
        }
      ]
    },
    {
      "id": "S9",
      "title": "추천으로 온 경우",
      "description": "휴대폰 번호로 기프티콘을 보내요. 추천인 이름은 추천해 준 친구에게도 1잔을 보내는 데만 써요.",
      "after_section": "SUBMIT",
      "items": [
        {
          "id": "G3",
          "number": "발송",
          "title": "이름을 적어 주세요.",
          "type": "SHORT_ANSWER",
          "required": true
        },
        {
          "id": "G4",
          "number": "발송",
          "title": "기프티콘 받을 휴대폰 번호",
          "type": "SHORT_ANSWER",
          "required": true,
          "validation": {
            "type": "regex",
            "rule": "matches",
            "pattern": "^01[016789]-?[0-9]{3,4}-?[0-9]{4}$",
            "error_text": "010-1234-5678 형식으로 적어 주세요."
          }
        },
        {
          "id": "G5",
          "number": "발송",
          "title": "추천해 준 친구 이름",
          "description": "이 설문 링크를 전해 준 사람 이름이에요.",
          "type": "SHORT_ANSWER",
          "required": true
        }
      ]
    }
  ]
};

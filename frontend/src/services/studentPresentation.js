export const NOTICE_DURATION_MS = 60_000;

export function remainingNoticeTime(notice, now = Date.now()) {
  return Math.max(0, Math.min(NOTICE_DURATION_MS, notice.expiresAt - now));
}

export function readSubmissionNotice() {
  try {
    const notice = JSON.parse(sessionStorage.getItem("univoice-submission"));
    return notice?.id && Number.isFinite(notice.expiresAt) && remainingNoticeTime(notice) > 0 ? notice : null;
  } catch {
    return null;
  }
}

export function uniqueAnswers(complaint) {
  const answers = complaint.answers || complaint.responses || complaint.form_answers || [];
  const seen = new Set();
  const result = [];
  for (const item of Array.isArray(answers) ? answers : []) {
    const question = item.question || item.label || item.field_name || item.field_key || "Details";
    const answer = String(item.answer ?? item.value ?? item.response ?? "").trim();
    const key = `${question.trim().toLowerCase()}\n${answer}`;
    if (!answer || seen.has(key)) continue;
    seen.add(key);
    result.push({ question, answer });
  }
  if (!result.length) {
    const answer = complaint.description || complaint.details || complaint.complaint_description;
    if (answer) result.push({ question: "Tell us what happened", answer });
  }
  return result;
}

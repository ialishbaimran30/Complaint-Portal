import assert from "node:assert/strict";
import test from "node:test";
import { NOTICE_DURATION_MS, remainingNoticeTime, readSubmissionNotice, uniqueAnswers } from "../src/services/studentPresentation.js";

test("submission notice expires at its original deadline across refreshes", () => {
  const now = Date.now();
  const notice = { id: "UV-ACTUAL-ID", expiresAt: now + NOTICE_DURATION_MS };
  assert.equal(remainingNoticeTime(notice, now), 60_000);
  assert.equal(remainingNoticeTime(notice, now + 5_000), 55_000);
  assert.equal(remainingNoticeTime(notice, now + 59_999), 1);
  assert.equal(remainingNoticeTime(notice, now + 60_000), 0);
  assert.equal(remainingNoticeTime(notice, now + 120_000), 0);
});

test("reload restores only an unexpired notice with the actual ID", () => {
  let stored = JSON.stringify({ id: "UV-REAL-123", expiresAt: Date.now() + 30_000 });
  globalThis.sessionStorage = { getItem: () => stored };
  assert.equal(readSubmissionNotice().id, "UV-REAL-123");
  stored = JSON.stringify({ id: "UV-REAL-123", expiresAt: Date.now() - 1 });
  assert.equal(readSubmissionNotice(), null);
  stored = "broken JSON";
  assert.equal(readSubmissionNotice(), null);
  stored = JSON.stringify({ id: "UV-REAL-123", expiresAt: "invalid" });
  assert.equal(readSubmissionNotice(), null);
  delete globalThis.sessionStorage;
});

test("consolidated Q&A retains distinct old answers and removes exact duplicates", () => {
  const answers = uniqueAnswers({ description: "Repeated generated description", answers: [
    { field_key: "summary", question: "Original summary", answer: "Old subject" },
    { field_key: "details", question: "What happened?", answer: "Full narrative" },
    { question: "What happened?", answer: "Full narrative" },
    { question: "Location", answer: "Lab A" },
    { question: "Alternative location", answer: "Lab A" },
    { question: "Retired question", answer: "Legacy answer" },
  ] });
  assert.equal(answers.length, 5);
  assert.deepEqual(answers.map(item => item.answer), ["Old subject", "Full narrative", "Lab A", "Lab A", "Legacy answer"]);
  assert.deepEqual(uniqueAnswers({ description: "Legacy description only" }), [
    { question: "Tell us what happened", answer: "Legacy description only" },
  ]);
});

// Integration tests use jsdom and the real Vite-transformed React application.
import assert from "node:assert/strict";
import test, { after } from "node:test";
import { JSDOM } from "jsdom";
import { createServer } from "vite";
import { readFile } from "node:fs/promises";

const dom = new JSDOM("<div id='root'></div>", { url: "http://localhost:5174/dashboard" });
const theme = dom.window.document.createElement("style");
theme.textContent = (await Promise.all(["App.css", "components/staff/adminInbox.css", "components/staff/hodInbox.css", "pages/accounts/Account.css", "student.css", "uetTheme.css", "typography.css"].map(path =>
  readFile(new URL(`../src/${path}`, import.meta.url), "utf8")))).join("\n");
dom.window.document.head.append(theme);
for (const key of ["window", "document", "HTMLElement", "Event", "MouseEvent", "CustomEvent", "sessionStorage", "FormData"])
  globalThis[key] = dom.window[key];
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { act, createElement } = await import("react");
const { createRoot } = await import("react-dom/client");
const server = await createServer({ server: { middlewareMode: true }, appType: "custom" });
const { default: App } = await server.ssrLoadModule("/src/App.jsx");
let root;
let model;

function notificationSnapshot() {
  const items = model.events.filter(item => !model.dismissed.has(item.id))
    .map(item => ({ ...item, is_read: model.read.has(item.id) }));
  return { items, unread_count: items.filter(item => !item.is_read).length };
}
class TestWebSocket {
  constructor(url) {
    this.url = String(url);
    model.sockets.push(this);
    queueMicrotask(() => this.onopen?.());
  }
  close() { this.onclose?.({ code: 1000 }); }
  deliver(items) { this.onmessage?.({ data: JSON.stringify({ type: "notifications", items }) }); }
}
globalThis.WebSocket = TestWebSocket;

const copy = {
  brand: "UniVoice", logo: "U", home_label: "Back to home", title: "Welcome back",
  subtitle: "Log in", panel_title: "UniVoice", panel_description: "Student complaints",
  benefits: [{ id: 1, text: "Raise department concerns" }, { id: 2, text: "Follow responses and updates" }, { id: 3, text: "Review the outcome" }], account_labels: [], fields: [
    { name: "email", label: "University email", type: "email", placeholder: "2024ce71@student.uet.edu.pk" },
    { name: "password", label: "Password", type: "password" },
  ], submit_label: "Log in", busy_label: "Please wait", show_password_label: "Show password",
};
const json = (body, status = 200, headers = {}) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } }));
const adminCopy = { brand: "UniVoice", heading: "Complaints", search: "Search by title or tracking ID", logout: "Sign out", department: "Department", accept: "Accept", reject: "Reject", read_filter: "Read status", previous: "Previous", next: "Next", actions: "Actions", choose: "Choose", note: "Staff note" };
const hodCopy = { ...adminCopy, tracking: "Tracking ID", complaint: "Complaint", status: "Status", received: "Received", details: "Complaint details", back: "Complaints", case_info: "Case info", history: "Case history", progress: "Progress" };

function hodResponse(url) {
  const params = new URL(url).searchParams;
  const all = model.hodItems || [];
  const conditions = { all: () => true, review: item => !["in_progress", "resolved", "rejected"].includes(item.status),
    escalated: item => !!item.escalated_at && !["resolved", "rejected"].includes(item.status), resolved: item => item.status === "resolved" };
  const tab = params.get("tab") || "all", read = params.get("read") || "all", q = (params.get("q") || "").toLowerCase();
  const filtered = all.filter(item => conditions[tab](item) && (read === "all" || !!item.is_read === (read === "read")) &&
    (!q || item.title.toLowerCase().includes(q) || item.complaint_code.toLowerCase().includes(q)));
  const offset = filtered.length ? Math.min(Number(params.get("offset") || 0), Math.floor((filtered.length - 1) / 15) * 15) : 0;
  const labels = { all: "All Complaints", review: "Needs Review", escalated: "Escalated", resolved: "Resolved" };
  return { items: filtered.slice(offset, offset + 15), total: filtered.length, offset, limit: 15,
    tabs: Object.keys(conditions).map(id => ({ id, label: labels[id], count: all.filter(conditions[id]).length })) };
}
function adminResponse(url) {
  const params = new URL(url).searchParams;
  const q = (params.get("q") || "").toLowerCase();
  const tab = params.get("tab") || "all", read = params.get("read") || "all";
  const priority = params.get("priority") || "all";
  const visible = model.adminItems.filter(item => !item.hidden);
  const filtered = visible.filter(item => (!q || item.title.toLowerCase().includes(q) || item.complaint_code.toLowerCase().includes(q)) &&
    (tab === "all" || (tab === "escalated" ? item.escalated_at : item.status === tab)) && (read === "all" || item.is_read === (read === "read")) &&
    (priority === "all" || (item.priority || "standard") === priority));
  const offset = filtered.length ? Math.min(Number(params.get("offset") || 0), Math.floor((filtered.length - 1) / 15) * 15) : 0;
  return { routing_issues: model.routingIssues || [], copy: adminCopy, user: { email: "admin@example.com" }, items: filtered.slice(offset, offset + 15).map(item => ({ ...item,
    can_select: !["resolved", "rejected"].includes(item.status) && item.screening === "pending",
    can_screen: item.is_read && item.acknowledged && item.screening === "pending" })), total: filtered.length, limit: 15, offset,
    tabs: [{ id: "all", label: "All Complaints", count: visible.length }, ...["escalated", "resolved", "rejected"].map(id => ({ id, label: id, count: visible.filter(item => id === "escalated" ? item.escalated_at : item.status === id).length }))],
    read_filters: [{ id: "all", label: "All" }, { id: "read", label: "Read" }, { id: "unread", label: "Unread" }] };
}
function fixture() {
  return {
    loggedIn: true,
    profile: { id: 1, full_name: "", email: "2024ce71@student.uet.edu.pk", student_id: "2024ce71", department: "Computer Engineering", program: "Bachelors", profile_complete: false },
    complaints: [{ id: 71, complaint_code: "UV-ACTUAL-71", title: "Broken equipment", category: "Academic Concern", status: "submitted", can_delete: true, created_at: "2026-12-15T12:00:00Z" }],
    requests: [],
    confirmations: [],
    confirm: true,
    adminItems: [],
    events: [{ id: 1, complaint_id: 71, complaint_code: "UV-ACTUAL-71", title: "Broken equipment", message: "Your complaint has been submitted.", updated_at: "2026-12-15T12:00:00Z" }],
    read: new Set(), dismissed: new Set(), sockets: [],
  };
}

async function fetchFixture(url, options = {}) {
  const path = new URL(url).pathname;
  const method = options.method || "GET";
  model.requests.push({ path, url, method, body: options.body });
  if (path === "/api/auth/me") return model.loggedIn ? json({ user: { ...model.profile, role: model.role || "student", dashboard_path: model.role ? `/${model.role}` : "/dashboard" } }) : json({ detail: "Log in" }, 401);
  if (path.startsWith('/api/staff-account')) {
    if(path==='/api/staff-account' && model.staffMigrationMissing) return json({detail:'Account Settings is awaiting the staff account migration. Contact your administrator.'},503);
    model.staffAccount ||= {id:1,role:model.role || 'admin',username:'staff_user',email:'staff@example.com',email_verified:true,pending_email:null};
    if (path.endsWith('/forgot-password')) return json({message:'If this staff account has a verified registered email, we will attempt to send a password reset link there. Please check your inbox.'});
    if (path.endsWith('/reset-password')) {model.loggedIn=false;return json({message:'Password reset successfully.'});}
    if (path.endsWith('/verify-email')) return json({message:'Email verified successfully. Sign in with your registered email.'});
    if (model.staffAccountError) return json({detail:'Current password is incorrect.'},400);
    if (path.endsWith('/username')) {model.staffAccount.username=JSON.parse(options.body).username.toLowerCase();return json({message:'Username changed successfully.',account:model.staffAccount});}
    if (path.endsWith('/email')) {
      model.staffAccount.pending_email=JSON.parse(options.body).email;
      return json({message:'Verification email sent. Check your inbox and spam folder.',account:model.staffAccount,
        delivery:model.mailError?{status:'failed',message:'The email could not be sent. Your current email remains active.'}:{status:'accepted'}});
    }
    return json({account:model.staffAccount});
  }
  if (path === "/api/assistant/config") return json({ enabled: model.assistantEnabled !== false, role: model.role || "student", quick_actions: [
    { en: "How do I file a complaint?", ur: "Main complaint kaise file karun?" },
    { en: model.role ? "Check complaint status" : "Check my latest complaint status", ur: "Meri latest complaint ka status batao" },
  ] });
  if (path === "/api/assistant/ask") {
    if (model.assistantError) return json({ detail: "Assistant unavailable. Retry your request." }, 503);
    if (model.deferAssistant) return new Promise(resolve => { model.assistantResolve = resolve; });
    const body = JSON.parse(options.body);
    const tracking = /status|latest/.test(body.message);
    return json({ answer: tracking ? "Tracking ID: UV-ACTUAL-71\nCurrent status: Submitted\nNo email tracking update is available." :
      body.language === "ur" ? "1. Dashboard kholen.\n2. File a complaint chunen." : "1. Open Dashboard.\n2. Choose File a complaint.",
      source: tracking ? "database" : "builtin", links: [{ label: tracking ? "Full complaint details" : "File a Complaint", path: tracking ? "/complaint/71" : "/file-complaint" }] });
  }
  if (path === "/api/welcome") return json({ brand: { name: "UniVoice" }, navigation: [],
    hero: { heading: "Welcome to UniVoice", actions: [] }, preview: { steps: [] }, process: { steps: [] }, categories: { items: [] }, footer: {} });
  if (path === "/api/admin-inbox/complaints") {
    const q = new URL(url).searchParams.get("q");
    if (model.deferredQueries?.has(q)) return new Promise(resolve => model.deferredQueries.set(q, resolve));
    return json(adminResponse(url));
  }
  if (path === "/api/admin-inbox/screening") {
    if (model.failRejection) return json({ detail: "Rejection failed. Retry." }, 503);
    const body = JSON.parse(options.body);
    model.adminItems.filter(item => body.complaint_ids.includes(item.id)).forEach(item => { item.status = body.action === "reject" ? "rejected" : item.status; item.screening = body.action === "reject" ? "screened_out" : "eligible"; });
    return json({ message: "Screening saved." });
  }
  if (path.startsWith("/api/admin-inbox/complaints/")) {
    const id = Number(path.split("/")[4]);
    const item = model.adminItems.find(item => item.id === id);
    if (path.endsWith("/dashboard-removal")) {
      item.hidden = true;
      return json({ message: "Complaint removed from dashboard." });
    }
    if (method === "POST") {
      const body = JSON.parse(options.body);
      if (body.action === "reject" && model.failRejection) return json({ detail: "Rejection failed. Retry." }, 503);
      if (body.action === "acknowledge") item.acknowledged = true;
      if (body.action === "approve") { item.screening = "eligible"; item.accepted_at = "2026-12-17T12:00:00Z"; }
      if (body.action === "reject") { item.status = "rejected"; item.screening = "screened_out"; item.reason = body.note; }
      return json({ message: "Complaint updated." });
    }
    item.is_read = true;
    (model.routingIssues || []).filter(issue => issue.complaint_id === id).forEach(issue => { issue.is_read = true; });
    const actions = item.screening === "pending" ? [
      ...(!item.acknowledged ? [{ action: "acknowledge", label: "Acknowledge complaint" }] : []),
      { action: "approve", label: "Accept", enabled: !!item.acknowledged }, { action: "reject", label: "Reject", note_required: true, enabled: !!item.acknowledged },
    ] : [];
    if (item.status !== "rejected") actions.push({ action: "escalate", label: "Escalate", enabled: !!model.escalationDue && !model.escalationBlocker, blocked_reason: model.escalationBlocker });
    if (model.legacyStatusAction) actions.push({ action: "status", label: "Update Status", value_field: { label: "New status", options: [] }, note_required: true });
    if (model.legacyAssignAction) actions.push({ action: "assign", label: "Assign Department", value_field: { label: "Department", options: [] } });
    return json({ ...item, copy: adminCopy, user: { email: "admin@example.com" }, actions, available_actions: actions,
      staff_history: [], answers: [], attachments: [], progress: [], position: null, is_read: true,
      escalation_available_at: item.accepted_at ? "2026-12-18T12:00:00Z" : null,
      action_url: `/api/admin-inbox/complaints/${id}/actions` });
  }
  if (path === "/api/hod-inbox/workspace") return json({ copy: hodCopy, email: "hod@example.com" });
  if (path === "/api/hod-inbox/complaints") {
    const q = new URL(url).searchParams.get("q");
    if (model.deferredHodQueries?.has(q)) return new Promise(resolve => model.deferredHodQueries.set(q, resolve));
    return json(hodResponse(url));
  }
  if (path.startsWith("/api/hod-inbox/complaints/")) {
    if (path.endsWith("/priority-review")) {
      const item = model.hodItems.find(item => item.id === Number(path.split("/")[4]));
      const body = JSON.parse(options.body);
      if (model.priorityError) return json({ detail: "Review temporarily unavailable" }, 503);
      item.effective_priority = body.priority;
      item.priority_review_status = "overridden";
      item.priority_review = { audit: [{ id: 1, previous_priority: item.priority_level, new_priority: body.priority, reason: body.reason, reviewed_at: new Date().toISOString() }] };
      return json(item);
    }
    const item = model.hodItems.find(item => item.id === Number(path.split("/").at(-1)));
    item.is_read = true;
    return json({ ...item, answers: [], progress: [], attachments: [], staff_history: [],
      available_actions: item.screening === "eligible" && !["resolved", "rejected"].includes(item.status) ? [
        { action: "in_progress", label: "Mark In Progress", enabled: item.status !== "in_progress" },
        { action: "resolve", label: "Resolve Complaint", enabled: true },
      ] : [],
      action_url: `/api/staff/complaints/${item.id}/actions` });
  }
  if (path.startsWith("/api/staff/complaints/") && method === "POST") {
    const item = model.hodItems.find(item => item.id === Number(path.split("/")[4]));
    const body = JSON.parse(options.body);
    item.status = body.action === "resolve" ? "resolved" : "in_progress";
    item.status_label = body.action === "resolve" ? "Resolved" : "In progress";
    return json({ message: "Complaint updated." });
  }
  if (path === "/api/hod-inbox/alerts") return json([]);
  if (path.startsWith("/api/auth/page/")) {
    const signup = path.endsWith("signup");
    return json({ ...copy, title: signup ? "Create your account" : copy.title, submit_label: signup ? "Create account" : "Log in",
      switch_text: signup ? "Already have an account?" : "Need an account?", switch_label: signup ? "Log in" : "Sign up", switch_path: signup ? "/login" : "/signup",
      fields: signup ? [...copy.fields, { name: "confirm_password", label: "Confirm password", type: "password" }] : copy.fields });
  }
  if (path === "/api/auth/login") { model.loggedIn = true; return json({ user: { dashboard_path: "/dashboard" } }); }
  if (path === "/api/auth/signup") return json({ message: "Account created successfully. Click Log in to access your account." });
  if (path === "/api/auth/logout") { model.loggedIn = false; return json({ message: "Logged out" }); }
  if (path.startsWith('/api/student-recovery/')) {
    if (model.recoveryError) return json({ detail: 'This link is invalid or expired. Request a new link.' }, 400);
    if (path.endsWith('/forgot-password')) return json({ message: 'If this Student account has a verified backup email, a password reset link will be sent there. Please check your inbox.' });
    if (path.endsWith('/reset-password')) { model.loggedIn = false; return json({ message: 'Password reset successfully.' }); }
    if (path.endsWith('/verify-backup')) {
      model.profile.verified_backup_email = model.profile.pending_backup_email || 'backup@example.com';
      model.profile.pending_backup_email = null; model.profile.backup_email_verified = true;
      model.profile.profile_complete = !!model.profile.full_name;
      return json({ message: 'Backup email verified. Return to Edit Profile or your dashboard.' });
    }
    if (model.providerRetryAfter) return json({ detail: 'Email provider is temporarily rate limited. Please retry.' },503,{'Retry-After':String(model.providerRetryAfter)});
    if (model.resend429) return json({ detail: 'Please wait before requesting another verification email.' },429,{'Retry-After':'30'});
    if (model.mailError) return json({ detail: 'Your backup email is saved, but the verification email could not be sent. Please retry using Resend verification email after 60 seconds.' },503);
    return json({ message: 'Verification email sent. Check your inbox and spam folder.', verification_delivery: { status: 'accepted', retry_after:model.mailRetryAfter } });
  }
  if (path === "/api/student/notifications") return json(notificationSnapshot());
  if (path.startsWith("/api/student/notifications/")) {
    const id = Number(path.split("/").at(-1));
    model.read.add(id);
    if (JSON.parse(options.body).action === "dismiss") model.dismissed.add(id);
    return json(notificationSnapshot());
  }
  if (path === "/api/account/profile/setup") {
    if (model.saveError) return json({ detail: "Profile could not be saved." }, 422);
    model.profile = { ...model.profile, full_name: options.body.get("full_name"), phone_number: options.body.get("phone_number"), profile_complete: !model.profile.backup_email_required || !!model.profile.backup_email_verified,
      pending_backup_email: options.body.get('backup_email') || model.profile.pending_backup_email,
      photo_url: options.body.get("photo") ? "/api/account/profile/photo?v=test" : model.profile.photo_url };
      return json({ profile: model.profile, verification_delivery: model.mailError
        ? { status: 'failed', retry_after:model.mailRetryAfter, message: 'Your backup email is saved, but the verification email could not be sent. Please retry using Resend verification email after 60 seconds.' }
        : { status: 'accepted', retry_after:model.mailRetryAfter, message: 'Verification email sent. Check your inbox and spam folder.' } });
  }
  if (path === "/api/account/profile") {
    if (method === "PATCH") {
      model.profile = { ...model.profile, ...JSON.parse(options.body), profile_complete: true };
    }
    return json({ profile: model.profile });
  }
  if (path === "/api/guided/dashboard") return json({ statistics: { total: model.complaints.length, in_progress: 2, resolved: 3 }, action_required: [], latest_updates: model.preview || model.complaints.flatMap(item => [
    { id: 1, complaint_id: item.id, complaint_code: item.complaint_code, title: item.title, message: "Your complaint has been submitted.", updated_at: item.created_at },
    { id: 2, complaint_id: item.id, complaint_code: item.complaint_code, title: item.title, message: "Your complaint was accepted for department assignment.", updated_at: item.created_at },
  ]) });
  if (path === "/api/guided/updates") {
    const offset = Number(new URL(url).searchParams.get("offset") || 0);
    const limit = Number(new URL(url).searchParams.get("limit") || 20);
    return json({ updates: model.events.slice(offset, offset + limit), total: model.events.length, offset, limit });
  }
  if (path === "/api/guided/complaints") return json(model.complaints);
  if (path === "/api/guided/types") return json(model.types || [{ id: 1, code: "academic", name: "Academic Concern", description: "Courses and teaching" }]);
  if (path.endsWith("/questions")) return json({ questions: [
    { id: 1, field_key: "matter", label: "What is your concern related to?", input_type: "select", required: true, options: ["Teaching", "Grading"] },
    { id: 2, field_key: "details", label: "Tell us what happened", input_type: "textarea", required: true },
  ] });
  if (path === "/api/guided/submit") return json({ complaint: { id: 99, complaint_code: "UV-NEW-99" } }, 201);
  if (path.startsWith("/api/guided/complaints/")) {
    const id = Number(path.split("/").at(-1));
    if (method === "DELETE") {
      model.complaints = model.complaints.filter(item => item.id !== id);
      return json({ message: "Complaint permanently deleted." });
    }
    const record = model.complaints.find(item => item.id === id);
    return json({ ...record, description: record.description || "Generated duplicate", answers: record.answers || [
      { question: "Original summary", field_key: "summary", answer: "Old subject" },
      { question: "Tell us what happened", field_key: "details", answer: "The equipment failed." },
      { question: "Retired question", field_key: "retired", answer: "Preserved old answer" },
    ], updates: [], attachments: [] });
  }
  throw Error(`Unhandled test request: ${method} ${path}`);
}

async function mount(path = "/dashboard", overrides = {}) {
  model = fixture();
  Object.assign(model, overrides);
  globalThis.fetch = fetchFixture;
  window.confirm = message => { model.confirmations.push(message); return model.confirm; };
  if (!overrides.keepSession) sessionStorage.clear();
  window.history.replaceState({}, "", path);
  root = createRoot(document.getElementById("root"));
  await act(async () => root.render(createElement(App)));
}
async function unmount() { await act(async () => root.unmount()); }
const text = () => document.body.textContent;
function findButton(label) {
  return [...document.querySelectorAll("button")].find(item => item.textContent.trim() === label || item.getAttribute("aria-label") === label);
}
async function click(element) {
  assert.ok(element, "Expected UI control to be present");
  await act(async () => element.click());
}
async function fill(element, value) {
  assert.ok(element);
  await act(async () => {
    const prototype = element.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : element.tagName === "SELECT" ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(prototype, "value").set.call(element, value);
    element.dispatchEvent(new window.Event(element.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
}

test("Ask UniVoice is shared by signed-in portals, supports Roman Urdu and safe tracking links", async () => {
  for (const [path, role] of [["/dashboard", null], ["/admin", "admin"], ["/hod", "hod"]]) {
    await mount(path, { role });
    await click(document.querySelector('button[aria-label="Ask UniVoice"]'));
    const panel = document.getElementById("ask-univoice-panel");
    assert.equal(panel.getAttribute("role"), "dialog");
    assert.equal(document.activeElement.name, "assistant_question");
    await fill(panel.querySelector("select"), "ur");
    await fill(panel.querySelector("textarea"), "Main complaint kaise file karun?");
    await click(panel.querySelector('button[type="submit"]'));
    assert.match(panel.textContent, /Dashboard kholen/);
    const request = model.requests.find(item => item.path === "/api/assistant/ask");
    assert.deepEqual(Object.keys(JSON.parse(request.body)).sort(), ["language", "message"]);
    await act(async () => panel.dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    assert.equal(document.getElementById("ask-univoice-panel"), null);
    assert.equal(document.activeElement.getAttribute("aria-label"), "Ask UniVoice");
    await unmount();
  }
  await mount("/dashboard");
  await click(document.querySelector('button[aria-label="Ask UniVoice"]'));
  await click([...document.querySelectorAll(".ask-quick button")].find(button => button.textContent === "Check my latest complaint status"));
  assert.match(document.querySelector(".ask-log").textContent, /Database lookup/);
  assert.match(document.querySelector(".ask-log").textContent, /No email tracking update is available/);
  await click(document.querySelector('.ask-log a[href="/complaint/71"]'));
  assert.equal(window.location.pathname, "/complaint/71");
  assert.equal(document.getElementById("ask-univoice-panel"), null);
  await unmount();
});

test("Ask UniVoice handles errors, cancellation, disabled configuration and guest pages", async () => {
  await mount("/dashboard", { assistantError: true });
  await click(document.querySelector('button[aria-label="Ask UniVoice"]'));
  await fill(document.querySelector('[name="assistant_question"]'), "How do I file a complaint?");
  await click(document.querySelector('.ask-panel button[type="submit"]'));
  assert.match(document.querySelector(".ask-error").textContent, /Assistant unavailable/);
  assert.equal(document.querySelector('[name="assistant_question"]').value, "How do I file a complaint?");
  model.assistantError = false;
  model.deferAssistant = true;
  await click(document.querySelector('.ask-panel button[type="submit"]'));
  assert.match(document.querySelector(".ask-log").textContent, /Finding your answer/);
  await click(document.querySelector('button[aria-label="Close Ask UniVoice"]'));
  await act(async () => model.assistantResolve(new Response(JSON.stringify({ answer: "Ignored cancelled response", links: [] }), { headers: { "Content-Type": "application/json" } })));
  assert.doesNotMatch(text(), /Ignored cancelled response/);
  await unmount();
  await mount("/dashboard", { assistantEnabled: false });
  assert.equal(document.querySelector('button[aria-label="Ask UniVoice"]'), null);
  await unmount();
  await mount("/login", { loggedIn: false });
  assert.equal(document.querySelector('button[aria-label="Ask UniVoice"]'), null);
  await unmount();
});

test("sidebar uses one persistent toggle and profile completion survives remount", async () => {
  await mount();
  assert.equal(document.querySelectorAll(".student-menu-toggle").length, 1);
  assert.equal(document.querySelector(".student-header .student-menu-toggle"), null);
  assert.ok(document.querySelector(".student-sidebar-control .student-menu-toggle"));
  assert.ok(document.querySelector(".profile-required-dot"));
  assert.ok(document.querySelector("#student-sidebar .student-logout"));
  assert.doesNotMatch(text(), /Student Workspace|Active complaints|without the clutter/i);
  assert.match(text(), /accepted for department assignment/);
  await click(findButton("Close sidebar"));
  assert.equal(document.querySelector("#student-sidebar").hidden, true);
  await click(findButton("Open sidebar"));
  await click(document.querySelector('a[href="/account"]'));
  assert.match(text(), /← Dashboard/);
  assert.equal([...document.querySelectorAll("button")].filter(item => /Edit Profile/.test(item.textContent)).length, 1);
  assert.doesNotMatch(text(), /Account Settings|Login Activity|registered student account information/);
  await click([...document.querySelectorAll("button")].find(item => /Edit Profile/.test(item.textContent)));
  await fill(document.getElementById("full-name"), "Updated Student");
  await click(document.querySelector('button[type="submit"]'));
  assert.match(text(), /Changes saved successfully/);
  assert.equal(document.querySelector(".profile-required-dot"), null);
  const saved = model;
  await unmount();
  window.history.replaceState({}, "", "/dashboard");
  model = saved;
  root = createRoot(document.getElementById("root"));
  await act(async () => root.render(createElement(App)));
  assert.equal(document.querySelector(".profile-required-dot"), null);
  await unmount();
});

test("signup and login show the student email example and navigate to the student dashboard", async () => {
  await mount("/signup", { loggedIn: false });
  assert.equal(document.querySelector('input[name="email"]').placeholder, "2024ce71@student.uet.edu.pk");
  await fill(document.querySelector('input[name="email"]'), "2024ce71@student.uet.edu.pk");
  await fill(document.querySelector('input[name="password"]'), "UniVoiceTest123!");
  await fill(document.querySelector('input[name="confirm_password"]'), "UniVoiceTest123!");
  await click(findButton("Create account"));
  assert.match(text(), /Account created successfully/);
  const signup = model.requests.find(item => item.path === "/api/auth/signup");
  assert.equal(JSON.parse(signup.body).email, "2024ce71@student.uet.edu.pk");
  await click(document.querySelector('a[href="/login"]'));
  assert.equal(document.querySelector('input[name="email"]').placeholder, "2024ce71@student.uet.edu.pk");
  await fill(document.querySelector('input[name="email"]'), "2024ce71@student.uet.edu.pk");
  await fill(document.querySelector('input[name="password"]'), "UniVoiceTest123!");
  await click(findButton("Log in"));
  assert.match(text(), /What needs attention/);
  await click(findButton("Sign out"));
  assert.equal(window.location.pathname, "/login");
  await unmount();
});

test("details retain legacy Q&A; deletion confirms, cancels, and refreshes list counts", async () => {
  await mount("/my-complaints");
  await click([...document.querySelectorAll("button")].find(item => /View Details/.test(item.textContent)));
  assert.match(text(), /Original summary/);
  assert.match(text(), /Preserved old answer/);
  assert.equal((text().match(/The equipment failed\./g) || []).length, 1);
  assert.doesNotMatch(text(), /Complaint Description|Submitted Information|Generated duplicate/);
  await click([...document.querySelectorAll("button")].find(item => /My Complaints/.test(item.textContent)));
  model.confirm = false;
  await click(findButton("Delete"));
  assert.equal(model.requests.filter(item => item.method === "DELETE").length, 0);
  model.confirm = true;
  await click(findButton("Delete"));
  assert.equal(model.confirmations.length, 2);
  assert.equal(model.requests.filter(item => item.method === "DELETE").length, 1);
  assert.match(text(), /0 of 0 complaints/);
  assert.equal(document.querySelector("tbody tr"), null);
  await unmount();
});

test("submission shows actual ID and expires after 60 seconds despite dashboard polls", async (t) => {
  await mount("/file-complaint");
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  await click(document.querySelector(".guided-type-button"));
  assert.equal(document.querySelector('input[maxlength="200"]'), null);
  await fill(document.querySelector("select"), "Teaching");
  await fill(document.querySelector("textarea"), "The equipment failed during the lesson.");
  await click(document.querySelector('button[type="submit"]'));
  assert.match(text(), /Complaint UV-NEW-99 submitted successfully\. Your dashboard is being updated\./);
  const initialDeadline = JSON.parse(sessionStorage.getItem("univoice-submission")).expiresAt;
  for (let i = 0; i < 6; i++) await act(async () => t.mock.timers.tick(5000));
  await unmount();
  root = createRoot(document.getElementById("root"));
  await act(async () => root.render(createElement(App)));
  for (let i = 0; i < 5; i++) await act(async () => t.mock.timers.tick(5000));
  assert.match(text(), /Complaint UV-NEW-99 submitted successfully/);
  assert.equal(JSON.parse(sessionStorage.getItem("univoice-submission")).expiresAt, initialDeadline);
  assert.ok(model.requests.filter(item => item.path === "/api/guided/dashboard").length > 5);
  await act(async () => t.mock.timers.tick(5000));
  assert.doesNotMatch(text(), /submitted successfully/);
  assert.equal(sessionStorage.getItem("univoice-submission"), null);
  await unmount();
  t.mock.timers.reset();
});

after(async () => { await server.close(); dom.window.close(); });

const eventsFor = count => Array.from({ length: count }, (_, index) => ({ id: count - index, complaint_id: 71,
  title: `Event ${count - index}`, message: "Public update", updated_at: "2026-12-17T12:00:00Z" }));
const complaintsFor = (count, status, start = 1) => Array.from({ length: count }, (_, index) => ({
  id: start + index, complaint_code: `UV-${start + index}`, title: `Concern ${start + index}`, status,
  can_delete: true, created_at: "2026-12-17T12:00:00Z",
}));

test("complaint Back returns to Dashboard, My Complaints, Updates, and the direct-visit fallback", async () => {
  await mount("/dashboard");
  await click(document.querySelector('.student-updates a[href="/complaint/71"]'));
  assert.match(document.querySelector(".complaint-back-button").textContent, /Dashboard/);
  await click(document.querySelector(".complaint-back-button"));
  assert.equal(window.location.pathname, "/dashboard");
  await unmount();

  await mount("/my-complaints?tab=submitted&page=2", { complaints: complaintsFor(11, "submitted") });
  await click(document.querySelector(".complaint-view-button"));
  await click(document.querySelector(".complaint-back-button"));
  assert.equal(window.location.pathname + window.location.search, "/my-complaints?tab=submitted&page=2");
  assert.match(text(), /11–11 of 11 complaints/);
  await unmount();

  await mount("/updates?page=2", { events: eventsFor(19) });
  await click(document.querySelector(".student-update-history li a"));
  assert.match(document.querySelector(".complaint-back-button").textContent, /Updates/);
  await click(document.querySelector(".complaint-back-button"));
  assert.equal(window.location.pathname + window.location.search, "/updates?page=2");
  assert.match(text(), /16–19 of 19/);
  await unmount();

  await mount("/complaint/71");
  await click(document.querySelector(".complaint-back-button"));
  assert.equal(window.location.pathname, "/my-complaints");
  await unmount();
});

test("Updates has 15 rows per page, correct ranges and boundary buttons", async () => {
  await mount("/updates", { events: eventsFor(19) });
  assert.equal(document.querySelectorAll(".student-update-history li").length, 15);
  assert.match(text(), /1–15 of 19/);
  assert.equal(findButton("Previous").disabled, true);
  assert.equal(findButton("Next").disabled, false);
  await click(findButton("Next"));
  assert.equal(document.querySelectorAll(".student-update-history li").length, 4);
  assert.match(text(), /16–19 of 19/);
  assert.equal(findButton("Next").disabled, true);
  await click(findButton("Previous"));
  assert.match(text(), /1–15 of 19/);
  await unmount();
  await mount("/updates", { events: [] });
  assert.match(text(), /0 of 0/);
  assert.equal(findButton("Previous").disabled, true);
  assert.equal(findButton("Next").disabled, true);
  await unmount();
  await mount("/updates", { events: eventsFor(15) });
  assert.match(text(), /1–15 of 15/);
  assert.equal(findButton("Next").disabled, true);
  await unmount();
});

test("My Complaints filters before pagination and clamps the last page after deletion", async () => {
  const complaints = [...complaintsFor(21, "submitted"), ...complaintsFor(12, "in_progress", 22), ...complaintsFor(11, "resolved", 34)];
  await mount("/my-complaints", { complaints });
  assert.equal(document.querySelectorAll("tbody tr").length, 10);
  assert.match(text(), /1–10 of 44 complaints/);
  await click(findButton("Next"));
  assert.match(text(), /11–20 of 44 complaints/);
  await click([...document.querySelectorAll(".complaint-filter")].find(button => button.textContent.startsWith("Pending")));
  assert.match(text(), /1–10 of 21 complaints/);
  await click(findButton("Next"));
  await click(findButton("Next"));
  assert.match(text(), /21–21 of 21 complaints/);
  await click(findButton("Delete"));
  assert.match(text(), /11–20 of 20 complaints/);
  assert.equal(findButton("Next").disabled, true);
  assert.equal(document.querySelectorAll("tbody tr").length, 10);
  await click([...document.querySelectorAll(".complaint-filter")].find(button => button.textContent.startsWith("In Progress")));
  assert.match(text(), /1–10 of 12 complaints/);
  await click(findButton("Next"));
  assert.match(text(), /11–12 of 12 complaints/);
  await fill(document.querySelector('input[type="search"]'), "Concern 22");
  assert.match(text(), /1–1 of 1 complaints/);
  assert.equal(new URLSearchParams(window.location.search).has("page"), false);
  await fill(document.querySelector('input[type="search"]'), "");
  await click([...document.querySelectorAll(".complaint-filter")].find(button => button.textContent.startsWith("Resolved")));
  assert.match(text(), /1–10 of 11 complaints/);
  await click(findButton("Next"));
  assert.match(text(), /11–11 of 11 complaints/);
  await unmount();
});

test("profile success toast survives navigation and failed saves keep error feedback", async () => {
  await mount("/account/edit");
  await fill(document.getElementById("full-name"), "Saved Student");
  await click(document.querySelector('button[type="submit"]'));
  assert.equal(document.querySelector(".student-toast span").textContent, "Changes saved successfully");
  await click(document.querySelector('a[href="/account"]'));
  assert.match(document.querySelector(".student-toast").textContent, /Changes saved successfully/);
  await click(findButton("Dismiss success message"));
  assert.equal(document.querySelector(".student-toast"), null);
  await unmount();
  await mount("/account/edit", { saveError: true });
  await fill(document.getElementById("full-name"), "Failed Student");
  await click(document.querySelector('button[type="submit"]'));
  assert.match(text(), /Profile could not be saved/);
  assert.equal(document.querySelector(".student-toast"), null);
  await unmount();
});

test("Welcome, Admin and HOD reuse the UET logo and palette; Admin keeps only requested filters", async () => {
  for (const [path, role, selector] of [["/", null, ".wp-page"], ["/admin?tab=pending&department=Old", "admin", ".uvi"], ["/hod", "hod", ".uvi"]]) {
    await mount(path, { role });
    const page = document.querySelector(selector);
    assert.ok(page);
    assert.ok(page.querySelector('img.uet-logo[alt*="Lahore"]'));
    const styles = window.getComputedStyle(page);
    assert.equal(styles.getPropertyValue(selector === ".wp-page" ? "--primary" : "--uvi-brand").trim(), "#123b63");
    if (role === "admin") {
      assert.equal(document.querySelectorAll(".uvi-tabs button").length, 4);
      assert.doesNotMatch(text(), /Needs screening/);
      assert.equal(document.querySelector('select[name="department"]'), null);
      assert.ok(document.querySelector('input[name="q"]'));
      assert.match(text(), /Unread/);
      const request = model.requests.find(item => item.path === "/api/admin-inbox/complaints");
      assert.equal(new URL(request.url).searchParams.has("department"), false);
      assert.equal(new URL(request.url).searchParams.has("tab"), false);
    }
    if (role === "hod") {
      assert.equal(document.querySelector('select[name="department"]'), null);
      assert.ok(document.querySelector('input[name="q"]'));
      assert.ok(document.querySelector('button[title="Sign out"]'));
    }
    await unmount();
  }
});

const adminRow = (id, extra = {}) => ({ id, complaint_code: `ADM-${id}`, title: `Admin concern ${id}`, status: "submitted",
  status_label: "Pending review", department: "Academic Affairs", screening: "pending", screening_label: "Pending review", is_read: false, acknowledged: false,
  created_at: "2026-12-17T12:00:00Z", ...extra });
function deliverAdmin(socket) {
  const notifications = model.adminItems.filter(item => !item.hidden).map(item => ({ ...item, kind: 'complaint', notification_id: `complaint:${item.id}` }));
  notifications.push(...(model.routingIssues || []).map(issue => ({ id: issue.complaint_id, complaint_code: issue.complaint_code,
    title: issue.message, kind: 'routing', notification_id: `routing:${issue.complaint_id}`, is_read: !!issue.is_read })));
  socket.onmessage({ data: JSON.stringify({ type: "admin_inbox", items: model.adminItems.filter(item => !item.hidden).map(item => ({ id: item.id, title: item.title, complaint_code: item.complaint_code, created_at: item.created_at, status: item.status, is_read: item.is_read, screening: item.screening })),
    notifications,
    counts: { all: model.adminItems.length, escalated: 0, resolved: model.adminItems.filter(item => item.status === "resolved").length, rejected: model.adminItems.filter(item => item.status === "rejected").length } }) });
}

function deliverHod(socket) {
  const data = hodResponse("http://localhost/api/hod-inbox/complaints");
  socket.onmessage({ data: JSON.stringify({ type: "hod_inbox", items: model.hodItems,
    counts: Object.fromEntries(data.tabs.map(tab => [tab.id, tab.count])) }) });
}

test("HOD live bell preserves unread state, reconciles reconnects, and uses icon sign-out", async t => {
  await mount("/hod?department=Old", { role: "hod", hodItems: [adminRow(1, { screening: "eligible", status_label: "Escalated", escalated_at: "2026-12-17T12:00:00Z" })] });
  assert.equal(new URLSearchParams(window.location.search).has("department"), false);
  assert.ok(model.requests.filter(item => item.path === "/api/hod-inbox/complaints").every(item => !new URL(item.url).searchParams.has("department")));
  assert.equal(document.querySelector('select[name="department"]'), null);
  assert.equal([...document.querySelectorAll("th")].some(item => item.textContent === "Department"), false);
  assert.equal(document.querySelector('button[title="Sign out"]').textContent, "");
  assert.equal(model.sockets.length, 1);
  assert.match(model.sockets[0].url, /\/api\/hod-inbox\/live$/);
  await act(async () => deliverHod(model.sockets.at(-1)));
  await click(document.querySelector('button[title="Notifications"]'));
  assert.equal(model.hodItems[0].is_read, false);
  assert.equal(model.requests.filter(item => item.path === "/api/hod-inbox/complaints/1").length, 0);
  t.mock.timers.enable({ apis: ["setTimeout"] });
  await act(async () => model.sockets.at(-1).onclose({ code: 1006 }));
  model.hodItems.push(adminRow(2, { screening: "eligible", status_label: "Escalated" }));
  await act(async () => t.mock.timers.tick(1000));
  await act(async () => deliverHod(model.sockets.at(-1)));
  await act(async () => deliverHod(model.sockets.at(-1)));
  assert.equal(document.querySelectorAll(".uvi-notification-menu li").length, 2);
  assert.equal(document.querySelector(".uvi-bell-count").textContent, "2");
  await click(document.querySelector('.uvi-notification-menu a[href="/hod/complaints/2"]'));
  assert.equal(model.hodItems[1].is_read, true);
  await act(async () => deliverHod(model.sockets.at(-1)));
  assert.equal(document.querySelector(".uvi-bell-count").textContent, "1");
  await click(document.querySelector('button[title="Sign out"]'));
  assert.equal(window.location.pathname, "/login");
  assert.equal(new URLSearchParams(window.location.search).get("as"), "hod");
  await unmount();
  t.mock.timers.reset();
});

test("HOD read filters preserve tab counts and search is debounced with stale responses ignored", async t => {
  await mount("/hod", { role: "hod", hodItems: [
    adminRow(1, { screening: "eligible", title: "Old result" }),
    adminRow(2, { screening: "eligible", is_read: true, title: "Newest result" }),
    adminRow(3, { screening: "eligible", status: "resolved" }),
  ], deferredHodQueries: new Map([["Old", null]]) });
  const originalCounts = [...document.querySelectorAll(".uvi-tabs button span")].map(element => element.textContent);
  await click([...document.querySelectorAll(".uvi-read-filters button")].find(button => button.textContent === "Read"));
  assert.equal(document.querySelectorAll("tbody tr").length, 1);
  assert.deepEqual([...document.querySelectorAll(".uvi-tabs button span")].map(element => element.textContent), originalCounts);
  await click([...document.querySelectorAll(".uvi-read-filters button")].find(button => button.textContent === "All"));
  t.mock.timers.enable({ apis: ["setTimeout"] });
  await fill(document.querySelector('input[name="q"]'), "Old");
  await act(async () => t.mock.timers.tick(300));
  const oldResponse = model.deferredHodQueries.get("Old");
  assert.equal(typeof oldResponse, "function");
  await fill(document.querySelector('input[name="q"]'), "Newest");
  await act(async () => t.mock.timers.tick(300));
  assert.match(document.querySelector("tbody").textContent, /Newest result/);
  await act(async () => oldResponse(new Response(JSON.stringify(hodResponse("http://localhost/api/hod-inbox/complaints?q=Old")), { headers: { "Content-Type": "application/json" } })));
  assert.match(document.querySelector("tbody").textContent, /Newest result/);
  assert.doesNotMatch(document.querySelector("tbody").textContent, /Old result/);
  assert.deepEqual([...document.querySelectorAll(".uvi-tabs button span")].map(element => element.textContent), originalCounts);
  await unmount(); t.mock.timers.reset();
});

test("HOD actions work directly without remarks or review, and resolution removes workflow controls", async () => {
  for (const direct of [false, true]) {
    await mount("/hod/complaints/1", { role: "hod", hodItems: [adminRow(1, { screening: "eligible", status_label: "Escalated" })] });
    assert.ok(findButton("Mark In Progress"));
    assert.ok(findButton("Resolve Complaint").classList.contains("uvi-danger"));
    assert.equal(document.querySelector("textarea"), null);
    assert.equal(findButton("Record review"), undefined);
    if (!direct) {
      await click(findButton("Mark In Progress"));
      assert.equal(model.hodItems[0].status, "in_progress");
      assert.equal(findButton("Mark In Progress").disabled, true);
    }
    await click(findButton("Resolve Complaint"));
    assert.equal(model.hodItems[0].status, "resolved");
    assert.equal(findButton("Resolve Complaint"), undefined);
    assert.ok(model.requests.filter(item => item.path.endsWith("/actions")).every(item => !Object.hasOwn(JSON.parse(item.body), "note")));
    await unmount();
  }
});

test("shared typography gives equivalent portal and authentication elements the same styles", async () => {
  const values = [];
  for (const [path, overrides, heading, label, button, cell] of [
    ["/account/edit", {}, "h1", '.account-form-group label', '.student-main button', null],
    ["/my-complaints", {}, "h1", null, '.student-main button', 'td'],
    ["/admin", { role: "admin", adminItems: [adminRow(1)] }, "h1", 'label', '.uvi-read-filters button', 'td'],
    ["/hod", { role: "hod", hodItems: [adminRow(1)] }, "h1", 'label', '.uvi-read-filters button', 'td'],
    ["/login", { loggedIn: false }, "h1", '.auth-field', '.auth-submit', null],
    ["/login?as=admin", { loggedIn: false }, "h1", '.auth-field', '.auth-submit', null],
    ["/login?as=hod", { loggedIn: false }, "h1", '.auth-field', '.auth-submit', null],
  ]) {
    await mount(path, overrides);
    const style = selector => {
      const node = document.querySelector(selector);
      assert.ok(node, selector);
      const computed = window.getComputedStyle(node);
      return [computed.fontSize, computed.fontWeight, computed.fontFamily];
    };
    values.push({ heading: style(heading), label: label ? style(label) : null, button: style(button), cell: cell ? style(cell) : null });
    await unmount();
  }
  for (const item of values.slice(1)) {
    assert.deepEqual(item.heading, values[0].heading);
    if (item.label) assert.deepEqual(item.label, values[0].label);
    assert.deepEqual(item.button, values[0].button);
    if (item.cell) assert.deepEqual(item.cell, values.find(value => value.cell).cell);
  }
});

test("both guided steps share viewport rules and every category retains evidence, errors and submit controls", async () => {
  const css = await readFile(new URL("../src/student.css", import.meta.url), "utf8");
  assert.match(css, /\.student-main:has\(\.guided-page\)/);
  assert.match(css, /\.guided-page \.guided-form-card\s*\{[^}]*overflow-y: auto/);
  assert.match(css, /max-height: 559px/);
  for (const name of ["Academic Concern", "Campus Facilities", "Safety & Wellbeing", "Student Services"]) {
    await mount("/file-complaint", { types: [{ id: 1, code: "test", name, description: "Choose concern" }] });
    await click(document.querySelector(".guided-type-button"));
    assert.ok(document.querySelector(".guided-share-details"));
    assert.ok(document.querySelector(".guided-form-card textarea"));
    assert.ok(document.querySelector(".guided-form-card .guided-upload-area"));
    assert.ok(document.querySelector('.guided-form-card button[type="submit"]'));
    await unmount();
  }
});

test("Admin search is debounced, preserves filters and ignores older responses", async t => {
  await mount("/admin?tab=resolved&read=unread", { role: "admin", adminItems: [adminRow(1, { status: "resolved", title: "Newest result" })], deferredQueries: new Map([["old", null]]) });
  t.mock.timers.enable({ apis: ["setTimeout"] });
  assert.ok(document.querySelector(".uvi-header .uet-sign-out svg"));
  assert.equal(findButton("Apply filters"), undefined);
  const initialRequests = model.requests.filter(item => item.path === "/api/admin-inbox/complaints").length;
  await fill(document.querySelector('input[name="q"]'), "old");
  await act(async () => t.mock.timers.tick(299));
  assert.equal(model.requests.filter(item => item.path === "/api/admin-inbox/complaints").length, initialRequests);
  await act(async () => t.mock.timers.tick(1));
  assert.equal(typeof model.deferredQueries.get("old"), "function");
  await fill(document.querySelector('input[name="q"]'), "Newest");
  await act(async () => t.mock.timers.tick(300));
  assert.match(document.querySelector(".uvi-table").textContent, /Newest result/);
  const request = model.requests.filter(item => item.path === "/api/admin-inbox/complaints").at(-1);
  assert.equal(new URL(request.url).searchParams.get("tab"), "resolved");
  assert.equal(new URL(request.url).searchParams.get("read"), "unread");
  const stale = adminResponse("http://localhost/api/admin-inbox/complaints");
  stale.items = [adminRow(9, { title: "Stale response" })];
  await act(async () => model.deferredQueries.get("old")(await json(stale)));
  assert.doesNotMatch(document.querySelector(".uvi-table").textContent, /Stale response/);
  await unmount();
  t.mock.timers.reset();
});

test("Admin live arrivals remain unread, update counts and reconcile reconnects without changing the view", async t => {
  await mount("/admin", { role: "admin", adminItems: [adminRow(1)] });
  t.mock.timers.enable({ apis: ["setTimeout"] });
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  model.adminItems.unshift(adminRow(2));
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  assert.equal(document.querySelector(".uvi-arrival-notice"), null);
  assert.equal(document.querySelector(".uvi-bell-count").textContent, "2");
  assert.equal(document.querySelectorAll(".uvi-table tbody tr").length, 2);
  assert.ok(document.querySelector(".uvi-new-arrival.uvi-unread"));
  await click(document.querySelectorAll('tbody input[type="checkbox"]')[0]);
  assert.equal(model.adminItems[0].is_read, false);
  assert.equal(findButton("Accept").disabled, true);
  await click([...document.querySelectorAll(".uvi-tabs button")].find(button => button.textContent.startsWith("resolved")));
  model.adminItems.unshift(adminRow(3));
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  assert.equal(new URLSearchParams(window.location.search).get("tab"), "resolved");
  assert.equal(document.querySelectorAll(".uvi-table tbody tr").length, 0);
  await act(async () => model.sockets.at(-1).onclose({ code: 1006 }));
  model.adminItems.unshift(adminRow(4));
  await act(async () => t.mock.timers.tick(1000));
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  assert.equal(findButton("Show new complaints"), undefined);
  assert.equal(document.querySelector(".uvi-bell-count").textContent, "4");
  await click(document.querySelector('button[title="Notifications"]'));
  assert.equal(document.querySelectorAll(".uvi-notification-menu li").length, 4);
  await click(document.querySelector('.uvi-notification-menu a[href="/admin/complaints/4"]'));
  assert.equal(model.adminItems.find(item => item.id === 4).is_read, true);
  assert.equal(model.requests.filter(item => item.path.endsWith("/read")).length, 0);
  await unmount();
  t.mock.timers.reset();
});

test("Admin bell updates unread complaints live without marking them read, and sign out is icon-only", async () => {
  await mount("/admin", { role: "admin", adminItems: [adminRow(1)] });
  const signOut = document.querySelector('button[aria-label="Sign out"]');
  assert.equal(signOut.textContent, "");
  assert.equal(signOut.title, "Sign out");
  assert.equal(model.sockets.length, 1);
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  await click(document.querySelector('button[title="Notifications"]'));
  assert.match(document.querySelector(".uvi-notification-menu").textContent, /ADM-1/);
  assert.equal(model.adminItems[0].is_read, false);
  assert.equal(model.requests.filter(item => item.path === "/api/admin-inbox/complaints/1").length, 0);
  model.adminItems.push(adminRow(2, { title: "New live notification" }));
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  assert.equal(document.querySelector(".uvi-bell-count").textContent, "2");
  assert.match(document.querySelector(".uvi-notification-menu").textContent, /New live notification/);
  await click(document.querySelector('.uvi-notification-menu a[href="/admin/complaints/2"]'));
  assert.equal(window.location.pathname, "/admin/complaints/2");
  assert.equal(model.adminItems[1].is_read, true);
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  assert.equal(document.querySelector(".uvi-bell-count").textContent, "1");
  await click(document.querySelector('button[aria-label="Sign out"]'));
  assert.equal(model.loggedIn, false);
  assert.equal(window.location.pathname, "/login");
  assert.equal(new URLSearchParams(window.location.search).get("as"), "admin");
  await unmount();
});

test("rejection more links close without rejecting and open or focus the full description", async () => {
  const description = "The full complaint narrative needs to remain available. ".repeat(15);
  for (const path of ["/admin", "/admin/complaints/1"]) {
    await mount(path, { role: "admin", adminItems: [adminRow(1, {
      is_read: true, acknowledged: true, title: description.slice(0, 100), description,
    })] });
    if (path === "/admin") await click(document.querySelector('tbody input[type="checkbox"]'));
    await click(findButton("Reject"));
    const popup = document.querySelector("dialog");
    assert.ok(popup.textContent.length < description.length);
    const more = popup.querySelector('a[href*="#complaint-description"]');
    assert.equal(more.textContent, "… more");
    await click(more);
    assert.equal(document.querySelector("dialog"), null);
    assert.equal(window.location.pathname, "/admin/complaints/1");
    assert.equal(document.activeElement.id, "complaint-description");
    assert.match(document.getElementById("complaint-description").textContent, /The full complaint narrative/);
    assert.notEqual(document.querySelector(".uvi-case-heading h1").textContent, description.slice(0, 100));
    assert.equal(model.requests.filter(item => item.method === "POST" && ["/screening", "/actions"].some(suffix => item.path.endsWith(suffix))).length, 0);
    assert.equal(model.adminItems[0].status, "submitted");
    await unmount();
  }
});

test("Admin details exclude manual assignment even from a stale action payload", async () => {
  await mount("/admin/complaints/1", { role: "admin", legacyAssignAction: true,
    adminItems: [adminRow(1, { screening: "eligible", acknowledged: true })] });
  assert.equal(findButton("Assign Department"), undefined);
  assert.equal(document.querySelector('select[name="value"]'), null);
  assert.ok(findButton("Escalate"));
  await unmount();
});

test("Student description word counter allows 255 words and blocks 256 before submission", async () => {
  await mount("/file-complaint");
  await click(document.querySelector(".guided-type-button"));
  await fill(document.querySelector("select"), "Teaching");
  await fill(document.querySelector("textarea"), "word ".repeat(256));
  assert.match(document.querySelector(".uet-word-counter").textContent, /256 \/ 255 words/);
  assert.match(document.querySelector("textarea").validationMessage, /255 words/);
  await click(document.querySelector('button[type="submit"]'));
  assert.equal(model.requests.filter(item => item.path === "/api/guided/submit").length, 0);
  await fill(document.querySelector("textarea"), "word ".repeat(255));
  assert.equal(document.querySelector("textarea").validationMessage, "");
  assert.match(document.querySelector(".uet-word-counter").textContent, /255 \/ 255 words/);
  await click(document.querySelector('button[type="submit"]'));
  assert.equal(model.requests.filter(item => item.path === "/api/guided/submit").length, 1);
  await unmount();
});

test("rejection tracking appears once and rejection reasons enforce 255-word counters", async () => {
  await mount("/admin/complaints/1", { role: "admin", adminItems: [adminRow(1, { is_read: true, acknowledged: true })] });
  await click(findButton("Reject"));
  assert.equal(document.querySelector("dialog").textContent.split("ADM-1").length - 1, 1);
  await fill(document.querySelector('textarea[name="reason"]'), "word ".repeat(256));
  assert.equal(findButton("Confirm Rejection").disabled, true);
  await fill(document.querySelector('textarea[name="reason"]'), "word ".repeat(255));
  assert.equal(findButton("Confirm Rejection").disabled, false);
  await click(findButton("Confirm Rejection"));
  assert.equal(model.adminItems[0].status, "rejected");
  await unmount();
});

test("long unbroken complaints have compact more links and complete wrapping details in each portal", async () => {
  const title = "X".repeat(200), description = "Y".repeat(3000) + " old".repeat(300);
  for (const [path, overrides, detailPrefix] of [
    ["/dashboard", { preview: [{ id: 1, complaint_id: 71, title, message: description, updated_at: "2026-12-17T12:00:00Z" }], complaints: [{ id: 71, title, description, answers: [], status: "submitted" }] }, "/complaint/"],
    ["/my-complaints", { complaints: [{ id: 71, title, description, answers: [], status: "submitted" }] }, "/complaint/"],
    ["/admin", { role: "admin", adminItems: [adminRow(1, { title, description })] }, "/admin/complaints/"],
    ["/hod", { role: "hod", hodItems: [adminRow(1, { title, description })] }, "/hod/complaints/"],
  ]) {
    await mount(path, overrides);
    const preview = document.querySelector(".uet-compact-preview");
    assert.ok(preview.textContent.length <= 101);
    assert.equal(window.getComputedStyle(preview).overflow, "hidden");
    if (overrides.role === "admin") {
      assert.equal(window.getComputedStyle(document.querySelector(".uvi-admin-table table")).tableLayout, "fixed");
      assert.equal(document.querySelectorAll(".uvi-admin-table col").length, 6);
      assert.ok(findButton("Remove from dashboard"));
    }
    await click(document.querySelector("a.uet-more"));
    assert.ok(window.location.pathname.startsWith(detailPrefix));
    assert.ok(text().includes(description));
    const paragraph = [...document.querySelectorAll("p, dd")].find(element => element.textContent === description);
    assert.ok(paragraph);
    assert.equal(window.getComputedStyle(paragraph).overflowWrap, "anywhere");
    await unmount();
  }
});

test("compact text exposes more when a short title overflows after resizing", async () => {
  await mount("/my-complaints");
  const preview = document.querySelector(".uet-compact-preview");
  assert.equal(document.querySelector("a.uet-more"), null);
  Object.defineProperty(preview, "scrollWidth", { configurable: true, value: 200 });
  Object.defineProperty(preview, "clientWidth", { configurable: true, value: 50 });
  await act(async () => window.dispatchEvent(new Event("resize")));
  assert.ok(document.querySelector("a.uet-more"));
  await unmount();
});

test("long text in Student and Admin bell menus is shortened and more opens the full complaint", async () => {
  const title = "X".repeat(200), description = "Y".repeat(5000);
  await mount("/dashboard", { complaints: [{ id: 71, title, description, answers: [], status: "submitted" }],
    events: [{ id: 1, complaint_id: 71, title, message: description, updated_at: "2026-12-17T12:00:00Z" }] });
  await click(document.querySelector(".student-bell"));
  assert.ok(document.querySelector(".notification-popup a.uet-more"));
  assert.ok(!document.querySelector(".notification-popup").textContent.includes(description));
  await click(document.querySelector(".notification-popup a.uet-more"));
  assert.equal(window.location.pathname, "/complaint/71");
  assert.ok(text().includes(description));
  await unmount();
  await mount("/admin", { role: "admin", adminItems: [adminRow(1, { title, description })] });
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  await click(document.querySelector('button[title="Notifications"]'));
  assert.ok(document.querySelector(".uvi-notification-menu a.uet-more"));
  await click(document.querySelector(".uvi-notification-menu a.uet-more"));
  assert.equal(window.location.pathname, "/admin/complaints/1");
  assert.ok(text().includes(description));
  await unmount();
});

test("concern picker keeps all options available and uses a named keyboard-scrollable list", async () => {
  await mount("/file-complaint", { types: ["Academic Concern", "Campus Facilities", "Safety & Wellbeing", "Student Services"]
    .map((name, index) => ({ id: index + 1, code: String(index), name, description: `Report ${name}` })) });
  assert.ok(document.querySelector(".guided-choose-concern"));
  const list = document.querySelector('.guided-type-list[role="region"]');
  assert.equal(list.tabIndex, 0);
  assert.equal(document.getElementById(list.getAttribute("aria-labelledby")).textContent, "What would you like to report?");
  assert.equal(list.querySelectorAll("button").length, 4);
  await click(list.querySelectorAll("button")[3]);
  assert.ok(document.querySelector(".guided-share-details"));
  assert.ok(document.querySelector(".guided-form-card form"));
  await unmount();
});

test("Admin acknowledgement unlocks decisions and rejection uses a centered popup with cancel and confirm", async () => {
  await mount("/admin/complaints/1", { role: "admin", adminItems: [adminRow(1)] });
  assert.equal(findButton("Accept").disabled, true);
  assert.equal(findButton("Reject").disabled, true);
  assert.ok(findButton("Acknowledge complaint").classList.contains("uvi-danger"));
  assert.equal(findButton("Escalate").disabled, true);
  await click(findButton("Acknowledge complaint"));
  assert.equal(findButton("Accept").disabled, false);
  await click(findButton("Reject"));
  assert.ok(document.querySelector("dialog.uvi-rejection-view"));
  assert.equal(findButton("Confirm Rejection").disabled, true);
  await fill(document.querySelector('textarea[name="reason"]'), "   ");
  assert.equal(findButton("Confirm Rejection").disabled, true);
  await fill(document.querySelector('textarea[name="reason"]'), "Cancelled reason");
  await click(findButton("Cancel"));
  assert.equal(model.adminItems[0].status, "submitted");
  await click(findButton("Reject"));
  await fill(document.querySelector('textarea[name="reason"]'), "Please use the examination office.");
  await click(findButton("Confirm Rejection"));
  assert.equal(model.adminItems[0].status, "rejected");
  assert.equal(model.adminItems[0].reason, "Please use the examination office.");
  assert.equal(document.querySelector("dialog"), null);
  await unmount();
});

test("rejection failures preserve the reason in the open popup on details and inbox", async () => {
  for (const path of ["/admin/complaints/1", "/admin"]) {
    await mount(path, { role: "admin", failRejection: true,
      adminItems: [adminRow(1, { is_read: true, acknowledged: true })] });
    if (path === "/admin") await click(document.querySelector('tbody input[type="checkbox"]'));
    await click(findButton("Reject"));
    await fill(document.querySelector('textarea[name="reason"]'), "Keep this reason after failure.");
    await click(findButton("Confirm Rejection"));
    assert.ok(document.querySelector("dialog"));
    assert.equal(document.querySelector('textarea[name="reason"]').value, "Keep this reason after failure.");
    assert.match(document.querySelector("dialog").textContent, /Rejection failed/);
    assert.equal(model.adminItems[0].status, "submitted");
    model.failRejection = false;
    await click(findButton("Confirm Rejection"));
    assert.equal(document.querySelector("dialog"), null);
    assert.equal(model.adminItems[0].status, "rejected");
    await unmount();
  }
});

test("Admin removal confirms, persists on reload and clamps the final page", async () => {
  await mount("/admin?offset=15", { role: "admin", adminItems: Array.from({ length: 16 }, (_, i) => adminRow(i + 1)) });
  assert.equal(document.querySelectorAll("tbody tr").length, 1);
  await click(findButton("Remove from dashboard"));
  assert.match(document.querySelector("dialog").textContent, /student and HOD access/);
  await click(findButton("Cancel"));
  assert.equal(model.requests.filter(item => item.path.endsWith("/dashboard-removal")).length, 0);
  await click(findButton("Remove from dashboard"));
  await click(document.querySelector("dialog button.uvi-danger"));
  assert.equal(document.querySelectorAll("tbody tr").length, 15);
  assert.equal(findButton("Previous").disabled, true);
  assert.equal(findButton("Next").disabled, true);
  assert.equal(model.adminItems.length, 16);
  assert.equal(model.adminItems.filter(item => item.hidden).length, 1);
  const saved = model;
  await unmount();
  await mount("/admin", saved);
  assert.equal(document.querySelectorAll("tbody tr").length, 15);
  await unmount();
});

test("Admin strips stale priority filters while preserving search, unread and tab context", async () => {
  await mount("/admin?priority=urgent&read=unread&q=Concern&tab=all", { role: "admin", adminItems: [
    adminRow(1, { priority: "urgent" }), adminRow(2), adminRow(3, { priority: "urgent", is_read: true }),
  ] });
  assert.equal(document.querySelectorAll("tbody tr").length, 2);
  assert.equal(document.querySelector(".uet-urgent-badge"), null);
  assert.equal(document.querySelector(".uvi-priority-filter"), null);
  assert.equal(new URLSearchParams(window.location.search).has("priority"), false);
  assert.ok(model.requests.filter(item => item.path === "/api/admin-inbox/complaints")
    .every(item => !new URL(item.url).searchParams.has("priority")));
  assert.ok(![...document.querySelectorAll("th")].some(item => ["Department", "Screening"].includes(item.textContent)));
  assert.match(window.location.search, /read=unread/);
  assert.match(window.location.search, /q=Concern/);
  await unmount();
});

test("unknown URLs render themed 404s with role-aware return links and keep role gates", async () => {
  for (const [path, overrides, dashboard] of [
    ["/does-not-exist", { loggedIn: false }, "/"],
    ["/student/unknown", {}, "/dashboard"],
    ["/account/unknown", {}, "/dashboard"],
    ["/admin/unknown", { role: "admin" }, "/admin"],
    ["/hod/unknown", { role: "hod" }, "/hod"],
  ]) {
    await mount(path, overrides);
    assert.match(text(), /404 — Page Not Found/);
    assert.ok(document.querySelector(`.uet-not-found a[href="${dashboard}"]`));
    assert.ok(document.querySelector(".uet-not-found .uet-logo"));
    await unmount();
  }
  await mount("/admin/unknown");
  assert.equal(window.location.pathname, "/dashboard");
  await unmount();
});

test("all authentication roles share the centered official logo and restored welcome copy", async () => {
  for (const path of ["/login", "/signup", "/login?as=admin", "/login?as=hod"]) {
    await mount(path, { loggedIn: false });
    assert.ok(document.querySelector(".auth-info img.auth-panel-logo"));
    assert.equal(document.querySelector(".auth-art"), null);
    assert.equal(document.querySelector(".auth-panel-copy h2").textContent, copy.panel_title);
    assert.equal(document.querySelector(".auth-panel-copy p").textContent, copy.panel_description);
    assert.equal(document.querySelectorAll(".auth-benefits li").length, 3);
    assert.equal(document.querySelectorAll(".auth-info img").length, 1);
    assert.equal(window.getComputedStyle(document.querySelector(".auth-info")).justifyContent, "center");
    await unmount();
  }
});

test("Admin acceptance keeps the student status unchanged and shows the backend escalation availability", async () => {
  await mount("/admin/complaints/1", { role: "admin", adminItems: [adminRow(1)] });
  await click(findButton("Acknowledge complaint"));
  await click(findButton("Accept"));
  assert.equal(model.adminItems[0].status, "submitted");
  assert.match(text(), /Escalation available from/);
  assert.equal(findButton("Escalate").disabled, true);
  await unmount();
  await mount("/admin/complaints/1", { role: "admin", escalationDue: true,
    adminItems: [adminRow(1, { screening: "eligible", acknowledged: true, accepted_at: "2026-12-17T12:00:00Z" })] });
  assert.equal(findButton("Escalate").disabled, false);
  assert.ok(findButton("Escalate").classList.contains("uvi-primary"));
  await unmount();
});

test("Admin bulk rejection uses the same confirmation dialog and leaves unselected unread complaints unchanged", async () => {
  await mount("/admin", { role: "admin", adminItems: [
    adminRow(1, { is_read: true, acknowledged: true }), adminRow(2, { is_read: true, acknowledged: true }), adminRow(3),
  ] });
  await click(document.querySelectorAll('tbody input[type="checkbox"]')[0]);
  await click(document.querySelectorAll('tbody input[type="checkbox"]')[1]);
  assert.equal(findButton("Reject").disabled, false);
  await click(findButton("Reject"));
  assert.ok(document.querySelector("dialog.uvi-rejection-view"));
  await click(findButton("Cancel"));
  assert.equal(model.requests.filter(item => item.path === "/api/admin-inbox/screening").length, 0);
  await click(findButton("Reject"));
  await fill(document.querySelector('textarea[name="reason"]'), "Outside this portal's remit.");
  await click(findButton("Confirm Rejection"));
  assert.equal(model.adminItems.filter(item => item.status === "rejected").length, 2);
  assert.equal(model.adminItems.find(item => item.id === 3).is_read, false);
  assert.equal(model.adminItems.find(item => item.id === 3).status, "submitted");
  await unmount();
});

test("dashboard shows three cards, four recent events and the complete history", async () => {
  const events = Array.from({ length: 8 }, (_, i) => ({ id: 8 - i, complaint_id: 71,
    title: `Public event ${8 - i}`, message: `Event ${8 - i}`, updated_at: `2026-12-15T12:00:0${7 - i}Z` }));
  await mount("/dashboard", { events, preview: events });
  assert.equal(document.querySelectorAll(".stat-card").length, 3);
  assert.match(text(), /Issues Resolved3/);
  assert.equal(document.querySelectorAll(".student-updates li").length, 4);
  assert.doesNotMatch(text(), /Public event 1/);
  await click(document.querySelector('a[href="/updates"]'));
  assert.match(text(), /Update history/);
  assert.equal(document.querySelectorAll(".student-update-history li").length, 8);
  await unmount();
});

test("profile setup reminder and optional photo persist after save and reload", async () => {
  await mount("/account/edit");
  assert.match(document.querySelector(".profile-setup-popup").textContent, /Set up your profile/);
  const input = document.getElementById("profile-photo");
  Object.defineProperty(input, "files", { value: [new window.File(["test pixels"], "photo.png", { type: "image/png" })], configurable: true });
  await act(async () => input.dispatchEvent(new window.Event("change", { bubbles: true })));
  await fill(document.getElementById("full-name"), "Photo Student");
  await click(document.querySelector('button[type="submit"]'));
  assert.equal(document.querySelector(".profile-setup-popup"), null);
  assert.equal(document.querySelector(".profile-required-dot"), null);
  await click(document.querySelector('a[href="/account"]'));
  assert.match(document.querySelector(".account-avatar img").src, /profile\/photo/);
  await unmount();
  window.history.replaceState({}, "", "/account");
  root = createRoot(document.getElementById("root"));
  await act(async () => root.render(createElement(App)));
  assert.equal(document.querySelector(".profile-setup-popup"), null);
  assert.ok(document.querySelector(".account-avatar img"));
  await unmount();
});

test("Admin routing failures appear only in the persisted live bell and opening the bell leaves them unread", async () => {
  await mount('/admin', { role: 'admin', adminItems: [adminRow(1, { is_read: true })], routingIssues: [{ complaint_id: 1, complaint_code: 'ADM-1',
    routing_unit: 'Student Affairs', message: 'No authorized HOD account is configured for Student Affairs. The complaint will be retried automatically.' }] });
  assert.equal(document.querySelector('[aria-label="Escalation routing needs attention"]'), null);
  assert.doesNotMatch(text(), /Live inbox|Student Affairs/);
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  assert.equal(document.querySelector('.uvi-bell-count').textContent, '1');
  await click(document.querySelector('.uvi-bell'));
  const section = document.querySelector('.uvi-notification-menu');
  assert.match(section.textContent, /Student Affairs/);
  assert.equal(model.routingIssues[0].is_read, undefined);
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  assert.equal(section.querySelectorAll('li').length, 1);
  await click(section.querySelector('a[href^="/admin/complaints/1"]'));
  assert.equal(model.routingIssues[0].is_read, true);
  await act(async () => deliverAdmin(model.sockets.at(-1)));
  assert.equal(document.querySelector('.uvi-bell-count'), null);
  assert.equal(document.querySelector('.uv-priority-panel'), null);
  await unmount();
});

test("Admin hides stale status editing controls and disables manual escalation for the server blocker", async () => {
  await mount('/admin/complaints/1', { role: 'admin', adminItems: [adminRow(1, { screening: 'eligible' })],
    legacyStatusAction: true, escalationDue: true, escalationBlocker: 'No authorized HOD account is configured for Academic Affairs.' });
  assert.equal(findButton('Update Status'), undefined);
  assert.equal(document.querySelector('.uvi-action-form'), null);
  assert.equal(document.querySelector('select[name="value"]'), null);
  assert.equal(findButton('Escalate').disabled, true);
  assert.match(text(), /No authorized HOD account is configured for Academic Affairs/);
  assert.match(text(), /automatically; no manual action is required/);
  await unmount();
});

test("priority metadata is absent from all portal controls even with stale response fields", async () => {
  const priority = { priority_level: "CRITICAL", effective_priority: "CRITICAL", ai_priority_score: .67,
    ai_priority_reason: "INTERNAL MODEL REASON", priority_review_status: "pending", priority: "urgent" };
  for (const [path, overrides] of [
    ["/admin", { role: "admin", adminItems: [adminRow(1, priority)] }],
    ["/admin/complaints/1", { role: "admin", adminItems: [adminRow(1, priority)] }],
    ["/hod/complaints/1", { role: "hod", hodItems: [adminRow(1, priority)] }],
    ["/my-complaints", { complaints: [{ ...fixture().complaints[0], ...priority }] }],
  ]) {
    await mount(path, overrides);
    assert.equal(document.querySelector(".uv-priority, .uv-priority-panel, .uet-urgent-badge"), null);
    assert.doesNotMatch(text(), /INTERNAL MODEL REASON|CRITICAL priority|Save priority review|Uncalibrated model score/);
    await unmount();
  }
});

test("complaint department/category metadata is hidden while profile and guided concern data remain", async () => {
  const item = { ...fixture().complaints[0], category: 'Academic Concern', department: 'Academic Affairs' };
  await mount('/my-complaints', { complaints: [item] });
  assert.equal(document.querySelectorAll('.my-complaints-table th').length, 5);
  assert.doesNotMatch(document.querySelector('.my-complaints-table').textContent, /Category|Department|Academic Affairs|Academic Concern/);
  await fill(document.querySelector('input[placeholder="Search complaints..."]'), 'Academic Affairs');
  assert.equal(document.querySelectorAll('.my-complaints-table tbody tr').length, 0);
  await unmount();
  await mount('/complaint/71', { complaints: [item] });
  assert.doesNotMatch(document.querySelector('.complaint-summary-info').textContent, /Category|Department|Academic Affairs|Academic Concern/);
  await unmount();
  await mount('/admin/complaints/1', { role: 'admin', adminItems: [adminRow(1, { department: 'Academic Affairs', category: 'Academic Concern' })] });
  assert.doesNotMatch(document.querySelector('.uvi-case-meta').textContent, /Academic Affairs|Academic Concern/);
  await unmount();
});

test('HOD pagination uses 15 rows across every tab, resets filters and retains global badge counts', async () => {
  for (const tab of ['all', 'review', 'escalated', 'resolved']) {
    const hodItems = Array.from({ length:19 }, (_, index) => adminRow(index+1, { screening:'eligible', is_read:index % 2 === 0,
      status:tab === 'resolved' ? 'resolved' : 'submitted', escalated_at:'2026-12-17T12:00:00Z' }));
    await mount(`/hod?tab=${tab}&offset=15&limit=50`, { role:'hod', hodItems });
    assert.match(document.querySelector('.uvi-pagination').textContent, /16–19 of 19/);
    assert.equal(findButton('Next').disabled,true);
    assert.ok(model.requests.filter(item => item.path === '/api/hod-inbox/complaints').every(item => new URL(item.url).searchParams.get('limit') === '15'));
    const badges=document.querySelector('.uvi-tabs').textContent;
    await click([...document.querySelectorAll('.uvi-read-filters button')].find(button => button.textContent === 'Unread'));
    assert.equal(new URLSearchParams(window.location.search).has('offset'),false);
    assert.match(document.querySelector('.uvi-pagination').textContent, /1–9 of 9/);
    assert.equal(document.querySelector('.uvi-tabs').textContent,badges);
    await unmount();
  }
});

test('HOD live status changes clamp a now-empty final page', async () => {
  await mount('/hod?tab=review&offset=15', { role:'hod', hodItems:Array.from({ length:19 },(_,index)=>adminRow(index+1,{screening:'eligible',escalated_at:'2026-12-17T12:00:00Z'})) });
  await act(async()=>deliverHod(model.sockets.at(-1)));
  model.hodItems.slice(15).forEach(item=>{item.status='resolved';});
  await act(async()=>deliverHod(model.sockets.at(-1)));
  assert.match(document.querySelector('.uvi-pagination').textContent,/1–15 of 15/);
  assert.equal(findButton('Previous').disabled,true);
  assert.equal(findButton('Next').disabled,true);
  await unmount();
});

test('shared recovery routes are themed, manual verification is explicit, and each sign-in has its own recovery link', async () => {
  await mount('/login',{loggedIn:false});
  assert.ok(document.querySelector('a[href="/forgot-password"]')); await unmount();
  for(const role of ['admin','hod']) {
    await mount(`/login?as=${role}`,{loggedIn:false}); assert.ok(document.querySelector(`a[href="/staff/forgot-password?as=${role}"]`)); await unmount();
  }
  await mount('/forgot-password',{loggedIn:false});
  await fill(document.querySelector('.recovery-card input'),'2024ce71@student.uet.edu.pk');
  await act(async()=>document.querySelector('.recovery-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
  assert.match(text(),/If this Student account has a verified backup email/); await unmount();
  await mount('/verify-backup-email#token='+'t'.repeat(43),{loggedIn:false});
  assert.equal(model.requests.filter(item=>item.path.endsWith('/verify-backup')).length,0);
  await act(async()=>document.querySelector('.recovery-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
  assert.match(text(),/Backup email verified/); await unmount();
  await mount('/reset-password#token='+'t'.repeat(43),{loggedIn:false,recoveryError:true});
  const inputs=document.querySelectorAll('.recovery-card input');
  await fill(inputs[0],'NewStudent123!'); await fill(inputs[1],'NewStudent123!');
  await act(async()=>document.querySelector('.recovery-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
  assert.match(text(),/invalid or expired/);
  model.recoveryError=false;
  await act(async()=>document.querySelector('.recovery-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
  assert.equal(window.location.pathname,'/login'); assert.match(text(),/Password reset successfully/); await unmount();
});

test('new Student backup setup keeps profile reminders until verified and supports resend', async () => {
  await mount('/account/edit',{profile:{...fixture().profile,backup_email_required:true}});
  assert.ok(document.querySelector('#backup-email').required);
  assert.match(text(),/Enter an email address you can access/);
  await fill(document.querySelector('#full-name'),'New Student');
  await fill(document.querySelector('#backup-email'),'backup@example.com');
  await act(async()=>document.querySelector('.account-form-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
  assert.ok(document.querySelector('.profile-required-dot'));
  assert.match(text(),/Verification pending for backup@example.com/);
  await click(findButton('Resend verification email'));
  assert.match(text(),/Verification email sent/);
  model.profile={...model.profile,verified_backup_email:'backup@example.com',backup_email_verified:true,pending_backup_email:null,profile_complete:true};
  await act(async()=>window.dispatchEvent(new window.Event('focus')));
  assert.equal(document.querySelector('.profile-required-dot'),null);
  await unmount();
});

test('backup email delivery failures remain pending and allow a visible resend retry', async () => {
  await mount('/account/edit',{mailError:true,profile:{...fixture().profile,backup_email_required:true,verified_backup_email:'old@example.com'}});
  await fill(document.querySelector('#full-name'),'New Student');
  await fill(document.querySelector('#backup-email'),'backup@example.com');
  await act(async()=>document.querySelector('.account-form-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
  assert.match(document.querySelector('.account-error').textContent,/could not be sent/);
  assert.match(text(),/Verification pending for backup@example.com/);
  assert.match(text(),/Verified recovery address: old@example.com/);
  assert.doesNotMatch(text(),/Verification email sent/);
  await click(findButton('Resend verification email'));
  assert.match(document.querySelector('.account-error').textContent,/could not be sent/);
  assert.equal(document.querySelector('#backup-email').value,'backup@example.com');
  model.mailError=false;
  await click(findButton('Resend verification email'));
  assert.equal(document.querySelector('.account-error'),null);
  assert.match(text(),/Verification email sent/);
  assert.match(text(),/Verification pending for backup@example.com/);
  await unmount();
});

test('verification cooldown uses backend state, provider Retry-After and survives reload', async () => {
  const originalNow=Date.now;
  let current=originalNow();
  Date.now=()=>current;
  try {
    const profile={...fixture().profile,full_name:'Student',pending_backup_email:'backup@example.com',verification_retry_after:45};
    await mount('/account/edit',{profile});
    assert.equal(findButton('Resend verification email').disabled,true);
    assert.match(text(),/resend verification in 45 seconds/);
    await click(findButton('Resend verification email'));
    assert.equal(model.requests.filter(item=>item.path.endsWith('/resend-verification')).length,0);
    current+=46000;
    await act(async()=>window.dispatchEvent(new window.Event('focus')));
    model.providerRetryAfter=120;
    await click(findButton('Resend verification email'));
    assert.equal(findButton('Resend verification email').disabled,true);
    assert.match(text(),/resend verification in 120 seconds/);
    await unmount();
    await mount('/account/edit',{profile:{...profile,verification_retry_after:0},keepSession:true});
    assert.equal(findButton('Resend verification email').disabled,true);
    assert.match(text(),/resend verification in 120 seconds/);
    current+=121000;
    await act(async()=>window.dispatchEvent(new window.Event('focus')));
    model.mailRetryAfter=60;
    await click(findButton('Resend verification email'));
    assert.match(text(),/Verification email sent/);
    assert.match(text(),/resend verification in 60 seconds/);
    await unmount();
  } finally {Date.now=originalNow;}
});

test('Save success and resend 429 synchronize the visible cooldown',async()=>{
  const originalNow=Date.now;
  let current=originalNow();Date.now=()=>current;
  try {
    await mount('/account/edit',{mailRetryAfter:60});
    await fill(document.querySelector('#full-name'),'Student');
    await fill(document.querySelector('#backup-email'),'backup@example.com');
    await act(async()=>document.querySelector('.account-form-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
    assert.match(text(),/resend verification in 60 seconds/);
    current+=61000;
    await act(async()=>window.dispatchEvent(new window.Event('focus')));
    model.resend429=true;
    await click(findButton('Resend verification email'));
    assert.match(text(),/resend verification in 30 seconds/);
    assert.equal(findButton('Resend verification email').disabled,true);
    await unmount();
  } finally {Date.now=originalNow;}
});

test('Admin and HOD account settings are connected, private changes require password, and failures remain visible',async()=>{
  for(const role of ['admin','hod']) {
    await mount(`/${role}/account`,{role});
    assert.ok(document.querySelector(`a[href="/${role}/account"][aria-current="page"]`));
    assert.equal(document.querySelector('.staff-account input[readonly]').value,'staff_user');
    assert.match(text(),/staff@example.com/);
    const usernameForm=document.querySelector('input[name="username"]').form;
    await fill(usernameForm.elements.username,'NewStaff');
    await fill(usernameForm.elements.username_password,'CurrentTest123!');
    await act(async()=>usernameForm.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
    assert.match(text(),/Username changed successfully/);
    assert.equal(document.querySelector('.staff-account input[readonly]').value,'newstaff');
    const emailForm=document.querySelector('input[name="email"]').form;
    await fill(emailForm.elements.email,'replacement@example.com');
    await fill(emailForm.elements.email_password,'CurrentTest123!');
    await act(async()=>emailForm.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
    assert.match(text(),/Verification pending for replacement@example.com/);
    assert.equal(emailForm.querySelector('input[readonly]').value,'staff@example.com');
    assert.ok(model.requests.some(item=>item.path==='/api/staff-account/email' && JSON.parse(item.body).current_password==='CurrentTest123!'));
    model.staffAccountError=true;
    await fill(usernameForm.elements.username,'OtherName');
    await fill(usernameForm.elements.username_password,'WrongPassword');
    await act(async()=>usernameForm.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
    assert.match(document.querySelector('.staff-account-error').textContent,/Current password is incorrect/);
    await unmount();
  }
});

test('staff settings recover after migration and clear stale errors on retry or focus',async()=>{
  for(const role of ['admin','hod']) {
    await mount(`/${role}/account`,{role,staffMigrationMissing:true});
    assert.match(text(),/awaiting the staff account migration/);
    model.staffMigrationMissing=false;
    if(role==='admin') await click(findButton('Retry Account Settings'));
    else await act(async()=>window.dispatchEvent(new window.Event('focus')));
    assert.match(text(),/Account Information/);
    assert.match(text(),/Change Username/);
    assert.match(text(),/Change Email/);
    assert.doesNotMatch(text(),/awaiting the staff account migration/);
    assert.equal(document.querySelector('.staff-account-error'),null);
    await unmount();
  }
});

test('role-specific recovery supports generic responses, password visibility, and correct sign-in redirects',async()=>{
  for(const role of ['admin','hod']) {
    await mount(`/staff/forgot-password?as=${role}`,{loggedIn:false});
    assert.match(text(),/Registered email/);
    assert.equal(document.querySelector('.recovery-back-button').getAttribute('href'),`/login?as=${role}`);
    assert.ok(document.querySelector('.recovery-back-button svg'));
    await fill(document.querySelector('.recovery-card input'),'staff@example.com');
    await act(async()=>document.querySelector('.recovery-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
    assert.match(text(),/If this staff account has a verified registered email/);
    assert.ok(model.requests.some(item=>item.path==='/api/staff-account/forgot-password' && new URL(item.url).searchParams.get('role')===role));
    await unmount();
    await mount(`/staff/reset-password?as=${role}#token=${'t'.repeat(43)}`,{loggedIn:false});
    await click(document.querySelector('[aria-label="Show new password"]'));
    assert.equal(document.querySelector('#recovery-new-password').type,'text');
    await click(document.querySelector('[aria-label="Show confirm password"]'));
    assert.equal(document.querySelector('#recovery-confirm-password').type,'text');
    await fill(document.querySelector('#recovery-new-password'),'NewPassword123!');
    await fill(document.querySelector('#recovery-confirm-password'),'NewPassword123!');
    await act(async()=>document.querySelector('.recovery-card form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true})));
    assert.equal(window.location.pathname,'/login');
    assert.equal(new URLSearchParams(window.location.search).get('as'),role);
    assert.match(text(),/Password reset successfully/);
    await unmount();
  }
  await mount('/reset-password#token='+'s'.repeat(43),{loggedIn:false});
  assert.equal(document.querySelector('.recovery-back-button').getAttribute('href'),'/login');
  await click(document.querySelector('[aria-label="Show new password"]'));
  assert.equal(document.querySelector('#recovery-new-password').type,'text');
  assert.match(document.querySelector('.recovery-brand img').alt,/Engineering/);
  await unmount();
});

test('Ask UniVoice drags with mouse and touch, persists positions and clamps on resize without accidental opening',async()=>{
  const width=window.innerWidth,height=window.innerHeight;
  function pointer(button,type,x,y,pointerType='mouse',id=1){
    const event=new window.MouseEvent(type,{bubbles:true,cancelable:true,clientX:x,clientY:y,button:0});
    Object.defineProperties(event,{pointerId:{value:id},pointerType:{value:pointerType}});
    button.dispatchEvent(event);
  }
  window.localStorage.removeItem('univoice-assistant-position-v1');
  try{
    for(const [role,type,path] of [['student','mouse','/dashboard'],['student','touch','/my-complaints'],
      ['student','mouse','/complaint/71'],['student','touch','/updates'],['student','mouse','/account'],
      ['student','touch','/account/edit'],['student','mouse','/file-complaint'],['admin','touch','/admin'],['hod','mouse','/hod']]){
      await mount(path,{role:role==='student'?undefined:role});
      const button=document.querySelector('.ask-launcher');
      assert.equal(document.querySelectorAll('.ask-launcher').length,1);
      await act(async()=>{pointer(button,'pointerdown',100,100,type);pointer(button,'pointermove',250,200,type);pointer(button,'pointerup',250,200,type);});
      await click(button);
      assert.equal(document.getElementById('askUniVoice-panel'),null);
      assert.equal(document.getElementById('ask-univoice-panel'),null);
      const stored=JSON.parse(window.localStorage.getItem('univoice-assistant-position-v1'));
      assert.equal(parseFloat(document.querySelector('.ask-univoice').style.left),stored.x);
      await unmount();
      await mount(path,{role:role==='student'?undefined:role});
      assert.equal(parseFloat(document.querySelector('.ask-univoice').style.left),stored.x);
      await click(document.querySelector('.ask-launcher'));
      assert.ok(document.getElementById('ask-univoice-panel'));
      Object.defineProperty(window,'innerWidth',{value:320,configurable:true});
      Object.defineProperty(window,'innerHeight',{value:420,configurable:true});
      await act(async()=>window.dispatchEvent(new window.Event('resize')));
      const box=document.querySelector('.ask-univoice');
      assert.ok(parseFloat(box.style.left)>=8 && parseFloat(box.style.left)+185<=320);
      assert.ok(parseFloat(box.style.top)>=8 && parseFloat(box.style.top)+44<=420);
      assert.ok(parseFloat(document.querySelector('.ask-panel').style.left)>=12);
      await unmount();
      Object.defineProperty(window,'innerWidth',{value:width,configurable:true});
      Object.defineProperty(window,'innerHeight',{value:height,configurable:true});
    }
  }finally{
    Object.defineProperty(window,'innerWidth',{value:width,configurable:true});
    Object.defineProperty(window,'innerHeight',{value:height,configurable:true});
    window.localStorage.removeItem('univoice-assistant-position-v1');
  }
});

test('complaint details show the scheduled portal deadline before escalation and actual time afterward',async()=>{
  await mount('/admin/complaints/1',{role:'admin',adminItems:[{id:1,title:'Synthetic complaint',complaint_code:'UV-TIMES',
    status:'submitted',screening:'eligible',accepted_at:'2026-12-17T12:00:00Z',created_at:'2026-12-16T12:00:00Z'}]});
  assert.match(text(),/Scheduled escalation:/);
  assert.doesNotMatch(text(),/Escalated on/);
  await unmount();
  await mount('/admin/complaints/1',{role:'admin',adminItems:[{id:1,title:'Synthetic complaint',complaint_code:'UV-TIMES',
    status:'submitted',screening:'eligible',accepted_at:'2026-12-17T12:00:00Z',escalated_at:'2026-12-18T12:00:00Z',created_at:'2026-12-16T12:00:00Z'}]});
  assert.match(text(),/Escalated on/);
  assert.doesNotMatch(text(),/Scheduled escalation:/);
  await unmount();
  await mount('/hod/complaints/1',{role:'hod',hodItems:[{id:1,title:'Synthetic complaint',complaint_code:'UV-TIMES',
    status:'submitted',screening:'eligible',escalated_at:'2026-12-18T12:00:00Z',created_at:'2026-12-16T12:00:00Z'}]});
  assert.match(text(),/Escalated on/);
  await unmount();
});

test("live bell handles read, dismiss, reconnect and duplicate snapshots", async (t) => {
  await mount("/account");
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let bell = document.querySelector(".student-bell");
  assert.equal(bell.getAttribute("aria-label"), "Notifications, 1 unread");
  await click(bell);
  const extra = { id: 2, complaint_id: 71, title: "Assigned live", message: "Assigned to a department", updated_at: "2026-12-17T12:00:00Z" };
  model.events.unshift(extra);
  await act(async () => model.sockets.at(-1).deliver([extra, extra, ...model.events]));
  assert.equal(document.querySelectorAll(".student-notification-list li").length, 2);
  assert.match(text(), /Assigned live/);
  await click(document.querySelector('[aria-label="Mark notification 2 as read"]'));
  assert.equal(bell.getAttribute("aria-label"), "Notifications, 1 unread");
  await click(document.querySelector('[aria-label="Dismiss notification 2"]'));
  assert.doesNotMatch(document.querySelector(".notification-popup").textContent, /Assigned live/);
  await act(async () => model.sockets.at(-1).deliver(model.events));
  assert.equal(document.querySelectorAll(".student-notification-list li").length, 1);
  const missed = { ...extra, id: 3, title: "Missed while disconnected" };
  model.events.unshift(missed);
  await act(async () => model.sockets.at(-1).onclose({ code: 1006 }));
  await act(async () => t.mock.timers.tick(1000));
  assert.match(text(), /Missed while disconnected/);
  assert.equal(document.querySelectorAll(".student-notification-list li").length, 2);
  await unmount();
  t.mock.timers.reset();
});

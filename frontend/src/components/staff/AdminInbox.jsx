import { useEffect, useRef, useState } from "react";
import {
  Link, Navigate, Route, Routes, useLocation, useNavigate, useParams, useSearchParams,
} from "react-router-dom";
import RoleGate from "./RoleGate.jsx";
import UetLogo from "../UetLogo.jsx";
import SignOutButton from "../SignOutButton.jsx";
import RejectionDialog from "./RejectionDialog.jsx";
import DashboardRemovalDialog from "./DashboardRemovalDialog.jsx";
import AdminNotificationMenu from "./AdminNotificationMenu.jsx";
import CompactText from "../CompactText.jsx";
import InboxPagination from './InboxPagination.jsx';
import { INBOX_PAGE_SIZE } from '../../services/inboxPaging.js';
import AskUniVoice from "../AskUniVoice.jsx";
import NotFound from "../../pages/NotFound.jsx";
import { useAdminLive } from "../../services/useAdminLive.js";
import { useDebouncedSearch } from "../../services/useDebouncedSearch.js";
import "./adminInbox.css";
import StaffAccountSettings from '../../pages/accounts/StaffAccountSettings.jsx';
import StaffAccountNavigation from './StaffAccountNavigation.jsx';

const api = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
const inboxApi = "/api/admin-inbox/complaints";

async function request(path, { signal, method = "GET", body } = {}) {
  const response = await fetch(api + path, {
    method, signal, credentials: "include", cache: "no-store",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(typeof data?.detail === "string" ? data.detail : response.statusText);
    error.status = response.status;
    throw error;
  }
  return data;
}

function useAdminData(path, revision = 0, poll = false, keepPrevious = false) {
  const navigate = useNavigate();
  const [response, setResponse] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function load() {
      try {
        const data = await request(path, { signal: controller.signal });
        if (!controller.signal.aborted) setResponse({ path, revision, data });
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error.status === 401) navigate("/login?as=admin", { replace: true });
        else setResponse({ path, revision, error });
      } finally {
        if (poll && !controller.signal.aborted) timer = window.setTimeout(load, 15000);
      }
    }
    load();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [path, revision, poll, navigate]);

  return response && (response.path === path || keepPrevious)
    ? { ...response, refreshing: response.path !== path || response.revision !== revision } : {};
}

const date = (value) => value
  ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
  : "—";
const suffix = (params) => params.size ? "?" + params.toString() : "";
const inboxUrl = (params) => "/admin" + suffix(params);
const caseUrl = (id, params) => "/admin/complaints/" + id + suffix(params);

function useAdminParams() {
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    if (params.has("priority")) {
      const next = new URLSearchParams(params);
      next.delete("priority");
      setParams(next, { replace: true });
    }
  }, [params, setParams]);
  const clean = new URLSearchParams(params);
  clean.delete("priority");
  return [clean, setParams];
}

function Frame({ model, children, live }) {
  const navigate = useNavigate();
  const [error, setError] = useState("");
  async function logout() {
    setError("");
    try {
      await request("/api/auth/logout", { method: "POST" });
      navigate("/login?as=admin", { replace: true });
    } catch (failure) {
      setError(failure.message);
    }
  }
  return (
    <div className="uvi">
      <header className="uvi-header">
        <div className="uvi-brand"><UetLogo />{model.copy.brand}</div>
        <div className="uvi-account">
          <span>{model.user.email}</span>
          <AdminNotificationMenu live={live} />
          <SignOutButton onClick={logout} iconOnly />
        </div>
      </header>
      <main className="uvi-main">
        <StaffAccountNavigation role="admin" />
        {error && <p role="alert">{error}</p>}
        {children}
      </main>
    </div>
  );
}

function Feedback({ error }) {
  return error
    ? <p className="uvi-feedback" role="alert">{error.message}</p>
    : <p className="uvi-feedback" role="status">Loading…</p>;
}

function Filters({ copy, params, onChange }) {
  return (
    <form className="uvi-filters" onSubmit={event => event.preventDefault()}>
      <label>{copy.search}<input type="search" name="q" maxLength={100} value={params.get("q") ?? ""} onChange={event => onChange(event.target.value)} /></label>
    </form>
  );
}

function ComplaintDate({ value }) {
  if (!value) return "—";
  const timestamp = new Date(value);
  return <time className="uvi-list-date" dateTime={value}>
    <span>{timestamp.toLocaleDateString(undefined, { dateStyle: "medium" })}</span>
    <small>{timestamp.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hour12: false })}</small>
  </time>;
}

function Inbox() {
  const [params, setParams] = useAdminParams();
  const navigate = useNavigate();
  const [revision, setRevision] = useState(0);
  const [selection, setSelection] = useState([]);
  const [rejecting, setRejecting] = useState(false);
  const [removing, setRemoving] = useState(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const search = useDebouncedSearch(params.get("q") || "");
  const live = useAdminLive(() => {
    if (!busy && !rejecting && !removing && !selection.length) setRevision(value => value + 1);
  });
  const listParams = new URLSearchParams(params);
  listParams.set('limit', String(INBOX_PAGE_SIZE));
  if (search) listParams.set("q", search); else listParams.delete("q");
  listParams.delete("department");
  if (!["all", "escalated", "resolved", "rejected"].includes(listParams.get("tab") || "all")) listParams.delete("tab");
  const { data, error, refreshing } = useAdminData(inboxApi + suffix(listParams), revision, false, true);
  if (!data) return <Feedback error={error} />;

  const { copy, items, tabs, limit, offset, total } = data;
  const tab = listParams.get("tab") ?? "all";
  const read = params.get("read") ?? "all";
  const eligible = items.filter((item) => item.can_select ?? item.can_screen).map((item) => item.id);
  const selected = selection.filter((id) => eligible.includes(id));
  const allSelected = eligible.length > 0 && selected.length === eligible.length;
  const locked = busy || rejecting || !!removing;
  const decisionReady = !refreshing && selected.length > 0 && selected.every(id => items.find(item => item.id === id)?.can_screen);

  function change(values, nextOffset = 0) {
    setSelection([]);
    setFeedback(null);
    const next = new URLSearchParams(params);
    next.delete("department");
    if (!["all", "escalated", "resolved", "rejected"].includes(next.get("tab") || "all")) next.delete("tab");
    Object.entries({ ...values, offset: nextOffset || "" }).forEach(([key, value]) => {
      if (value) next.set(key, String(value));
      else next.delete(key);
    });
    setParams(next);
  }

  async function screen(action, note = "") {
    if (busy || !decisionReady) return;
    setBusy(true);
    setFeedback(null);
    try {
      const result = await request("/api/admin-inbox/screening", {
        method: "POST", body: { action, note, complaint_ids: selected },
      });
      setFeedback({ text: result.message });
      live.invalidateCounts();
      setSelection([]);
      setRejecting(false);
      setRevision((value) => value + 1);
    } catch (failure) {
      if (failure.status === 401) navigate("/login?as=admin", { replace: true });
      else setFeedback({ text: failure.message, error: true });
    } finally {
      setBusy(false);
    }
  }

  async function removeFromDashboard() {
    if (busy || !removing) return;
    setBusy(true);
    setFeedback(null);
    try {
      const result = await request(`${inboxApi}/${removing.id}/dashboard-removal`, { method: "POST" });
      live.invalidateCounts();
      setRemoving(null);
      setSelection(current => current.filter(id => id !== removing.id));
      setFeedback({ text: result.message });
      setRevision(value => value + 1);
    } catch (failure) {
      setFeedback({ text: failure.message, error: true });
    } finally {
      setBusy(false);
    }
  }

  const context = new URLSearchParams(listParams);
  if (offset) context.set("offset", String(offset));
  else context.delete("offset");

  return (
    <Frame model={data} live={live}>
      <h1>{copy.heading}</h1>
      {refreshing && <small role="status">Updating complaints…</small>}
      <div className="uvi-tabs" role="group" aria-label={copy.heading}>
        {tabs.map((item) => (
          <button type="button" key={item.id} aria-pressed={tab === item.id} disabled={locked}
            onClick={() => change({ tab: item.id === "all" ? "" : item.id })}>
            {item.label}<span>{live.counts?.[item.id] ?? item.count}</span>
          </button>
        ))}
      </div>
      <div className="uvi-list-tools">
        <fieldset className="uvi-filter-fieldset" disabled={locked}>
          <Filters copy={copy} params={params} onChange={q => change({ q })} />
        </fieldset>
        <div className="uvi-list-controls">
          <div className="uvi-read-filters" role="group" aria-label={copy.read_filter}>
            {data.read_filters.map((filter) => <button type="button" key={filter.id}
              disabled={locked} aria-pressed={read === filter.id}
              onClick={() => change({ read: filter.id === "all" ? "" : filter.id })}>
              {filter.label}
            </button>)}
          </div>
          <div className="uvi-actions">
            {selected.length > 0 && <span>{selected.length} {copy.selected}</span>}
            <button type="button" className="uvi-primary" disabled={locked || !decisionReady}
              onClick={() => screen("approve")}>{copy.accept}</button>
            <button type="button" disabled={locked || !decisionReady}
              onClick={() => { setFeedback(null); setRejecting(true); }}>{copy.reject}</button>
          </div>
        </div>
      </div>
      {selected.length > 0 && !decisionReady && <p>Open and acknowledge every selected complaint before accepting or rejecting.</p>}
      {rejecting && <RejectionDialog title={`${selected.length} selected complaint(s)`} pending={busy} error={feedback?.error ? feedback.text : ""}
        complaints={items.filter(item => selected.includes(item.id)).map(item => ({ ...item,
          text: item.description || item.title, detailsUrl: caseUrl(item.id, context) + "#complaint-description" }))}
        onMore={item => { setRejecting(false); setFeedback(null); navigate(item.detailsUrl); }}
        onConfirm={reason => screen("reject", reason)} onCancel={() => setRejecting(false)} />}
      {removing && <DashboardRemovalDialog complaint={removing} pending={busy} error={feedback?.error ? feedback.text : ""}
        onConfirm={removeFromDashboard} onCancel={() => { setRemoving(null); setFeedback(null); }} />}
      {feedback && <p className={feedback.error ? "uvi-feedback uvi-error" : "uvi-success"}
        role={feedback.error ? "alert" : "status"}>{feedback.text}</p>}
      <div className="uvi-table uvi-admin-table">
        {items.length ? <table>
          <colgroup><col className="uvi-col-select" /><col className="uvi-col-code" /><col /><col className="uvi-col-status" /><col className="uvi-col-date" /><col className="uvi-col-actions" /></colgroup>
          <thead><tr>
            <th scope="col" className="uvi-selection">
              <input type="checkbox" aria-label={copy.select_page}
                checked={allSelected} disabled={locked || !eligible.length}
                ref={(input) => { if (input) input.indeterminate = !allSelected && selected.length > 0; }}
                onChange={(event) => setSelection(event.target.checked ? eligible : [])} />
            </th>
            {["tracking", "complaint", "status", "date_time"]
              .map((key) => <th key={key} scope="col">{copy[key]}</th>)}
            <th scope="col">Actions</th>
          </tr></thead>
          <tbody>{items.map((item) => <tr key={item.id} className={`${item.is_read ? "" : "uvi-unread"} ${live.arrivals.includes(item.id) ? "uvi-new-arrival" : ""}`}>
            <td className="uvi-selection"><input type="checkbox"
              aria-label={`${copy.select_complaint} ${item.complaint_code}`}
              checked={selected.includes(item.id)} disabled={locked || !(item.can_select ?? item.can_screen)}
              onChange={(event) => {
                const checked = event.target.checked;
                setSelection(checked ? [...selected, item.id] : selected.filter((id) => id !== item.id));
              }} /></td>
            <td>{item.complaint_code}</td>
            <td className="uvi-list-title"><CompactText text={item.title} to={caseUrl(item.id, context)} />
              <small>{item.is_read ? copy.read : copy.unread}{item.is_anonymous ? ` · ${copy.anon}` : ""}</small></td>
            <td><span className="uvi-badge" data-status={item.status}>{item.status_label}</span>
              {item.escalated_at && <small>{copy.escalated}</small>}</td>
            <td><ComplaintDate value={item.created_at} /></td>
            <td><button type="button" disabled={locked || refreshing} onClick={() => { setFeedback(null); setRemoving(item); }}>Remove from dashboard</button></td>
          </tr>)}</tbody>
        </table> : <p>{copy.empty}</p>}
      </div>
      <InboxPagination offset={offset} limit={limit} total={total} disabled={locked || refreshing} onChange={page => change({}, page)} previous={copy.previous} next={copy.next} />
    </Frame>
  );
}

function CaseBody({ data, params, update, message, readError, live }) {
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const descriptionRef = useRef(null);
  const [descriptionFocus, setDescriptionFocus] = useState(0);
  const location = useLocation();
  useEffect(() => {
    if (descriptionFocus || location.hash === "#complaint-description") {
      descriptionRef.current?.scrollIntoView?.({ block: "start", behavior: "smooth" });
      descriptionRef.current?.focus({ preventScroll: true });
    }
  }, [descriptionFocus, location.hash]);
  const navigate = useNavigate();
  const { copy, position } = data;
  const acknowledge = data.actions.find(({ action }) => action === "acknowledge");
  const isDecision = ({ action }) => action === "approve" || action === "reject";
  const decisions = data.actions.filter(isDecision);
  const otherActions = data.actions.filter((action) =>
    action.action === "escalate");
  const answers = data.answers ?? [];
  const narrative = answers.find(({ field_key }) => field_key === "details");
  const extraAnswers = answers.filter(({ field_key, answer }) =>
    field_key !== "details" && !(field_key === "summary" && answer === data.title));

  async function save(action, note = "", value = "") {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      const result = await request(data.action_url, { method: "POST", body: { action, note, value } });
      setSelected(null);
      update(result.message);
    } catch (failure) {
      if (failure.status === 401) navigate("/login?as=admin", { replace: true });
      else setError(failure.message);
    } finally {
      setPending(false);
    }
  }

  function actionButtons(actions) {
    return <div className="uvi-actions">
      {actions.map((action) => (
        <button type="button" key={action.action}
          className={action.action === "acknowledge" ? "uvi-danger" : ["approve", "escalate"].includes(action.action) ? "uvi-primary" : ""}
          title={action.blocked_reason || undefined}
          disabled={pending || action.enabled === false || !!action.blocked_reason} onClick={() => {
            setError("");
            if (action.action === "reject") setSelected(action);
            else {
              setSelected(null);
              save(action.action);
            }
          }}>{action.label}</button>
      ))}
    </div>;
  }

  return <Frame model={data} live={live}>
    <nav className="uvi-case-nav" aria-label={copy.heading}>
      <Link to={inboxUrl(params)}>← {copy.heading}</Link>
      {position && <div>
        {position.previous_id && <Link aria-label={copy.previous} to={caseUrl(position.previous_id, params)}>←</Link>}
        <span>{position.position} / {position.total}</span>
        {position.next_id && <Link aria-label={copy.next} to={caseUrl(position.next_id, params)}>→</Link>}
      </div>}
    </nav>
    <div className="uvi-case-heading">
      <div>
        <small>{data.complaint_code} · {date(data.created_at)}</small>
        <h1>{copy.details || "Complaint details"}</h1>
        <div className="uvi-current-status">
          <span>{copy.current_status}</span>
          <span className="uvi-badge" data-status={data.status}>{data.status_label}</span>
        </div>
      </div>
      {decisions.length > 0 && actionButtons(decisions)}
    </div>
    {acknowledge && <p>First acknowledge this complaint, then accept or reject it.</p>}

    {(error || readError) && <p className="uvi-feedback uvi-error" role="alert">{error || readError}</p>}
    {message && <p className="uvi-success" role="status">{message}</p>}
    {selected?.action === "reject" && <RejectionDialog title={data.complaint_code} pending={pending} error={error}
      complaints={[{ id: data.id, complaint_code: data.complaint_code, text: narrative?.answer || data.description || data.title,
        detailsUrl: caseUrl(data.id, params) + "#complaint-description" }]}
      onMore={() => { setSelected(null); setError(""); setDescriptionFocus(value => value + 1); }}
      onConfirm={reason => save("reject", reason)} onCancel={() => { setSelected(null); setError(""); }} />}

    <section className="uvi-card" aria-label={copy.progress}>
      {(data.escalated_at || data.escalation_available_at) && <p className="uvi-escalation-time">
        {data.escalated_at ? <>Escalated on {date(data.escalated_at)}</> : <>Scheduled escalation: {date(data.escalation_available_at)}</>}
      </p>}
      <ol className="uvi-progress">
        {data.progress.map((step) => <li key={step.label}><strong>{step.label}</strong><small>{date(step.at)}</small></li>)}
      </ol>
    </section>

    <div className="uvi-case-grid">
      <aside className="uvi-card uvi-profile">
        <h2>{copy.filed_by}</h2>
        {data.is_anonymous ? <p>{copy.anonymous_student}</p> : data.submitter?.length ? (
          <dl className="uvi-profile-fields">
            {data.submitter.map((field) => <div key={field.key}>
              <dt>{field.label}</dt><dd>{field.value || copy.not_provided}</dd>
            </div>)}
          </dl>
        ) : <p>{copy.unknown_student}</p>}
        {acknowledge && <div className="uvi-acknowledge">{actionButtons([acknowledge])}</div>}
      </aside>

      <div className="uvi-case-stack">
        <section className="uvi-card uvi-case-copy" id="complaint-description" ref={descriptionRef} tabIndex={-1}>
          <h2>{copy.details}</h2>
          <p className="uvi-case-meta">{data.screening_label}</p>
          {data.title && !String(narrative?.answer || data.description || "").replace(/\s+/g, " ").includes(data.title.replace(/\s+/g, " ")) && <p className="uvi-subject">{data.title}</p>}
          {narrative?.answer ? (
            <div className="uvi-narrative"><h3>{copy.description}</h3><p>{String(narrative.answer)}</p></div>
          ) : <p>{data.description}</p>}
          {extraAnswers.length > 0 && <dl className="uvi-answer-fields">
            {extraAnswers.map((answer) => <div key={answer.field_key}>
              <dt>{answer.question}</dt>
              <dd>{Array.isArray(answer.answer) ? answer.answer.join(", ") : String(answer.answer ?? "")}</dd>
            </div>)}
          </dl>}
          {data.attachments?.length > 0 && <div className="uvi-evidence">
            <h3>{copy.evidence}</h3>
            <ul>{data.attachments.map((file) =>
              <li key={file.id}><a href={api + file.preview_url}>{file.filename}</a></li>)}</ul>
          </div>}
        </section>
        {otherActions.length > 0 && <section className="uvi-card">
          <h2>{copy.actions}</h2>
          {actionButtons(otherActions)}
          {otherActions.some(action => action.action === "escalate") && <p className="uvi-escalation-time">
            {data.escalation_available_at ? <>Escalation available from {date(data.escalation_available_at)}.</>
              : "Accept this complaint to schedule escalation."}
            {' '}Accepted complaints escalate automatically; no manual action is required.
          </p>}
          {otherActions.filter(action => action.blocked_reason).map(action => <p role="status" key={action.action}>{action.blocked_reason}</p>)}
        </section>}
      </div>
    </div>
    {data.staff_history.length > 0 && <section className="uvi-card uvi-case-copy">
      <h2>{copy.history}</h2>
      <ul className="uvi-history">{data.staff_history.map((item) => <li key={item.id}>
        <strong>{item.label}</strong><small>{date(item.created_at)}</small><p>{item.note}</p>
      </li>)}</ul>
    </section>}
  </Frame>;
}

function ComplaintCase() {
  const { id } = useParams();
  const [params] = useAdminParams();
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState("");
  const live = useAdminLive();
  const context = new URLSearchParams(params);
  context.delete("offset");
  const casePath = inboxApi + "/" + encodeURIComponent(id);
  const { data, error } = useAdminData(casePath + suffix(context), revision, true);

  if (!data) return <Feedback error={error} />;
  return <CaseBody key={revision} data={data} params={params} live={live} message={message} update={(text) => {
    setMessage(text);
    setRevision((value) => value + 1);
  }} />;
}

function KeyedCase() {
  const { id } = useParams();
  return <ComplaintCase key={id} />;
}

function LegacyInbox() {
  const [params] = useAdminParams();
  return <Navigate to={inboxUrl(params)} replace />;
}

function AdminAccount() {
  const {data,error}=useAdminData('/api/auth/me');
  const live=useAdminLive();
  if(!data)return <Feedback error={error} />;
  return <Frame model={{user:data.user,copy:{brand:'UniVoice'}}} live={live}><StaffAccountSettings role="admin" /></Frame>;
}

export default function AdminInbox() {
  return <RoleGate role="admin"><>
    <Routes>
      <Route index element={<Inbox />} />
      <Route path="complaints" element={<LegacyInbox />} />
      <Route path="complaints/:id" element={<KeyedCase />} />
      <Route path="account" element={<AdminAccount />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
    <AskUniVoice />
  </></RoleGate>;
}

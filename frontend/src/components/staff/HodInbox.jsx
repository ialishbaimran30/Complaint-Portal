import { useEffect, useState } from "react";
import { Link, Route, Routes, useNavigate, useParams, useSearchParams } from "react-router-dom";
import NotFound from "../../pages/NotFound.jsx";
import RoleGate from "./RoleGate.jsx";
import UetLogo from "../UetLogo.jsx";
import CompactText from "../CompactText.jsx";
import InboxPagination from './InboxPagination.jsx';
import { INBOX_PAGE_SIZE } from '../../services/inboxPaging.js';
import SignOutButton from "../SignOutButton.jsx";
import AskUniVoice from "../AskUniVoice.jsx";
import AdminNotificationMenu from "./AdminNotificationMenu.jsx";
import { useHodLive } from "../../services/useHodLive.js";
import { useDebouncedSearch } from "../../services/useDebouncedSearch.js";
import "./adminInbox.css";
import "./hodInbox.css";
import StaffAccountSettings from '../../pages/accounts/StaffAccountSettings.jsx';
import StaffAccountNavigation from './StaffAccountNavigation.jsx';

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
const HOD_API = "/api/hod-inbox";
const formatDate = at => at ? new Date(at).toLocaleString() : "—";
const suffix = params => params.size ? `?${params}` : "";
const complaintPath = (id, params) => `/hod/complaints/${id}${suffix(params)}`;

async function request(path, { signal, method = "GET", body } = {}) {
  const response = await fetch(API_URL + path, {
    signal, method, credentials: "include", cache: "no-store",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(typeof result?.detail === "string" ? result.detail : response.statusText);
    error.status = response.status;
    throw error;
  }
  return result;
}

function useData(path, revision = 0, keepPrevious = false) {
  const navigate = useNavigate();
  const [response, setResponse] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    request(path, { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setResponse({ path, revision, data });
    }).catch(error => {
      if (controller.signal.aborted) return;
      if (error.status === 401) navigate("/login?as=hod", { replace: true });
      else setResponse({ path, revision, error });
    });
    return () => controller.abort();
  }, [path, revision, navigate]);
  return response && (response.path === path || keepPrevious)
    ? { ...response, refreshing: response.path !== path || response.revision !== revision } : {};
}

function useHodParams() {
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    if (params.has("department") || params.has("priority")) {
      const next = new URLSearchParams(params);
      next.delete("department");
      next.delete("priority");
      setParams(next, { replace: true });
    }
  }, [params, setParams]);
  const clean = new URLSearchParams(params);
  clean.delete("department");
  clean.delete("priority");
  return [clean, setParams];
}

function Feedback({ error }) {
  return <p className="uvi-feedback" role={error ? "alert" : "status"}>{error?.message || "Loading..."}</p>;
}

function Workspace() {
  const navigate = useNavigate();
  const { data, error } = useData(HOD_API + "/workspace");
  const [logoutError, setLogoutError] = useState("");
  const [revision, setRevision] = useState(0);
  const live = useHodLive(() => setRevision(value => value + 1));
  if (!data) return <Feedback error={error} />;
  async function logout() {
    setLogoutError("");
    try {
      await request("/api/auth/logout", { method: "POST" });
      navigate("/login?as=hod", { replace: true });
    } catch (failure) { setLogoutError(failure.message); }
  }
  return <div className="uvi">
    <header className="uvi-header">
      <div className="uvi-brand"><UetLogo />{data.copy.brand}</div>
      <div className="uvi-account"><span>{data.email}</span>
        <AdminNotificationMenu live={live} portal="hod" /><SignOutButton onClick={logout} iconOnly />
      </div>
    </header>
    <main className="uvi-main">
      <StaffAccountNavigation role="hod" />
      {logoutError && <p role="alert">{logoutError}</p>}
      <Routes>
        <Route index element={<ComplaintInbox copy={data.copy} live={live} revision={revision} />} />
        <Route path="complaints/:id" element={<CasePage copy={data.copy} liveRevision={revision} onChanged={live.invalidateCounts} />} />
        <Route path="account" element={<StaffAccountSettings role="hod" />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </main>
  </div>;
}

function ComplaintInbox({ copy, live, revision }) {
  const [params, setParams] = useHodParams();
  const search = useDebouncedSearch(params.get("q") || "");
  const listParams = new URLSearchParams(params);
  listParams.set('limit', String(INBOX_PAGE_SIZE));
  if (search) listParams.set("q", search); else listParams.delete("q");
  const { data, error, refreshing } = useData(HOD_API + "/complaints" + suffix(listParams), revision, true);
  if (!data) return <Feedback error={error} />;
  const { items, tabs, offset, limit, total } = data;
  const tab = params.get("tab") || "all", read = params.get("read") || "all";
  function filter(changes, page = 0) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries({ ...changes, offset: page })) {
      if (value) next.set(key, String(value)); else next.delete(key);
    }
    setParams(next);
  }
  const context = new URLSearchParams(listParams);
  if (offset) context.set("offset", String(offset)); else context.delete("offset");
  return <>
    <h1>{copy.heading}</h1>
    {refreshing && <small role="status">Updating complaints...</small>}
    <div className="uvi-tabs" role="group" aria-label={copy.heading}>
      {tabs.map(item => <button type="button" key={item.id} aria-pressed={tab === item.id}
        onClick={() => filter({ tab: item.id === "all" ? "" : item.id })}>
        {item.label}<span>{live.counts?.[item.id] ?? item.count}</span>
      </button>)}
    </div>
    <div className="uvi-list-tools">
      <form className="uvi-filters" onSubmit={event => event.preventDefault()}>
        <label>{copy.search}<input name="q" type="search" maxLength={100} value={params.get("q") || ""}
          onChange={event => filter({ q: event.target.value })} /></label>
      </form>
      <div className="uvi-read-filters" role="group" aria-label="Read status">
        {(data.read_filters || [{ id: "all", label: "All" }, { id: "read", label: "Read" }, { id: "unread", label: "Unread" }]).map(item =>
          <button type="button" key={item.id} aria-pressed={read === item.id}
            onClick={() => filter({ read: item.id === "all" ? "" : item.id })}>{item.label}</button>)}
      </div>
    </div>
    <div className="uvi-table uvi-hod-table">
      {items.length ? <table>
        <colgroup><col className="uvi-col-code" /><col /><col className="uvi-col-status" /><col className="uvi-col-date" /></colgroup>
        <thead><tr>{["tracking", "complaint", "status", "received"].map(key => <th key={key} scope="col">{copy[key]}</th>)}</tr></thead>
        <tbody>{items.map(item => <tr key={item.id} className={item.is_read ? "" : "uvi-unread"}>
          <td>{item.complaint_code}</td>
          <td className="uvi-list-title"><CompactText text={item.title} to={complaintPath(item.id, context)} />
            <small>{item.is_read ? "Read" : "Unread"}</small></td>
          <td><Status item={item} /></td>
          <td><time dateTime={item.created_at}>{formatDate(item.created_at)}</time></td>
        </tr>)}</tbody>
      </table> : <p>{copy.empty}</p>}
    </div>
    <InboxPagination offset={offset} limit={limit} total={total} disabled={refreshing} onChange={page => filter({}, page)} previous={copy.previous} next={copy.next} />
  </>;
}

function Status({ item }) {
  const label = item.status_label || item.status;
  return <div className="uvi-hod-status">
    <span className="uvi-badge" data-status={label === "Escalated" ? "escalated" : item.status}>{label}</span>
    {item.escalated_at && label !== "Escalated" && item.status !== "resolved" && <small>Escalated</small>}
  </div>;
}

function HodActions({ item, onSaved, refreshing }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const actions = (item.available_actions || []).filter(action => ["in_progress", "resolve"].includes(action.action));
  if (!actions.length) return null;
  async function act(action) {
    if (busy || refreshing) return;
    setBusy(true); setError("");
    try {
      const result = await request(item.action_url, { method: "POST", body: { action } });
      onSaved(result.message);
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }
  return <section className="uvi-card"><h2>Complaint actions</h2>
    <div className="uvi-actions">{actions.map(action => <button key={action.action} type="button"
      className={action.action === "resolve" ? "uvi-danger" : "uvi-primary"}
      disabled={busy || refreshing || action.enabled === false} onClick={() => act(action.action)}>
      {action.action === "resolve" ? "Resolve Complaint" : "Mark In Progress"}
    </button>)}</div>
    {error && <p role="alert" className="uvi-error">{error}</p>}
  </section>;
}

function CasePage({ copy, liveRevision, onChanged }) {
  const { id } = useParams();
  const [params] = useHodParams();
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState(null);
  const { data: item, error, refreshing } = useData(`${HOD_API}/complaints/${encodeURIComponent(id)}`, `${liveRevision}:${revision}`);
  if (!item) return <Feedback error={error} />;
  const answers = item.answers || [];
  const fields = answers.filter(({ field_key, answer }) => field_key !== "summary" || answer !== item.title);
  return <>
    <nav className="uvi-case-nav"><Link to={`/hod${suffix(params)}`}>← {copy.back}</Link></nav>
    <div className="uvi-case-heading">
      <div><small>{item.complaint_code} · {formatDate(item.created_at)}</small><h1>{copy.details}</h1><Status item={item} /></div>
    </div>
    {message?.id === id && <p className="uvi-success" role="status">{message.text}</p>}
    <section className="uvi-card" aria-label={copy.progress}>
      {(item.escalated_at || item.escalation_available_at) && <p className="uvi-escalation-time">
        {item.escalated_at ? <>Escalated on {formatDate(item.escalated_at)}</> : <>Scheduled escalation: {formatDate(item.escalation_available_at)}</>}
      </p>}
      <ol className="uvi-progress">{(item.progress || []).map(step => <li key={step.label}><strong>{step.label}</strong><small>{formatDate(step.at)}</small></li>)}</ol>
    </section>
    <div className="uvi-case-grid">
      <aside className="uvi-card uvi-profile"><h2>{copy.case_info}</h2>
        <dl className="uvi-profile-fields">
          <div><dt>{copy.tracking}</dt><dd>{item.complaint_code}</dd></div>
          <div><dt>{copy.received}</dt><dd>{formatDate(item.created_at)}</dd></div>
        </dl>{item.is_anonymous && <p>{copy.anonymous}</p>}
      </aside>
      <div className="uvi-case-stack">
        <section className="uvi-card uvi-case-copy"><h2>{copy.details}</h2>
          {item.title && !String(item.description || "").includes(item.title) && <p className="uvi-subject">{item.title}</p>}
          {answers.length === 0 && <p>{item.description}</p>}
          {fields.length > 0 && <dl className="uvi-answer-fields">{fields.map(field => <div key={field.field_key}>
            <dt>{field.question}</dt><dd>{Array.isArray(field.answer) ? field.answer.join(", ") : String(field.answer || "")}</dd>
          </div>)}</dl>}
          {item.attachments?.length > 0 && <div className="uvi-evidence"><h3>{copy.evidence}</h3><ul>{item.attachments.map(file =>
            <li key={file.id}><a href={API_URL + file.preview_url}>{file.filename}</a></li>)}</ul></div>}
        </section>
        <HodActions key={`${id}:${revision}`} item={item} refreshing={refreshing} onSaved={text => {
          onChanged();
          setMessage({ id, text }); setRevision(value => value + 1);
        }} />
      </div>
    </div>
    <section className="uvi-card uvi-case-copy"><h2>{copy.history}</h2>
      {item.staff_history?.length ? <ul className="uvi-history">{item.staff_history.map(event => <li key={event.id}>
        <strong>{event.label}</strong><small>{formatDate(event.created_at)}</small><p>{event.note}</p>
      </li>)}</ul> : <p>{copy.no_history}</p>}
    </section>
  </>;
}

export default function HodInbox() {
  return <RoleGate role="hod"><Workspace /><AskUniVoice /></RoleGate>;
}

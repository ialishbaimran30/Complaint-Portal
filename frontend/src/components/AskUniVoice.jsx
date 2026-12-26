import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import UetLogo from "./UetLogo.jsx";
import WordLimitedTextarea from "./WordLimitedTextarea.jsx";
import { wordLimitError } from "../services/textLimits.js";
import "./askUniVoice.css";
import useDraggableLauncher from '../services/useDraggableLauncher.js';

const api = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export default function AskUniVoice() {
  const [config, setConfig] = useState(null);
  const [configAttempt, setConfigAttempt] = useState(0);
  const [open, setOpen] = useState(false);
  const [language, setLanguage] = useState("auto");
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const launcher = useRef(null);
  const floating=useDraggableLauncher(launcher);
  const panel = useRef(null);
  const log = useRef(null);
  const active = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    fetch(api + "/api/assistant/config", { credentials: "include", signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error("Ask UniVoice is unavailable. Please try again later.");
        const data = await response.json();
        if (!controller.signal.aborted) setConfig(data);
      }).catch(failure => { if (!controller.signal.aborted) setError(failure.message); });
    return () => { controller.abort(); active.current?.abort(); };
  }, [configAttempt]);
  useEffect(() => {
    if (open) panel.current?.querySelector("textarea")?.focus();
  }, [open]);
  useEffect(() => {
    log.current?.lastElementChild?.scrollIntoView?.({ block: "nearest" });
  }, [messages, busy]);
  function close() {
    active.current?.abort();
    setBusy(false); setOpen(false);
    launcher.current?.focus();
  }
  async function send(text) {
    if (busy || !text.trim() || wordLimitError(text)) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true); setError(""); setDraft("");
    setMessages(previous => [...previous.slice(-18), { role: "user", text }]);
    try {
      const response = await fetch(api + "/api/assistant/ask", { method: "POST", credentials: "include", signal: controller.signal,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message: text, language }) });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Ask UniVoice could not answer. Please retry.");
      if (!controller.signal.aborted) setMessages(previous => [...previous, { role: "assistant", text: data.answer,
        links: data.links || [], source: data.source, sources: data.sources || [] }]);
    } catch (failure) {
      if (!controller.signal.aborted) { setError(failure instanceof TypeError ? "Cannot reach Ask UniVoice. Please retry." : failure.message); setDraft(text); }
    } finally {
      if (active.current === controller) setBusy(false);
    }
  }
  if (config?.enabled === false) return null;
  return <div className="ask-univoice" style={floating.style} onKeyDown={event => {
    if (event.key === "Escape" && open) { event.stopPropagation(); close(); }
  }}>
    <button ref={launcher} type="button" className="ask-launcher" aria-expanded={open} aria-controls="ask-univoice-panel"
      aria-label="Ask UniVoice" title="Ask UniVoice — drag to move" {...floating.handlers} onClick={() => {if(floating.allowClick()) {if(open)close();else setOpen(true);}}}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M4 4h16v12H9l-5 4V4Z" /><path d="M8 8h8M8 12h5" /></svg>
      Ask UniVoice
    </button>
    {open && <section ref={panel} style={floating.panel} id="ask-univoice-panel" className="ask-panel" role="dialog" aria-modal="false" aria-labelledby="ask-title">
      <header><div><UetLogo className="ask-logo" /><h2 id="ask-title">Ask UniVoice</h2><small>Read-only help and tracking</small></div>
        <button type="button" aria-label="Close Ask UniVoice" onClick={close}>×</button>
      </header>
      <label className="ask-language">Language<select value={language} onChange={event => setLanguage(event.target.value)}>
        <option value="auto">English / Roman Urdu (auto)</option><option value="en">English</option><option value="ur">Roman Urdu</option>
      </select></label>
      <div className="ask-log" role="log" aria-label="Ask UniVoice conversation" aria-live="polite" aria-relevant="additions" ref={log}>
        {!messages.length && <p>Ask for step-by-step portal help, or give a complaint tracking ID. Complaint lookups work even when local AI is offline.</p>}
        {messages.map((message, index) => <article key={index} className={`ask-message ask-${message.role}`}>
          <strong>{message.role === "user" ? "You" : "UniVoice"}</strong><p>{message.text}</p>
          {message.links?.length > 0 && <ul>{message.links.filter(link => /^\/(?!\/)/.test(link.path)).map(link => <li key={link.path}>
            <Link to={link.path} onClick={close}>{link.label}</Link>
          </li>)}</ul>}
          {message.source && <small>{message.source === "database" ? "Database lookup" : message.source === "local_rag" ? "Local guide assistant" : "Built-in guide"}
            {message.sources?.length > 0 && ` · ${message.sources.join(", ")}`}</small>}
        </article>)}
        {busy && <p role="status">Finding your answer…</p>}
      </div>
      <div className="ask-quick" aria-label="Quick actions">{config?.quick_actions?.map(action => <button key={action.en} type="button" disabled={busy}
        onClick={() => send(language === "ur" ? action.ur : action.en)}>{language === "ur" ? action.ur : action.en}</button>)}</div>
      {error && <p role="alert" className="ask-error">{error}</p>}
      {!config && !error && <p role="status">Connecting Ask UniVoice…</p>}
      {!config && error && <button type="button" onClick={() => { setError(""); setConfigAttempt(value => value + 1); }}>Retry connection</button>}
      <form onSubmit={event => { event.preventDefault(); send(draft); }}>
        <label>Your question<WordLimitedTextarea label="Question" name="assistant_question" value={draft} onChange={event => setDraft(event.target.value)}
          rows={2} maxLength={1000} required disabled={busy} placeholder="Ask in English or Roman Urdu…" /></label>
        <div className="ask-actions"><button type="submit" disabled={busy || !config || !draft.trim() || !!wordLimitError(draft)}>Send</button>
          {busy && <button type="button" onClick={() => { active.current?.abort(); setBusy(false); }}>Cancel</button>}
        </div>
      </form>
    </section>}
  </div>;
}

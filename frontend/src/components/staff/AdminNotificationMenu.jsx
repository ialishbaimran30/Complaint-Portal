import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import CompactText from "../CompactText.jsx";

export default function AdminNotificationMenu({ live, portal = "admin" }) {
  const [open, setOpen] = useState(false);
  const container = useRef(null);
  const bell = useRef(null);
  const notifications = live?.notifications ?? live?.items ?? [];
  const unread = notifications.filter(item => !item.is_read);
  useEffect(() => {
    if (!open) return;
    function outside(event) {
      if (!container.current?.contains(event.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  return <div className="uvi-notifications" ref={container} onKeyDown={event => {
    if (event.key === "Escape") { setOpen(false); bell.current?.focus(); }
  }}>
    <button ref={bell} type="button" className="uvi-bell" aria-label={`Notifications${unread.length ? `, ${unread.length} unread` : ""}`}
      title="Notifications" aria-expanded={open} aria-controls={`${portal}-notifications`} onClick={() => setOpen(value => !value)}>
      <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" />
      </svg>
      {unread.length > 0 && <span className="uvi-bell-count" aria-hidden="true">{unread.length}</span>}
    </button>
    {open && <section id={`${portal}-notifications`} className="uvi-notification-menu" aria-label="Complaint notifications">
      <h2>Notifications</h2><p role="status">{live?.status}</p>
      {unread.length ? <ul>{unread.map(item => <li key={item.notification_id || item.id}>
        <strong><Link to={`/${portal}/complaints/${item.id}`} onClick={() => setOpen(false)}>{item.complaint_code || `Complaint ${item.id}`}</Link></strong>
        {item.kind === 'routing' && <span>Routing needs attention</span>}
        {item.kind === 'escalation' && <span>{portal === 'admin' ? 'Complaint escalated to the assigned HOD' : 'Complaint escalated to your inbox'}</span>}
        <CompactText text={item.title || "New complaint received"} to={`/${portal}/complaints/${item.id}`} onClick={() => setOpen(false)} maxChars={120} lines={2} />
        {item.created_at && <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time>}
      </li>)}</ul> : <p>No unread notifications.</p>}
    </section>}
  </div>;
}

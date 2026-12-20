import { Link } from "react-router-dom";
import CompactText from "./CompactText.jsx";

export default function StudentNotificationMenu({ feed, onNavigate }) {
  return <section className="notification-popup" id="student-notifications" role="dialog" aria-label="Notifications">
    <div className="student-section-heading"><h2>Notifications</h2><small role="status">{feed.status}</small></div>
    {feed.error && <p role="alert">{feed.error}</p>}
    {feed.items.length ? <ul className="student-notification-list">
      {feed.items.map(item => <li key={item.id} className={item.is_read ? "" : "notification-unread"}>
        <CompactText text={item.title} to={`/complaint/${item.complaint_id}`} onClick={() => { feed.update(item.id, "read"); onNavigate(); }} />
        <CompactText text={item.message} to={`/complaint/${item.complaint_id}`} linked={false} maxChars={180} lines={2} onClick={() => { feed.update(item.id, "read"); onNavigate(); }} /><small>{new Date(item.updated_at).toLocaleString()}</small>
        <div className="notification-actions">
          {!item.is_read && <button type="button" onClick={() => feed.update(item.id, "read")} aria-label={`Mark notification ${item.id} as read`}>Mark as read</button>}
          <button type="button" onClick={() => feed.update(item.id, "dismiss")} aria-label={`Dismiss notification ${item.id}`}>Dismiss</button>
        </div>
      </li>)}
    </ul> : <p>No notifications.</p>}
    <Link to="/updates" onClick={onNavigate}>View full update history →</Link>
  </section>;
}

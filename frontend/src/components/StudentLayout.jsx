import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import StudentNotificationMenu from "./StudentNotificationMenu.jsx";
import { useStudentNotifications } from "../services/useStudentNotifications.js";
import UetLogo from "./UetLogo.jsx";
import SignOutButton from "./SignOutButton.jsx";
import AskUniVoice from "./AskUniVoice.jsx";
import { request } from "./staff/session.js";

export default function StudentLayout() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(true);
  const [notifications, setNotifications] = useState(false);
  const [profile, setProfile] = useState(null);
  const [error, setError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  const [toast, setToast] = useState(null);
  const feed = useStudentNotifications();

  useEffect(() => {
    const onSaved = (event) => {
      setProfile(event.detail);
      setToast({ message: "Changes saved successfully", expiresAt: Date.now() + 6000 });
    };
    window.addEventListener("univoice-profile-saved", onSaved);
    return () => window.removeEventListener("univoice-profile-saved", onSaved);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), Math.max(0, toast.expiresAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    const controller = new AbortController();
    const load = () => request("/api/account/profile", { signal: controller.signal })
      .then(({ profile: saved }) => { setProfile(saved); setError(""); })
      .catch((failure) => {
        if (controller.signal.aborted) return;
        if (failure.status === 401) navigate("/login", { replace: true });
        else setError(failure.message);
      });
    load();
    const refresh = event => { if (event.type === 'focus' || event.key === 'univoice-profile-refresh') load(); };
    window.addEventListener('focus', refresh);
    window.addEventListener('storage', refresh);
    return () => { controller.abort(); window.removeEventListener('focus', refresh); window.removeEventListener('storage', refresh); };
  }, [pathname, navigate]);

  async function logout() {
    setLoggingOut(true);
    try {
      await request("/api/auth/logout", { method: "POST" });
      sessionStorage.removeItem("univoice-submission");
      navigate("/login", { replace: true });
    } catch (failure) {
      setError(failure.message);
    } finally {
      setLoggingOut(false);
    }
  }

  return (
    <div className={`student-portal ${open ? "" : "student-sidebar-closed"}`} onKeyDown={event => { if (event.key === "Escape") setNotifications(false); }}>
      <header className="student-header">
        <div className="student-brand">
          <UetLogo className="student-uet-logo" />
          <span>UniVoice</span>
        </div>
        <div className="student-header-actions">
          <div className="student-profile-prompt">
            <span className="student-account-email">{profile?.email}</span>
            {profile && !profile.profile_complete && <NavLink className="profile-setup-popup" to="/account/edit">Set up your profile <span aria-hidden="true">→</span></NavLink>}
          </div>
          <div className="notification-wrapper">
            <button type="button" className="student-bell" aria-label={`Notifications, ${feed.unread_count} unread`} aria-expanded={notifications}
              aria-controls="student-notifications" onClick={() => setNotifications(!notifications)} onKeyDown={event => { if (event.key === "Escape") setNotifications(false); }}>
              <svg viewBox="0 0 24 24" width="23" height="23" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M9 21h6" /></svg>
              {feed.unread_count > 0 && <span className="student-unread-count" aria-hidden="true">{feed.unread_count}</span>}
            </button>
            {notifications && <StudentNotificationMenu feed={feed} onNavigate={() => setNotifications(false)} />}
          </div>
        </div>
      </header>
      <div className="student-sidebar-control">
        <button type="button" className="student-menu-toggle" aria-label={open ? "Close sidebar" : "Open sidebar"}
          aria-expanded={open} aria-controls="student-sidebar" onClick={() => setOpen(!open)}>
          <span aria-hidden="true">☰</span>
        </button>
      </div>
      <aside className="student-sidebar" id="student-sidebar" hidden={!open}>
        <nav aria-label="Student navigation">
          <NavLink to="/dashboard">Dashboard</NavLink>
          <NavLink to="/my-complaints">My Complaints</NavLink>
          <NavLink to="/account">My Account
            {profile && !profile.profile_complete && <span className="profile-required-dot" role="img" aria-label="Complete your required profile information" />}
          </NavLink>
        </nav>
        <SignOutButton className="student-logout" onClick={logout} pending={loggingOut} />
      </aside>
      <div className="student-main">
        {toast && <div className="student-toast" role="status"><span>{toast.message}</span><button type="button" aria-label="Dismiss success message" onClick={() => setToast(null)}>×</button></div>}
        {error && <p role="alert">{error}</p>}
        <Outlet />
      </div>
      <AskUniVoice />
    </div>
  );
}

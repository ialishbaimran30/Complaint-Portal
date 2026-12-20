import { Link } from "react-router-dom";
import UetLogo from "../components/UetLogo.jsx";
import { useApiData } from "../components/staff/staffData.jsx";

export default function NotFound() {
  const result = useApiData("/api/auth/me", 0, false);
  const user = result?.data?.user;
  return <main className="uet-not-found">
    <UetLogo />
    <h1>404 — Page Not Found</h1>
    <p>The page you requested could not be found.</p>
    {!result ? <p role="status">Checking your session…</p> :
      <Link to={user ? user.dashboard_path : "/"}>{user ? "Back to Dashboard" : "Back to Welcome"}</Link>}
    {result?.error && result.error.status !== 401 && <p role="alert">Unable to check your session. You can return to Welcome and try again.</p>}
  </main>;
}

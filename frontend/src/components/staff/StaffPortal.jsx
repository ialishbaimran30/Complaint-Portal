import { useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import ComplaintDetails from "./ComplaintDetails";
import ComplaintList from "./ComplaintList";
import RoleGate from "./RoleGate";
import { StaffDashboard, StaffNotifications } from "./StaffOverview";
import { LoadingState, useApiData } from "./staffData";
import { request } from "./session";
import "./staff.css";

function StaffWorkspace() {
  const navigate = useNavigate();
  const result = useApiData("/api/staff/workspace");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [logoutError, setLogoutError] = useState("");

  if (!result?.data) return <LoadingState result={result} />;

  const { brand, workspace, user, copy } = result.data;
  const complaintsPath = `${workspace.home_path}/complaints`;

  async function logout() {
    setLogoutError("");

    try {
      await request("/api/auth/logout", { method: "POST" });
      navigate("/login", { replace: true });
    } catch (error) {
      if (error.status === 401) navigate("/login", { replace: true });
      else setLogoutError(error.message);
    }
  }

  return (
    <div className="uv-staff">
      {sidebarOpen && (
        <aside className="uv-sidebar" id="uv-staff-sidebar">
          <div className="uv-brand">
            <span aria-hidden="true">{brand.mark}</span>
            {brand.name}
          </div>

          <nav aria-label={workspace.label}>
            {workspace.navigation.map((item) => (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.path === workspace.home_path}
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </aside>
      )}

      <main className="uv-workspace">
        <header className="uv-topbar">
          <button
            type="button"
            className="uv-menu-toggle"
            aria-label={copy.common.toggle_sidebar}
            aria-expanded={sidebarOpen}
            onClick={() => setSidebarOpen((value) => !value)}
          >
            ☰
          </button>

          <span>{workspace.label}</span>

          <div className="uv-user">
            <span>{user.email}</span>
            <button type="button" onClick={logout}>{copy.common.logout}</button>
          </div>
        </header>

        {logoutError && <p role="alert">{logoutError}</p>}

        <Routes>
          <Route
            index
            element={<StaffDashboard copy={copy} complaintsPath={complaintsPath} />}
          />
          <Route
            path="complaints"
            element={<ComplaintList copy={copy} complaintsPath={complaintsPath} />}
          />
          <Route
            path="complaints/:id"
            element={<ComplaintDetails copy={copy} complaintsPath={complaintsPath} />}
          />
          <Route path="notifications" element={<StaffNotifications copy={copy} />} />
          <Route path="*" element={<Navigate to={workspace.home_path} replace />} />
        </Routes>
      </main>
    </div>
  );
}

export default function StaffPortal({ role }) {
  return (
    <RoleGate role={role}>
      <StaffWorkspace />
    </RoleGate>
  );
}
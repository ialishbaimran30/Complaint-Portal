import { Navigate, Outlet } from "react-router-dom";
import { LoadingState, useApiData } from "./staffData";

export default function RoleGate({ role, children }) {
  const result = useApiData("/api/auth/me", 0, false);

  if (result?.error?.status === 401) {
    return <Navigate to="/login" replace />;
  }

  if (!result?.data) {
    return <LoadingState result={result} />;
  }

  const { user } = result.data;

  if (user.role !== role) {
    return <Navigate to={user.dashboard_path} replace />;
  }

  return children ?? <Outlet />;
}
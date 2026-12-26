import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import AdminInbox from "./components/staff/AdminInbox.jsx";
import "./App.css";
import "./uetTheme.css";
import "./student.css";
import "./typography.css";

import Welcome from "./pages/Welcome";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Dashboard from "./pages/Dashboard";
import GuidedComplaint from "./pages/GuidedComplaint";
import MyComplaints from "./pages/MyComplaints";
import ComplaintDetails from "./pages/ComplaintDetails";
import StudentLayout from "./components/StudentLayout";
import Account from "./pages/accounts/Account";
import EditProfile from "./pages/accounts/EditProfile";
import UpdateHistory from "./pages/UpdateHistory";
import RoleGate from "./components/staff/RoleGate.jsx";
import HodInbox from "./components/staff/HodInbox.jsx";
import NotFound from "./pages/NotFound.jsx";
import StudentRecovery from './pages/StudentRecovery.jsx';
export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Welcome />} />
        <Route path="/login" element={<Login />} />
        <Route path="/signup" element={<Signup />} />
        <Route path="/forgot-password" element={<StudentRecovery mode="forgot" />} />
        <Route path="/reset-password" element={<StudentRecovery mode="reset" />} />
        <Route path="/verify-backup-email" element={<StudentRecovery mode="verify" />} />
        <Route path="/staff/forgot-password" element={<StudentRecovery mode="forgot" staff />} />
        <Route path="/staff/reset-password" element={<StudentRecovery mode="reset" staff />} />
        <Route path="/staff/verify-email" element={<StudentRecovery mode="verify" staff />} />

        <Route element={<RoleGate role="student" />}>
          <Route element={<StudentLayout />}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/file-complaint" element={<GuidedComplaint />} />
            <Route path="/student" element={<Navigate to="/dashboard" replace />} />
            <Route path="/my-complaints" element={<MyComplaints />} />
            <Route path="/complaint/:id" element={<ComplaintDetails />} />
            <Route path="/account" element={<Account />} />
            <Route path="/account/edit" element={<EditProfile />} />
            <Route path="/updates" element={<UpdateHistory />} />
            {["/student/*", "/dashboard/*", "/file-complaint/*", "/my-complaints/*", "/complaint/*", "/account/*", "/updates/*"].map(path =>
              <Route key={path} path={path} element={<NotFound />} />)}
          </Route>
        </Route>

        <Route path="/admin/*" element={<AdminInbox />} />
        <Route path="/hod/*" element={<HodInbox />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </BrowserRouter>
  );
}

import { NavLink } from 'react-router-dom';
import '../../pages/accounts/staffAccount.css';

export default function StaffAccountNavigation({role}) {
  return <nav className="staff-account-tabs" aria-label={`${role.toUpperCase()} portal navigation`}>
    <NavLink to={`/${role}`} end>Dashboard</NavLink>
    <NavLink to={`/${role}/account`}>Account Settings</NavLink>
  </nav>;
}

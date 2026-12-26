import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { request } from '../../components/staff/session.js';
import UetLogo from '../../components/UetLogo.jsx';
import './staffAccount.css';

export default function StaffAccountSettings({ role }) {
  const navigate = useNavigate();
  const [account, setAccount] = useState(null);
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [passwords, setPasswords] = useState({ username:'', email:'' });
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const data = await request('/api/staff-account', { signal:controller.signal });
        if (!controller.signal.aborted) {setAccount(data.account);setError('');}
      } catch (failure) {
        if (controller.signal.aborted) return;
        if (failure.status === 401) navigate(`/login?as=${role}`, { replace:true });
        else setError(failure.message);
      }
    }
    load(); window.addEventListener('focus',load);
    return () => {controller.abort();window.removeEventListener('focus',load);};
  },[role,navigate,attempt]);
  async function save(event, kind, targetEmail) {
    event.preventDefault(); setError('');setMessage('');setBusy(kind);
    try {
      const body=kind==='username' ? {username:username.trim(),current_password:passwords.username}
        : {email:targetEmail || email.trim(),current_password:passwords.email};
      const data=await request(`/api/staff-account/${kind}`,{method:kind==='username'?'PATCH':'POST',body});
      setAccount(data.account);
      setPasswords(value=>({...value,[kind]:''}));
      if (data.delivery?.status==='failed') setError(data.delivery.message);
      else {setMessage(data.message);if(kind==='username')setUsername('');else setEmail('');}
      window.dispatchEvent(new CustomEvent('univoice-staff-account-saved',{detail:data.account}));
    } catch(failure) {setError(failure.message);}
    finally {setBusy('');}
  }
  if(!account) return <section className="staff-account" aria-busy={!error}>
    <p role={error?'alert':'status'}>{error || 'Loading account settings...'}</p>
    {error && <button type="button" onClick={()=>{setError('');setAttempt(value=>value+1);}}>Retry Account Settings</button>}
    <Link to={`/${role}`}>← Dashboard</Link></section>;
  return <section className="staff-account">
    <header className="staff-account-heading"><UetLogo /><div><h1>Account Settings</h1><p>Manage your {role.toUpperCase()} account securely.</p></div></header>
    {error && <p className="staff-account-error" role="alert">{error}</p>}
    {message && <p className="staff-account-success" role="status">{message}</p>}
    <section className="staff-account-card"><h2><span aria-hidden="true">◉</span> Account Information</h2>
      <dl><div><dt>Username</dt><dd>{account.username}</dd></div><div><dt>Registered Email</dt><dd>{account.email}</dd></div>
        <div><dt>Email verification</dt><dd>{account.email_verified?'Verified':'Verification required for password recovery'}</dd></div></dl>
      {account.pending_email && <p role="status">Verification pending for {account.pending_email}. Your current email remains active.</p>}
    </section>
    <div className="staff-account-grid">
      <section className="staff-account-card"><h2><span aria-hidden="true">✎</span> Change Username</h2>
        <form onSubmit={event=>save(event,'username')}>
          <label>Current username<input value={account.username} readOnly /></label>
          <label>New username<input name="username" value={username} onChange={event=>setUsername(event.target.value)} required minLength={3} maxLength={40} autoComplete="username" disabled={!!busy} /></label>
          <p className="staff-account-help">3–40 letters, digits, dots, underscores or hyphens. Usernames are stored in lowercase; continue signing in with email.</p>
          <label>Current password<input name="username_password" type="password" autoComplete="current-password" value={passwords.username} onChange={event=>setPasswords(value=>({...value,username:event.target.value}))} required maxLength={128} disabled={!!busy} /></label>
          <button disabled={!!busy}>{busy==='username'?'Saving...':'Save Changes'}</button>
        </form>
      </section>
      <section className="staff-account-card"><h2><span aria-hidden="true">✉</span> Change Email</h2>
        <form onSubmit={event=>save(event,'email')}>
          <label>Current email<input type="email" value={account.email} readOnly /></label>
          <label>New email<input name="email" type="email" autoComplete="email" value={email} onChange={event=>setEmail(event.target.value)} required maxLength={320} disabled={!!busy} /></label>
          <label>Current password<input name="email_password" type="password" autoComplete="current-password" value={passwords.email} onChange={event=>setPasswords(value=>({...value,email:event.target.value}))} required maxLength={128} disabled={!!busy} /></label>
          <p className="staff-account-help">Confirm the link sent to the new address. Changing your email signs out existing sessions after verification.</p>
          <button disabled={!!busy}>{busy==='email'?'Sending...':'Send Verification'}</button>
          {!account.email_verified && <button className="staff-account-secondary" type="button" disabled={!!busy || !passwords.email} onClick={event=>save(event,'email',account.email)}>Verify Current Email</button>}
          {account.pending_email && <button className="staff-account-secondary" type="button" disabled={!!busy || !passwords.email} onClick={event=>save(event,'email',account.pending_email)}>Resend Verification</button>}
        </form>
      </section>
    </div>
  </section>;
}

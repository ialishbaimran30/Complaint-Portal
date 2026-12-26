import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import UetLogo from '../components/UetLogo.jsx';
import './studentRecovery.css';

const API = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

export default function StudentRecovery({ mode, staff = false }) {
  const location = useLocation();
  const navigate = useNavigate();
  const requestedRole=new URLSearchParams(location.search).get('as');
  const role=staff?(requestedRole==='hod'?'hod':'admin'):'student';
  const login=staff?`/login?as=${role}`:'/login';
  const token = new URLSearchParams(location.hash.slice(1)).get('token') || '';
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [showPassword,setShowPassword]=useState(false);
  const [showConfirm,setShowConfirm]=useState(false);
  const titles = { forgot: 'Forgot your password?', reset: 'Reset your password', verify: staff?'Verify registered email':'Verify backup email' };
  async function submit(event) {
    event.preventDefault(); setError(''); setBusy(true);
    if (mode === 'reset' && password !== confirm) { setError('Passwords do not match.'); setBusy(false); return; }
    const endpoint = { forgot: 'forgot-password', reset: 'reset-password', verify: staff?'verify-email':'verify-backup' }[mode];
    const body = mode === 'forgot' ? { email } : mode === 'verify' ? { token } : { token, password, confirm_password: confirm };
    try {
      const response = await fetch(`${API}/api/${staff?'staff-account':'student-recovery'}/${endpoint}${staff?`?role=${role}`:''}`, { method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Please check your details or request a new link.');
      if (mode === 'reset') { navigate(staff?`${login}&reset=success`:'/login?reset=success', { replace: true }); return; }
      setMessage(result.message);
      if (mode === 'verify' && !staff) window.localStorage.setItem('univoice-profile-refresh', String(Date.now()));
    } catch (failure) { setError(failure instanceof TypeError ? 'Unable to connect. Please try again.' : failure.message); }
    finally { setBusy(false); }
  }
  return <main className="auth-page recovery-page">
    <section className="recovery-card"><Link to="/" className="recovery-brand"><UetLogo /><span>UniVoice</span></Link>
      {staff && <p className="recovery-role">{role.toUpperCase()} account</p>}<h1>{titles[mode]}</h1>
      {mode === 'forgot' && <p>{staff?'Enter your registered email. A reset link can only be sent once that address is verified.':'Enter your university email. A reset link can only be sent to your verified backup address.'}</p>}
      {mode === 'reset' && <p>Use 8–128 characters. Your {staff?'registered':'university'} email remains your sign-in identifier.</p>}
      {mode === 'verify' && <p>Confirm that you can access this {staff?'registered':'backup'} email. Opening this page alone makes no change.</p>}
      {message && <p role="status" className="recovery-success">{message}</p>}
      {error && <p role="alert" className="recovery-error">{error}</p>}
      {mode !== 'forgot' && !token && <p role="alert">This link is missing its token. Request a new link.</p>}
      {!(mode === 'verify' && message) && <form onSubmit={submit}>
        {mode === 'forgot' && <label>{staff?'Registered email':'University email'}<input type="email" autoComplete="username" required maxLength={320} disabled={busy}
          placeholder={staff?'you@uet.edu.pk':'2024ce71@student.uet.edu.pk'} value={email} onChange={event => setEmail(event.target.value)} /></label>}
        {mode === 'reset' && <>
          <label htmlFor="recovery-new-password">New password</label><div className="recovery-password"><input id="recovery-new-password" type={showPassword?'text':'password'} autoComplete="new-password" required minLength={8} maxLength={128} value={password} onChange={event => setPassword(event.target.value)} disabled={busy} /><button className="recovery-visibility" type="button" aria-label={showPassword?'Hide new password':'Show new password'} aria-pressed={showPassword} onClick={()=>setShowPassword(value=>!value)} disabled={busy}>{showPassword?'Hide':'Show'}</button></div>
          <label htmlFor="recovery-confirm-password">Confirm new password</label><div className="recovery-password"><input id="recovery-confirm-password" type={showConfirm?'text':'password'} autoComplete="new-password" required minLength={8} maxLength={128} value={confirm} onChange={event => setConfirm(event.target.value)} disabled={busy} /><button className="recovery-visibility" type="button" aria-label={showConfirm?'Hide confirm password':'Show confirm password'} aria-pressed={showConfirm} onClick={()=>setShowConfirm(value=>!value)} disabled={busy}>{showConfirm?'Hide':'Show'}</button></div>
        </>}
        <button disabled={busy || (mode !== 'forgot' && !token)}>{busy ? 'Please wait…' : mode === 'forgot' ? 'Send Reset Link' : mode === 'reset' ? 'Reset password' : staff?'Confirm Email':'Confirm backup email'}</button>
      </form>}
      <nav><Link className="recovery-back-button" to={login}><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="m12 5-7 7 7 7M5 12h14" /></svg>Back to Login</Link>{mode === 'verify' && <Link to={staff?`/${role}/account`:'/account/edit'}>{staff?'Account Settings':'Edit Profile'}</Link>}</nav>
    </section>
  </main>;
}

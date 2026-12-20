import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import UetLogo from '../components/UetLogo.jsx';
import './studentRecovery.css';

const API = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

export default function StudentRecovery({ mode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const token = new URLSearchParams(location.hash.slice(1)).get('token') || '';
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const titles = { forgot: 'Forgot your password?', reset: 'Reset your password', verify: 'Verify backup email' };
  async function submit(event) {
    event.preventDefault(); setError(''); setBusy(true);
    if (mode === 'reset' && password !== confirm) { setError('Passwords do not match.'); setBusy(false); return; }
    const endpoint = { forgot: 'forgot-password', reset: 'reset-password', verify: 'verify-backup' }[mode];
    const body = mode === 'forgot' ? { email } : mode === 'verify' ? { token } : { token, password, confirm_password: confirm };
    try {
      const response = await fetch(`${API}/api/student-recovery/${endpoint}`, { method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Please check your details or request a new link.');
      if (mode === 'reset') { navigate('/login?reset=success', { replace: true }); return; }
      setMessage(result.message);
      if (mode === 'verify') window.localStorage.setItem('univoice-profile-refresh', String(Date.now()));
    } catch (failure) { setError(failure instanceof TypeError ? 'Unable to connect. Please try again.' : failure.message); }
    finally { setBusy(false); }
  }
  return <main className="auth-page recovery-page">
    <Link to="/" className="recovery-brand"><UetLogo /><span>UniVoice</span></Link>
    <section className="recovery-card"><h1>{titles[mode]}</h1>
      {mode === 'forgot' && <p>Enter your university email. A reset link can only be sent to your verified backup address.</p>}
      {mode === 'reset' && <p>Use 8–128 characters. Your university email remains your sign-in identifier.</p>}
      {mode === 'verify' && <p>Confirm that you can access this backup email. Opening this page alone makes no change.</p>}
      {message && <p role="status" className="recovery-success">{message}</p>}
      {error && <p role="alert" className="recovery-error">{error}</p>}
      {mode !== 'forgot' && !token && <p role="alert">This link is missing its token. Request a new link.</p>}
      {!(mode === 'verify' && message) && <form onSubmit={submit}>
        {mode === 'forgot' && <label>University email<input type="email" autoComplete="username" required maxLength={320}
          placeholder="2024ce71@student.uet.edu.pk" value={email} onChange={event => setEmail(event.target.value)} /></label>}
        {mode === 'reset' && <>
          <label>New password<input type="password" autoComplete="new-password" required minLength={8} maxLength={128} value={password} onChange={event => setPassword(event.target.value)} /></label>
          <label>Confirm new password<input type="password" autoComplete="new-password" required minLength={8} maxLength={128} value={confirm} onChange={event => setConfirm(event.target.value)} /></label>
        </>}
        <button disabled={busy || (mode !== 'forgot' && !token)}>{busy ? 'Please wait…' : mode === 'forgot' ? 'Send reset link' : mode === 'reset' ? 'Reset password' : 'Confirm backup email'}</button>
      </form>}
      <nav><Link to="/login">Back to Student sign-in</Link>{mode === 'verify' && <Link to="/account/edit">Edit Profile</Link>}</nav>
    </section>
  </main>;
}

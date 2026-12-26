
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import "./Account.css";

const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

function retryKey(id) { return `univoice-verification-retry:${id}`; }

function savedRetry(id) {
  try { return Number(sessionStorage.getItem(retryKey(id))) || 0; } catch { return 0; }
}

export default function EditProfile() {

  const navigate = useNavigate();

  const [profile, setProfile] = useState(null);
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [backupEmail, setBackupEmail] = useState('');
  const [verificationMessage, setVerificationMessage] = useState('');
  const [resending, setResending] = useState(false);
  const [retryAt, setRetryAt] = useState(0);
  const [retrySeconds, setRetrySeconds] = useState(0);
  const [photo, setPhoto] = useState(null);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [error, setError] = useState("");

  const setCooldown = useCallback((seconds, id, restore = false) => {
    const next = seconds > 0 ? Date.now() + seconds * 1000 : 0;
    const deadline = restore ? Math.max(next, savedRetry(id)) : next;
    setRetryAt(deadline);
    setRetrySeconds(Math.max(0, Math.ceil((deadline - Date.now()) / 1000)));
    try {
      if (deadline > Date.now()) sessionStorage.setItem(retryKey(id), String(deadline));
      else sessionStorage.removeItem(retryKey(id));
    } catch { /* Server cooldown remains authoritative when storage is unavailable. */ }
  }, []);

  useEffect(() => {
    if (!retryAt) return;
    function tick() { setRetrySeconds(Math.max(0, Math.ceil((retryAt - Date.now()) / 1000))); }
    tick();
    const timer = window.setInterval(tick, 1000);
    window.addEventListener('focus', tick);
    return () => { window.clearInterval(timer); window.removeEventListener('focus', tick); };
  }, [retryAt]);

  useEffect(() => {

    const controller = new AbortController();

    async function loadProfile() {

      try {

        const response = await fetch(
          `${API_URL}/api/account/profile`,
          {
            credentials: "include",
            cache: "no-store",
            signal: controller.signal,
          }
        );

        if (response.status === 401) {
          navigate("/login", { replace: true });
          return;
        }

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            data.detail || "Unable to load profile."
          );
        }

        if (!controller.signal.aborted) {

          setProfile(data.profile);
          if (data.profile.pending_backup_email) setCooldown(data.profile.verification_retry_after || 0, data.profile.id, true);
          else setCooldown(0, data.profile.id);

          setFullName(data.profile.full_name || "");

          setPhone(data.profile.phone_number || "");
          setBackupEmail(data.profile.pending_backup_email || data.profile.verified_backup_email || '');
        }

      } catch (err) {

        if (!controller.signal.aborted) {
          setError(err.message);
        }

      } finally {

        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    loadProfile();

    return () => controller.abort();

  }, [navigate, setCooldown]);

  async function handleSubmit(event) {

    event.preventDefault();

    setError("");
    setVerificationMessage('');

    if (!fullName.trim()) {
      setError("Full name is required.");
      return;
    }

    setSaving(true);

    try {

      const form = new FormData();
      form.append("full_name", fullName.trim());
      form.append("phone_number", phone.trim());
      form.append('backup_email', backupEmail.trim());
      if (photo) form.append("photo", photo);

      const response = await fetch(
        `${API_URL}/api/account/profile/setup`,
        {
          method: "POST",

          credentials: "include",

          body: form,
        }
      );

      if (response.status === 401) {
        navigate("/login", { replace: true });
        return;
      }

      const data = await response.json();
      const retry = Number(response.headers.get('Retry-After'));
      if (!response.ok && retry > 0) setCooldown(retry, profile?.id);

      if (!response.ok) {
        throw new Error(
          data.detail || "Unable to update profile."
        );
      }

      setProfile(data.profile);
      if (data.verification_delivery) setCooldown(data.verification_delivery.retry_after || 0, data.profile.id);
      if (data.verification_delivery?.status === 'failed') setError(data.verification_delivery.message);
      if (data.verification_delivery?.status === 'accepted') setVerificationMessage(data.verification_delivery.message);
      setFullName(data.profile.full_name || "");
      setPhone(data.profile.phone_number || "");
      setBackupEmail(data.profile.pending_backup_email || data.profile.verified_backup_email || '');
      setPhoto(null);
      event.target.reset();

      window.dispatchEvent(new CustomEvent("univoice-profile-saved", { detail: data.profile }));

    } catch (err) {

      setError(
        err.message || "Something went wrong."
      );

    } finally {

      setSaving(false);
    }
  }

  async function resendVerification() {
    if (resending || saving || retrySeconds > 0) return;
    setResending(true); setError(''); setVerificationMessage('');
    try {
      const response = await fetch(`${API_URL}/api/student-recovery/resend-verification`, { method: 'POST', credentials: 'include' });
      const data = await response.json();
      const retry = response.headers.get('Retry-After');
      const seconds = retry !== null ? Number(retry) : data.verification_delivery?.retry_after ?? data.retry_after;
      if (Number.isFinite(Number(seconds))) setCooldown(Number(seconds), profile?.id);
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Unable to request verification.');
      setVerificationMessage(data.message);
    } catch (failure) { setError(failure.message); }
    finally { setResending(false); }
  }

  if (loading) {
    return (
      <div className="account-loading">
        Loading profile...
      </div>
    );
  }

  return (

    <main className="account-page">

      <button
        type="button"
        className="account-back-button"
        onClick={() => navigate("/account")}
      >
        ← Back to Account
      </button>

      <div className="account-heading">

        <p className="account-eyebrow">
          ACCOUNT SETTINGS
        </p>

        <h1>Edit Profile</h1>

        <p>
          Update your personal and contact information.
        </p>

      </div>

      <section className="account-form-card">

        <h2>Personal Information</h2>

        <p className="account-form-description">
          Your university credentials cannot be changed here.
        </p>

        {error && (
          <div className="account-error" role="alert">
            {error}
          </div>
        )}


        <form onSubmit={handleSubmit}>
          <div className="account-form-group">
            <label htmlFor="backup-email">Backup Email</label>
            <input id="backup-email" type="email" maxLength={320} value={backupEmail} onChange={event => setBackupEmail(event.target.value)}
              required={!!profile?.backup_email_required} disabled={saving} aria-describedby="backup-email-help" autoComplete="email" />
            <small id="backup-email-help">Enter an email address you can access. We’ll use it to help you reset your password if you forget it.</small>
            {profile?.verified_backup_email && <p>Verified recovery address: {profile.verified_backup_email}</p>}
            {profile?.pending_backup_email && <>
              <p>Verification pending for {profile.pending_backup_email}. Your address stays pending until you use the verification link. If no email arrives, use Resend verification email.</p>
              {profile.verified_backup_email && <p>Your previous verified address remains active for recovery until the new one is verified.</p>}
              <button className="account-secondary-button" type="button" disabled={saving || resending || retrySeconds > 0} onClick={resendVerification}>
                {resending ? 'Requesting…' : 'Resend verification email'}
              </button>
              {retrySeconds > 0 && <p role="status">You can resend verification in {retrySeconds} seconds.</p>}
            </>}
            {verificationMessage && <p role="status">{verificationMessage}</p>}
          </div>

          <div className="account-form-group">
            <label htmlFor="profile-photo">Profile photo (optional)</label>
            {profile?.photo_url && <img className="student-profile-photo" src={`${API_URL}${profile.photo_url}`} alt="Your saved profile photo" />}
            <input id="profile-photo" type="file" accept="image/jpeg,image/png,image/webp" disabled={saving}
              onChange={event => {
                const selected = event.target.files?.[0];
                if (selected && (!['image/jpeg', 'image/png', 'image/webp'].includes(selected.type) || selected.size > 2 * 1024 * 1024)) {
                  setError("Choose a JPG, PNG or WEBP photo up to 2 MB.");
                  event.target.value = "";
                  setPhoto(null);
                  return;
                }
                setError("");
                setPhoto(selected || null);
              }} />
            <small>JPG, PNG or WEBP, up to 2 MB. Your photo is optional.</small>
          </div>

          <div className="account-form-group">

            <label htmlFor="full-name">
              Full Name
            </label>

            <input
              id="full-name"
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Enter your full name"
              maxLength={150}
              required
            />

          </div>

          <div className="account-form-group">

            <label htmlFor="university-email">
              University Email
            </label>

            <input
              id="university-email"
              type="email"
              value={profile?.email || ""}
              disabled
            />

            <small>
              Your registered email cannot be changed.
            </small>

          </div>

          <div className="account-form-group">

            <label htmlFor="student-id">
              Student ID
            </label>

            <input
              id="student-id"
              value={profile?.student_id || "Not provided"}
              disabled
            />

          </div>

          <div className="account-form-group">

            <label htmlFor="department">
              Department
            </label>

            <input
              id="department"
              value={profile?.department || "Not provided"}
              disabled
            />

          </div>

          <div className="account-form-group">

            <label htmlFor="program">
              Degree / Program
            </label>

            <input
              id="program"
              value={profile?.program || "Not provided"}
              disabled
            />

          </div>

          <div className="account-form-group">

            <label htmlFor="phone-number">
              Phone Number (optional)
            </label>

            <input
              id="phone-number"
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="Enter your phone number"
              maxLength={30}
            />

          </div>

          <div className="account-form-actions">

            <button
              type="button"
              className="account-secondary-button"
              onClick={() => navigate("/account")}
              disabled={saving}
            >
              Cancel
            </button>

            <button
              type="submit"
              className="account-primary-button"
              disabled={saving}
            >
              {saving ? "Saving..." : "Save Changes"}
            </button>

          </div>

        </form>

      </section>

    </main>
  );
}

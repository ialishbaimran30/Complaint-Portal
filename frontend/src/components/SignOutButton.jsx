export default function SignOutButton({ onClick, pending = false, className = "", iconOnly = false }) {
  return <button type="button" className={`uet-sign-out ${className}`} onClick={onClick} disabled={pending}
    aria-label={iconOnly ? "Sign out" : undefined} title={iconOnly ? "Sign out" : undefined}>
    <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M10 4H4v16h6M9 12h12m-5-5 5 5-5 5" /></svg>
    {!iconOnly && (pending ? "Signing out…" : "Sign out")}
  </button>;
}

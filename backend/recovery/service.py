import hashlib
import logging
import secrets
import math
from uuid import uuid5, NAMESPACE_URL
from datetime import timedelta, timezone
from fastapi import HTTPException
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import case, select, update
from sqlalchemy.dialects.postgresql import insert
from recovery.models import AccountToken, RecoveryThrottle, StudentRecovery, now

GENERIC = 'If this Student account has a verified backup email, we will attempt to send a password reset link there. Please check your inbox.'
INVALID_LINK = 'This link is invalid or expired. Request a new link.'


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def profile_fields(db, user):
    row = db.get(StudentRecovery, user.id) if user.role == 'student' else None
    required = bool(row and row.requires_backup_verification)
    verified = bool(row and row.verified_email and row.verified_at)
    cooldown = verification_cooldown(db, user.id) if row and row.pending_email else {'retry_after': 0, 'retry_at': None}
    return {'backup_email_required': required, 'verified_backup_email': row.verified_email if row else None,
            'pending_backup_email': row.pending_email if row else None, 'backup_email_verified': verified,
            'verification_retry_after': cooldown['retry_after'], 'verification_retry_at': cooldown['retry_at'],
            'profile_complete': bool(user.full_name and user.full_name.strip() and (not required or verified))}


def verification_cooldown(db, user_id):
    latest = db.scalar(select(AccountToken.created_at).where(AccountToken.user_id == user_id,
        AccountToken.purpose == 'backup_verify').order_by(AccountToken.created_at.desc()).limit(1))
    if latest and latest.tzinfo is None: latest = latest.replace(tzinfo=timezone.utc)
    retry_at = latest + timedelta(seconds=60) if latest else None
    # A provider's Retry-After opens the next allowed rate window at this
    # instant. Use a separate throttle key; ordinary hourly counts are untouched.
    backoff = db.scalar(select(RecoveryThrottle.bucket_start).where(
        RecoveryThrottle.key_hash == digest(f'verify-backoff:{user_id}')))
    if backoff and backoff.tzinfo is None: backoff = backoff.replace(tzinfo=timezone.utc)
    if backoff and (retry_at is None or backoff > retry_at): retry_at = backoff
    retry = max(0, math.ceil((retry_at - now()).total_seconds())) if retry_at else 0
    # A configured sender can be corrected without consuming an attempt for a
    # configuration-only failure. Existing security limits still apply to sends.
    return {'retry_after': retry, 'retry_at': retry_at.isoformat() if retry else None}


def track_verification_backoff(db, user_id, delivery):
    """Persist a provider cooldown using the existing rate-limit table.

    This key has count=0 and a future bucket start: no verification send may
    enter that window until then. It survives reloads and multiple API workers.
    """
    if not delivery or delivery.get('status') != 'failed' or delivery.get('retry_after', 0) <= 60:
        return
    deadline = now() + timedelta(seconds=delivery['retry_after'])
    statement = insert(RecoveryThrottle).values(key_hash=digest(f'verify-backoff:{user_id}'), bucket_start=deadline, count=0)
    statement = statement.on_conflict_do_update(index_elements=['key_hash'], set_={
        'bucket_start': case((RecoveryThrottle.bucket_start < deadline, deadline), else_=RecoveryThrottle.bucket_start)})
    db.execute(statement)
    db.commit()


def rate_allowed(db, key, limit):
    stamp = now().replace(minute=0, second=0, microsecond=0)
    table = RecoveryThrottle
    statement = insert(table).values(key_hash=digest(key), bucket_start=stamp, count=1)
    statement = statement.on_conflict_do_update(index_elements=['key_hash'], set_={
        'bucket_start': stamp,
        'count': case((table.bucket_start < stamp, 1), else_=table.count + 1),
    }).returning(table.count)
    return db.scalar(statement) <= limit


def issue(db, user, purpose, email):
    stamp = now()
    db.execute(update(AccountToken).where(AccountToken.user_id == user.id, AccountToken.purpose == purpose,
        AccountToken.consumed_at.is_(None)).values(consumed_at=stamp))
    raw = secrets.token_urlsafe(32)
    db.add(AccountToken(token_hash=digest(raw), user_id=user.id, purpose=purpose, email=email, created_at=stamp,
        expires_at=stamp + timedelta(minutes=20 if purpose == 'password_reset' else 60)))
    return raw


def backup_request(db, user, email, resend=False):
    try:
        email = str(TypeAdapter(EmailStr).validate_python(email.strip())).lower()
    except ValidationError:
        raise HTTPException(422, 'Enter a valid backup email address.')
    if len(email) > 320 or email == user.email.lower():
        raise HTTPException(422, 'Use an accessible email address different from your university login.')
    row = db.get(StudentRecovery, user.id)
    if row is None:
        row = StudentRecovery(user_id=user.id, requires_backup_verification=False)
        db.add(row)
    if email == row.verified_email:
        row.pending_email = None
        db.execute(update(AccountToken).where(AccountToken.user_id == user.id, AccountToken.purpose == 'backup_verify').values(consumed_at=now()))
        return None
    row.pending_email = email
    from email_service import configuration_errors
    if configuration_errors():
        # Keep the saved address pending but issue no token and consume no
        # cooldown/hourly allowance when no network send can be attempted.
        return email, None
    # A repeated Save must retry delivery too; a previous attempt may have failed.
    # The same cooldown and hourly limit apply to both Save and Resend.
    stamp = now()
    cooldown = verification_cooldown(db, user.id)
    if cooldown['retry_after']:
        retry = cooldown['retry_after']
        unit = 'second' if retry == 1 else 'seconds'
        raise HTTPException(429, f'Please wait {retry} {unit} before requesting another verification email.',
                            headers={'Retry-After': str(retry)})
    # Reject cooldown requests before touching the hourly allowance or sender.
    if not rate_allowed(db, f'verify:{user.id}', 5):
        retry = max(1, math.ceil((stamp.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1) - stamp).total_seconds()))
        raise HTTPException(429, f'Too many verification requests. Please try again in {retry} seconds.',
                            headers={'Retry-After': str(retry)})
    row.pending_email = email
    return email, issue(db, user, 'backup_verify', email)


def deliver(recipient, raw, purpose, role='student'):
    """Raw tokens exist only in memory and mail. Never log a link or recipient."""
    try:
        from email_service import send_email
        if raw is None:
            from email_service import EmailDeliveryError, configuration
            logging.getLogger(__name__).error('Student account email delivery failed (brevo_not_configured); diagnostics=%s', configuration())
            raise EmailDeliveryError('brevo_not_configured', retry_after=0)
        from email_templates import frontend_url
        if role not in {'student', 'admin', 'hod'}: raise ValueError('Invalid email role')
        if role == 'student':
            path = '/reset-password' if purpose == 'password_reset' else '/verify-backup-email'
            subject = 'UniVoice Student password reset' if purpose == 'password_reset' else 'Verify your UniVoice backup email'
            body = 'Reset your Student password' if purpose == 'password_reset' else 'Confirm ownership of your backup email'
        else:
            path = f'/staff/reset-password?as={role}' if purpose == 'password_reset' else f'/staff/verify-email?as={role}'
            subject = f'UniVoice {role.upper()} password reset' if purpose == 'password_reset' else 'Verify your UniVoice registered email'
            body = f'Reset your {role.upper()} password' if purpose == 'password_reset' else 'Confirm ownership of your registered staff email'
        expiry = '20 minutes' if purpose == 'password_reset' else '60 minutes'
        send_email(recipient, subject, f'UniVoice | UET Lahore\n\n{body} using this single-use link:\n{frontend_url(path)}#token={raw}\n\nThis link expires in {expiry}. If you did not request this, ignore this email.',
                   idempotency_key=str(uuid5(NAMESPACE_URL, 'univoice-account:' + digest(raw))))
        return {'status': 'accepted', 'retry_after': 60, 'message': 'Password reset email accepted by sender.' if purpose == 'password_reset' else 'Verification email sent. Check your inbox and spam folder.'}
    except Exception as error:
        from email_service import failure_code
        code = failure_code(error)
        logging.getLogger(__name__).error('Student account email delivery failed (%s); user may request a new link.', code)
        retry = 0 if code == 'brevo_not_configured' else max(60, getattr(error, 'retry_after', 60))
        message = ('Your backup email is saved and remains unverified. Email delivery is temporarily unavailable; contact support or retry after the service is restored.' if not retry else
                   f'Your backup email is saved, but the verification email could not be sent. Please retry using Resend verification email after {retry} seconds. If it still fails, contact support.')
        if role != 'student':
            message = 'The email could not be sent. Your current email remains active. Please retry after the cooldown or contact support.'
        return {'status': 'failed', 'error_code': code, 'retry_after': retry,
                'message': message}

import hashlib
import logging
import os
import secrets
from datetime import timedelta, timezone
from urllib.parse import urlsplit
from fastapi import HTTPException
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import case, select, update
from sqlalchemy.dialects.postgresql import insert
from auth import FRONTEND_ORIGIN
from recovery.models import AccountToken, RecoveryThrottle, StudentRecovery, now

GENERIC = 'If this Student account has a verified backup email, a password reset link will be sent there. Please check your inbox.'
INVALID_LINK = 'This link is invalid or expired. Request a new link.'


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def profile_fields(db, user):
    row = db.get(StudentRecovery, user.id) if user.role == 'student' else None
    required = bool(row and row.requires_backup_verification)
    verified = bool(row and row.verified_email and row.verified_at)
    return {'backup_email_required': required, 'verified_backup_email': row.verified_email if row else None,
            'pending_backup_email': row.pending_email if row else None, 'backup_email_verified': verified,
            'profile_complete': bool(user.full_name and user.full_name.strip() and (not required or verified))}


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
    # A repeated Save must retry delivery too; a previous attempt may have failed.
    # The same cooldown and hourly limit apply to both Save and Resend.
    if not rate_allowed(db, f'verify:{user.id}', 5):
        raise HTTPException(429, 'Too many verification requests. Please try again in an hour.')
    latest = db.scalar(select(AccountToken.created_at).where(AccountToken.user_id == user.id,
        AccountToken.purpose == 'backup_verify').order_by(AccountToken.created_at.desc()).limit(1))
    if latest and latest.tzinfo is None: latest = latest.replace(tzinfo=timezone.utc)
    if latest and now() - latest < timedelta(seconds=60):
        raise HTTPException(429, 'Please wait 60 seconds before requesting another verification email.')
    row.pending_email = email
    return email, issue(db, user, 'backup_verify', email)


def deliver(recipient, raw, purpose):
    """Raw tokens exist only in memory and mail. Never log a link or recipient."""
    try:
        from email_service import send_email
        base = os.getenv('UNIVOICE_PUBLIC_FRONTEND_URL', FRONTEND_ORIGIN).rstrip('/')
        parsed = urlsplit(base)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
            raise ValueError('Invalid public frontend URL')
        path = '/reset-password' if purpose == 'password_reset' else '/verify-backup-email'
        subject = 'UniVoice Student password reset' if purpose == 'password_reset' else 'Verify your UniVoice backup email'
        body = ('Reset your Student password' if purpose == 'password_reset' else 'Confirm ownership of your backup email')
        send_email(recipient, subject, f'{body} using this single-use link:\n{base}{path}#token={raw}\n\nIf you did not request this, ignore this email.')
        return {'status': 'accepted', 'message': 'Verification email sent. Check your inbox and spam folder.' if purpose == 'backup_verify' else 'Password reset email accepted by sender.'}
    except Exception as error:
        from email_service import failure_code
        code = failure_code(error)
        logging.getLogger(__name__).error('Student account email delivery failed (%s); user may request a new link.', code)
        return {'status': 'failed', 'error_code': code, 'message': 'Your backup email is saved, but the verification email could not be sent. Please retry using Resend verification email after 60 seconds. If it still fails, contact support.'}

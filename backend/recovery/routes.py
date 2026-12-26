from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from datetime import timezone
from auth import User, UserSession, get_current_student, get_db, password_hasher, require_frontend_origin
from recovery.models import AccountToken, StudentRecovery, now
from recovery.service import GENERIC, INVALID_LINK, backup_request, deliver, digest, issue, rate_allowed, track_verification_backoff

router = APIRouter(prefix='/api/student-recovery', tags=['Student recovery'], dependencies=[Depends(require_frontend_origin)])


class Forgot(BaseModel):
    email: EmailStr


class TokenInput(BaseModel):
    token: str = Field(min_length=32, max_length=256)


class Reset(TokenInput):
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)


def locked_token(db, raw, purpose, roles=('student',)):
    first = db.get(AccountToken, digest(raw))
    if first is None: raise HTTPException(400, INVALID_LINK)
    user = db.scalar(select(User).where(User.id == first.user_id).with_for_update())
    token = db.scalar(select(AccountToken).where(AccountToken.token_hash == digest(raw)).with_for_update().execution_options(populate_existing=True))
    expires = token.expires_at if token else None
    if expires and expires.tzinfo is None: expires = expires.replace(tzinfo=timezone.utc)
    if not user or user.role not in roles or not user.is_active or not token or token.purpose != purpose or token.consumed_at or expires <= now():
        raise HTTPException(400, INVALID_LINK)
    return user, token


@router.post('/forgot-password')
def forgot(data: Forgot, request: Request, response: Response, background: BackgroundTasks, db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'no-store'
    email = str(data.email).lower()
    # Limits apply even for nonexistent accounts; every result is the same 200.
    email_allowed = rate_allowed(db, 'reset-email:' + email, 3)
    ip_allowed = rate_allowed(db, 'reset-ip:' + (request.client.host if request.client else 'unknown'), 20)
    user = db.scalar(select(User).where(User.email == email, User.role == 'student', User.is_active.is_(True)).with_for_update())
    recovery = db.get(StudentRecovery, user.id) if user else None
    message = None
    if email_allowed and ip_allowed and user and recovery and recovery.verified_email and recovery.verified_at:
        raw = issue(db, user, 'password_reset', recovery.verified_email)
        message = recovery.verified_email, raw
    db.commit()
    if message: background.add_task(deliver, *message, 'password_reset')
    return {'message': GENERIC}


@router.post('/verify-backup')
def verify(data: TokenInput, response: Response, db: Session = Depends(get_db)):
    user, token = locked_token(db, data.token, 'backup_verify')
    row = db.get(StudentRecovery, user.id)
    if not row or row.pending_email != token.email: raise HTTPException(400, INVALID_LINK)
    row.verified_email, row.verified_at, row.pending_email = token.email, now(), None
    token.consumed_at = now()
    db.commit()
    response.headers['Cache-Control'] = 'no-store'
    return {'message': 'Backup email verified. Return to Edit Profile or your dashboard.'}


@router.post('/resend-verification')
def resend(db: Session = Depends(get_db), user=Depends(get_current_student)):
    user = db.scalar(select(User).where(User.id == user.id).with_for_update())
    row = db.get(StudentRecovery, user.id)
    if not row or not row.pending_email: raise HTTPException(400, 'Save a backup email in Edit Profile first.')
    message = backup_request(db, user, row.pending_email, resend=True)
    db.commit()
    result = deliver(*message, 'backup_verify')
    track_verification_backoff(db, user.id, result)
    if result['status'] != 'accepted':
        raise HTTPException(503, result['message'], headers={'Retry-After': str(result['retry_after'])})
    return {'message': result['message'], 'verification_delivery': result, 'retry_after': result['retry_after']}


@router.post('/reset-password')
def reset(data: Reset, response: Response, db: Session = Depends(get_db)):
    if data.password != data.confirm_password: raise HTTPException(422, 'Passwords do not match.')
    user, token = locked_token(db, data.token, 'password_reset')
    recovery = db.get(StudentRecovery, user.id)
    if not recovery or token.email != recovery.verified_email: raise HTTPException(400, INVALID_LINK)
    user.password_hash = password_hasher.hash(data.password)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.execute(update(AccountToken).where(AccountToken.user_id == user.id, AccountToken.consumed_at.is_(None)).values(consumed_at=now()))
    # Cancel any unverified replacement requested by an old session.
    recovery.pending_email = None
    db.commit()
    response.headers['Cache-Control'] = 'no-store'
    return {'message': 'Password reset successfully. Sign in with your university email and new password.'}

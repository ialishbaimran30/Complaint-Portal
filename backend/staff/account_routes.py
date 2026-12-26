"""Owner-only Admin/HOD settings and role-bound public recovery endpoints."""
import re
from datetime import timedelta, timezone
from typing import Literal
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, inspect, select, update
from sqlalchemy.exc import IntegrityError
from auth import User, UserSession, get_current_user, get_db, password_hasher, require_frontend_origin
from recovery.models import AccountToken, now
from recovery.routes import Forgot, Reset, TokenInput, locked_token
from recovery.service import INVALID_LINK, deliver, issue, rate_allowed
from staff.account_models import StaffAccount

router = APIRouter(prefix='/api/staff-account', tags=['Staff account'], dependencies=[Depends(require_frontend_origin)])
StaffRole = Literal['admin', 'hod']
GENERIC = 'If this staff account has a verified registered email, we will attempt to send a password reset link there. Please check your inbox.'


def staff_user(user=Depends(get_current_user)):
    if user.role not in {'admin', 'hod'}: raise HTTPException(403, 'Staff account required.')
    return user


def ready(db):
    if not inspect(db.connection()).has_table('staff_accounts'):
        raise HTTPException(503, 'Account Settings is awaiting the staff account migration. Contact your administrator.')


def account_for(db, user):
    account = db.get(StaffAccount, user.id)
    if account is None:
        account = StaffAccount(user_id=user.id, username=f'{user.role}_{user.id}')
        db.add(account)
        db.flush()
    return account


def serialize(user, account):
    return {'id': user.id, 'role': user.role, 'username': account.username, 'email': user.email,
            'email_verified': bool(account.verified_at and account.verified_email == user.email),
            'pending_email': account.pending_email}


def locked_owner(db, user):
    ready(db)
    return db.scalar(select(User).where(User.id == user.id).with_for_update())


def confirm_identity(db, user, password):
    # Persist failed confirmations too; a rollback must not bypass the limit.
    allowed = rate_allowed(db, f'staff-identity:{user.id}', 10)
    if not allowed:
        db.commit()
        raise HTTPException(429, 'Too many identity confirmation attempts. Try again in an hour.', headers={'Retry-After':'3600'})
    if not password_hasher.verify(password, user.password_hash):
        db.commit()
        raise HTTPException(400, 'Current password is incorrect.')


class Identity(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


class Username(Identity):
    username: str = Field(min_length=3, max_length=40)


class EmailChange(Identity):
    email: EmailStr


@router.get('')
def get_account(response: Response, db=Depends(get_db), user=Depends(staff_user)):
    user = locked_owner(db, user)
    account = account_for(db, user)
    db.commit()
    response.headers['Cache-Control'] = 'no-store'
    return {'account': serialize(user, account)}


@router.patch('/username')
def username(data: Username, db=Depends(get_db), user=Depends(staff_user)):
    user = locked_owner(db, user)
    confirm_identity(db, user, data.current_password)
    value = data.username.strip().lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{2,39}', value):
        raise HTTPException(422, 'Use 3–40 letters, digits, dots, hyphens or underscores; start with a letter or digit.')
    # Generated fallback names are reserved, even for accounts not visited yet.
    reserved = re.fullmatch(r'(admin|hod)_(\d+)', value)
    if reserved and value != f'{user.role}_{user.id}':
        raise HTTPException(409, 'This username is already reserved.')
    duplicate = db.scalar(select(StaffAccount.user_id).where(StaffAccount.username == value, StaffAccount.user_id != user.id))
    if duplicate is not None: raise HTTPException(409, 'This username is already in use.')
    account = account_for(db, user)
    account.username = value
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'This username is already in use.') from None
    return {'message': 'Username changed successfully.', 'account': serialize(user, account)}


@router.post('/email')
def request_email(data: EmailChange, db=Depends(get_db), user=Depends(staff_user)):
    user = locked_owner(db, user)
    confirm_identity(db, user, data.current_password)
    email = str(data.email).lower()
    if len(email) > 320: raise HTTPException(422, 'Enter an email up to 320 characters.')
    if db.scalar(select(User.id).where(func.lower(User.email) == email, User.id != user.id)) is not None:
        raise HTTPException(409, 'This email is already registered.')
    account = account_for(db, user)
    from email_service import configuration_errors
    if configuration_errors():
        account.pending_email = email
        db.commit()
        result = deliver(email, None, 'staff_email', user.role)
        return {'message': result['message'], 'delivery': result, 'account': serialize(user, account)}
    latest = db.scalar(select(AccountToken.created_at).where(AccountToken.user_id == user.id,
        AccountToken.purpose == 'staff_email').order_by(AccountToken.created_at.desc()).limit(1))
    if latest and latest.tzinfo is None: latest = latest.replace(tzinfo=timezone.utc)
    if latest and now() - latest < timedelta(seconds=60):
        raise HTTPException(429, 'Wait 60 seconds before sending another verification email.', headers={'Retry-After':'60'})
    if not rate_allowed(db, f'staff-email:{user.id}', 5):
        db.commit()
        raise HTTPException(429, 'Too many verification requests. Try again in an hour.', headers={'Retry-After':'3600'})
    account.pending_email = email
    raw = issue(db, user, 'staff_email', email)
    db.commit()
    result = deliver(email, raw, 'staff_email', user.role)
    return {'message': result['message'], 'delivery': result, 'account': serialize(user, account)}


@router.post('/verify-email')
def verify_email(data: TokenInput, role: StaffRole, db=Depends(get_db)):
    ready(db)
    user, token = locked_token(db, data.token, 'staff_email', roles=(role,))
    account = db.get(StaffAccount, user.id)
    if not account or account.pending_email != token.email: raise HTTPException(400, INVALID_LINK)
    if db.scalar(select(User.id).where(func.lower(User.email) == token.email, User.id != user.id)) is not None:
        raise HTTPException(409, 'This email is already registered. Request a different address from Account Settings.')
    changed = user.email != token.email
    user.email = token.email
    account.verified_email, account.verified_at, account.pending_email = token.email, now(), None
    token.consumed_at = now()
    # Old recovery tokens must not target a replaced address.
    db.execute(update(AccountToken).where(AccountToken.user_id == user.id,
        AccountToken.purpose == 'password_reset', AccountToken.consumed_at.is_(None)).values(consumed_at=now()))
    if changed: db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'This email is already registered.') from None
    return {'message': 'Email verified successfully. Sign in with your registered email.',
            'login_path': f'/login?as={role}'}


@router.post('/forgot-password')
def forgot(data: Forgot, role: StaffRole, request: Request, response: Response,
           background: BackgroundTasks, db=Depends(get_db)):
    ready(db)
    email = str(data.email).lower()
    email_allowed = rate_allowed(db, f'staff-reset:{role}:{email}', 3)
    ip_allowed = rate_allowed(db, 'staff-reset-ip:' + (request.client.host if request.client else 'unknown'), 20)
    user = db.scalar(select(User).where(func.lower(User.email) == email, User.role == role,
        User.is_active.is_(True)).with_for_update())
    account = db.get(StaffAccount, user.id) if user else None
    message = None
    if email_allowed and ip_allowed and account and account.verified_at and account.verified_email == user.email:
        message = account.verified_email, issue(db, user, 'password_reset', account.verified_email)
    db.commit()
    if message: background.add_task(deliver, *message, 'password_reset', role)
    response.headers['Cache-Control'] = 'no-store'
    return {'message': GENERIC}


@router.post('/reset-password')
def reset(data: Reset, role: StaffRole, db=Depends(get_db)):
    ready(db)
    if data.password != data.confirm_password: raise HTTPException(422, 'Passwords do not match.')
    user, token = locked_token(db, data.token, 'password_reset', roles=(role,))
    account = db.get(StaffAccount, user.id)
    if not account or not account.verified_at or account.verified_email != user.email or token.email != user.email:
        raise HTTPException(400, INVALID_LINK)
    user.password_hash = password_hasher.hash(data.password)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.execute(update(AccountToken).where(AccountToken.user_id == user.id, AccountToken.consumed_at.is_(None)).values(consumed_at=now()))
    account.pending_email = None
    db.commit()
    return {'message':'Password reset successfully. Sign in with your registered email.', 'login_path':f'/login?as={role}&reset=success'}

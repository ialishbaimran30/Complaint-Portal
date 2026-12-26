import hashlib
import os
import re
import secrets
from typing import Literal
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
)
from pydantic import BaseModel, EmailStr, Field, field_validator
from pwdlib import PasswordHash
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    String,
    URL,
    create_engine,
    delete,
    select,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    sessionmaker,
)
from typing import Literal

logger = logging.getLogger("uvicorn.error")
# ---------- Environment and database ----------

# Retain names only, never credential values, to diagnose inherited overrides.
from runtime_config import ENV_FILE, INHERITED_ENV_NAMES

FRONTEND_ORIGIN = (os.getenv('FRONTEND_URL') or os.getenv('FRONTEND_ORIGIN', 'http://localhost:5173')).rstrip('/')

COOKIE_SECURE = (
    os.getenv("COOKIE_SECURE", "false").lower() == "true"
)

COOKIE_NAME = "univoice_session"
COOKIE_SAMESITE = os.getenv('COOKIE_SAMESITE', 'lax').lower()
if COOKIE_SAMESITE not in {'lax', 'strict', 'none'} or (COOKIE_SAMESITE == 'none' and not COOKIE_SECURE):
    raise RuntimeError('COOKIE_SAMESITE must be lax/strict/none; none requires COOKIE_SECURE=true')
SESSION_SECONDS = 24 * 60 * 60

database_url = URL.create(
    "postgresql+psycopg",
    username=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "5432")),
    database=os.getenv("DB_NAME"),
)
if os.getenv('DATABASE_URL'):
    from sqlalchemy.engine import make_url
    database_url = make_url(os.environ['DATABASE_URL']).set(drivername='postgresql+psycopg')

engine = create_engine(database_url, pool_pre_ping=True)

SessionLocal = sessionmaker(
    bind=engine,
    expire_on_commit=False,
)

password_hasher = PasswordHash.recommended()
dummy_hash = password_hasher.hash(secrets.token_urlsafe(32))

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


# ---------- Database tables ----------

class Base(DeclarativeBase):
    pass

     
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(
        String(320),
        unique=True,
        index=True,
    )
    role: Mapped[str] = mapped_column(
    String(12),
    default="student",
    server_default="student",
    )

    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    full_name: Mapped[str | None] = mapped_column(
    String(150),
    nullable=True
    )

    student_id: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True
    )

    department: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True
    )

    program: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True
    )

    phone_number: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )


def init_auth_db():
    # New staff ownership records require the explicit, reviewed migration.
    Base.metadata.create_all(bind=engine, tables=[table for table in Base.metadata.sorted_tables
                                                if not table.info.get('explicit_migration')])


def get_db():
    with SessionLocal() as db:
        yield db


# ---------- Input validation ----------

class LoginInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    expected_role: Literal["admin", "hod"] | None = None


class SignupInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def student_email(cls, value):
        email = str(value).lower()
        if not re.fullmatch(r"\d{4}[a-z]{2,}\d+@student\.uet\.edu\.pk", email):
            raise ValueError("Use your student email, for example 2024ce71@student.uet.edu.pk.")
        return email

class LoginActivity(Base):

    __tablename__ = "login_activities"

    id: Mapped[int] = mapped_column(
        primary_key=True
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True
    )

    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True
    )

    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )


# ---------- Authentication helpers ----------

def require_frontend_origin(request: Request):
    if request.headers.get("origin") != FRONTEND_ORIGIN:
        raise HTTPException(
            status_code=403,
            detail="This request origin is not allowed.",
        )


def hash_token(token: str):
    return hashlib.sha256(token.encode()).hexdigest()

ROLE_DASHBOARDS = {
    "student": "/dashboard",
    "admin": "/admin",
    "hod": "/hod",
}
def public_user(user: User):
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "dashboard_path": ROLE_DASHBOARDS[user.role],
        "full_name": user.full_name,
        "student_id": user.student_id,
        "department": user.department,
        "program": user.program,
        "phone_number": user.phone_number,
        "created_at": user.created_at,
    }


def create_session(
    request: Request,
    response: Response,
    db: Session,
    user: User,
):
    now = datetime.now(timezone.utc)
    old_token = request.cookies.get(COOKIE_NAME)

    if old_token:
        db.execute(
            delete(UserSession).where(
                UserSession.token_hash == hash_token(old_token)
            )
        )

    db.execute(
        delete(UserSession).where(
            UserSession.expires_at <= now
        )
    )

    token = secrets.token_urlsafe(32)

    db.add(
        UserSession(
            token_hash=hash_token(token),
            user_id=user.id,
            expires_at=now + timedelta(seconds=SESSION_SECONDS),
        )
    )

    db.commit()

    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
):
    token = request.cookies.get(COOKIE_NAME)

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Please log in to continue.",
        )

    session = db.get(UserSession, hash_token(token))

    if (
        not session
        or session.expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(
            status_code=401,
            detail="Your session has expired. Please log in again.",
        )

    user = db.get(User, session.user_id)

    if not user or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Please log in to continue.",
        )

    return user
def get_current_student(user: User = Depends(get_current_user)):
    if user.role != "student":
        raise HTTPException(403, "Student account required.")
    return user

# ---------- Page content ----------

@router.get("/page/{mode}")
def get_auth_page(mode: str, response: Response, as_admin: bool = False,as_role: Literal["admin", "hod"] | None = None,):
    if mode not in {"login", "signup"}:
        raise HTTPException(
            status_code=404,
            detail="Page not found.",
        )

    response.headers["Cache-Control"] = "no-store"
    signup = mode == "signup"
    staff_role = (as_role or ("admin" if as_admin else None)) if mode == "login" else None
    staff_title = {
        "admin": "Sign in as Admin",
        "hod": "HOD sign in",
    }.get(staff_role)    

        # Email and password appear on BOTH login and signup.
    fields = [
        {
            "name": "email",
            "label": "University email",
            "type": "email",
            "placeholder": "name@university.edu" if staff_role else "2024ce71@student.uet.edu.pk",
            "autocomplete": "email",
            "max_length": 320,
        },
        {
            "name": "password",
            "label": "Password",
            "type": "password",
            "placeholder": (
                "Create a password"
                if signup
                else "Enter your password"
            ),
            "autocomplete": (
                "new-password"
                if signup
                else "current-password"
            ),
            "min_length": 8 if signup else 1,
            "max_length": 128,
        },
    ]

    # Only signup needs confirm password.
    if signup:
        fields.append({
            "name": "confirm_password",
            "label": "Confirm password",
            "type": "password",
            "placeholder": "Enter your password again",
            "autocomplete": "new-password",
            "min_length": 8,
            "max_length": 128,
        })

    return {
        "brand": "UniVoice",
        "logo": "U",
        "home_label": "← Back to home",
        "eyebrow": "Student complaint portal",
        "title": (
            "Create your account" if signup  else staff_title if staff_role else "Welcome back"
        ),
        "subtitle": (
            "Join UniVoice and make your voice heard."
            if signup else "Log in to your UniVoice account."
        ),
        "admin_notice": (
            {
                "title": "Administrator access"  if staff_role == "admin" else "HOD access",
                "description": "Use your assigned university account.",
            }
            if staff_role
            else None
        ),
        "fields": fields,
        "show_password_label": "Show password",
        "submit_label": "Create account" if signup else "Log in",
        "busy_label": "Please wait...",
        "switch_text": (
            "Already have an account?"
            if signup else "Don't have an account?"
        ),
        "switch_label": "Log in" if signup else "Sign up",
        "switch_path": "/login" if signup else "/signup",
        "panel_title": (
            "Your ideas help shape a better tomorrow."
            if signup
            else "A more open department starts with your voice."
        ),
        "panel_description": (
            "A listening department builds a stronger, more "
            "inclusive university experience."
            if signup
            else "Share your feedback and raise concerns "
            "to help improve your department."
        ),
        "benefits": [
            {"id": 1, "text": "Raise department concerns"},
            {"id": 2, "text": "Follow responses and updates"},
            {"id": 3, "text": "Review the outcome"},
        ],
        "account_title": "Your student account",
        "account_labels": [
            {"name": "email", "label": "Email"},
        ],
        "logout_label": "Log out",
        "footer": "UniVoice · Department Complaint Portal",
    }


# ---------- Signup ----------

@router.post(
    "/signup",
    status_code=201,
    dependencies=[Depends(require_frontend_origin)],
)
def signup(
    data: SignupInput,
    db: Session = Depends(get_db),
):
    if data.password != data.confirm_password:
        raise HTTPException(
            status_code=422,
            detail="Passwords do not match.",
        )

    email = str(data.email).lower()

    existing_user = db.scalar(
        select(User).where(User.email == email)
    )

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        )

    user = User(
        email=email,
        password_hash=password_hasher.hash(data.password),
        role="student",
    )

    db.add(user)

    try:
        db.flush()
        from recovery.models import StudentRecovery
        db.add(StudentRecovery(user_id=user.id, requires_backup_verification=True))
        db.commit()

    except IntegrityError as exc:
        db.rollback()

        sqlstate = getattr(exc.orig, "sqlstate", None)
        diagnostics = getattr(exc.orig, "diag", None)
        # Log only database structure details, not passwords or user data.
        logger.error(
            "Signup database error: SQLSTATE=%s table=%s column=%s constraint=%s",
            sqlstate,
            getattr(diagnostics, "table_name", None),
            getattr(diagnostics, "column_name", None),
            getattr(diagnostics, "constraint_name", None),
        )

        # PostgreSQL: unique constraint violation.
        if sqlstate == "23505":
            raise HTTPException(
                status_code=409,
                detail="An account conflicts with an existing record.",
            ) from exc

        # Other database constraints are backend errors.
        raise HTTPException(
            status_code=500,
            detail=(
                "Account could not be saved because of a "
                "database constraint. Check the backend terminal."
            ),
        ) from exc

    return {
        "message": (
            "Account created successfully. "
            "Click Log in to access your account."
        )
    }


# ---------- Login ----------

@router.post(
    "/login",
    dependencies=[Depends(require_frontend_origin)],
)
def login(
    data: LoginInput,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    user = db.scalar(
        select(User).where(
            User.email == str(data.email).lower()
        )
    )
    print('hi')
    valid = password_hasher.verify(
        data.password,
        user.password_hash if user else dummy_hash,
    )

    if not user or not valid or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password.",
        )
    if data.expected_role is not None and user.role != data.expected_role:
        raise HTTPException(
            status_code=403,
            detail="Please sign in with an " + data.expected_role + " account.",
        )

    create_session(request, response, db, user)
    login_activity = LoginActivity(
        user_id=user.id,
        ip_address=(
            request.client.host
            if request.client else None
        ),
        user_agent=request.headers.get("user-agent")
    )

    db.add(login_activity)
    db.commit()
    response.headers["Cache-Control"] = "no-store"

    return {
        "message": "You are now logged in.",
        "user": public_user(user),
    }
   

# ---------- Current user ----------

@router.get("/me")
def me(
    response: Response,
    user: User = Depends(get_current_user),
):
    response.headers["Cache-Control"] = "no-store"
    return {"user": public_user(user)}


# ---------- Logout ----------

@router.post(
    "/logout",
    dependencies=[Depends(require_frontend_origin)],
)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    token = request.cookies.get(COOKIE_NAME)

    if token:
        db.execute(
            delete(UserSession).where(
                UserSession.token_hash == hash_token(token)
            )
        )

        db.commit()

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
    )

    return {"message": "You have been logged out."}

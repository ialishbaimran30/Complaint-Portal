from contextlib import asynccontextmanager
from complaints import router as complaints_router
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from guided import router as guided_router
from auth import (
    FRONTEND_ORIGIN,
    init_auth_db,
    router as auth_router,
)
from auth import Base, engine
from account import router as account_router
from fastapi import Depends
from staff.admin_inbox import router as admin_inbox_router
from auth import get_current_student
from staff.routes import router as staff_router
from staff.hod_inbox import router as hod_inbox_router
from student_notifications import router as student_notifications_router
from assistant.routes import router as assistant_router
from recovery.routes import router as recovery_router
from staff.account_routes import router as staff_account_router
init_auth_db()

@asynccontextmanager
async def lifespan(app: FastAPI):
    import logging
    import json
    import os
    import sys
    from pathlib import Path
    from email_service import configuration
    # Log from the serving process itself, not a separate diagnostic interpreter.
    # configuration() contains only public settings and credential-presence flags.
    logging.getLogger('uvicorn.error').info('UniVoice mail runtime %s', json.dumps({
        'pid': os.getpid(), 'backend_file': str(Path(__file__).resolve()),
        'env_file': str(Path(__file__).with_name('.env').resolve()),
        'python': sys.executable, 'settings': configuration(),
    }))
    init_auth_db()
    import asyncio
    from contextlib import suppress
    from priority_ai.classifier import classifier, VERSION
    from staff.escalation import deadline_worker
    retry = asyncio.create_task(deadline_worker()) if os.getenv('UNIVOICE_RUN_ESCALATION_WORKER', 'true').lower() == 'true' else None
    try:
        # Escalation catch-up does not wait for ML model initialization.
        await asyncio.to_thread(classifier.load)
        logging.getLogger('uvicorn.error').info('UniVoice classifier runtime pid=%s ready=%s model=%s error=%s',
            os.getpid(),classifier.model is not None,
            classifier.lightweight['version'] if classifier.lightweight else VERSION if classifier.model is not None else None,
            classifier.error)
        yield
    finally:
        if retry:
            retry.cancel()
            with suppress(asyncio.CancelledError):
                await retry


app = FastAPI(
    title="UniVoice API",
    lifespan=lifespan,
)

@app.get('/health')
def health():
    from email_service import configuration_errors
    return {'status': 'ok', 'email_configured': not configuration_errors()}


app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=['Retry-After'],

)

# Register login/signup endpoints.
app.include_router(auth_router)
app.include_router(complaints_router)
app.include_router(guided_router)
app.include_router(account_router)
app.include_router(staff_router)
app.include_router(admin_inbox_router)
app.include_router(hod_inbox_router)
app.include_router(student_notifications_router)
app.include_router(assistant_router)
app.include_router(recovery_router)
app.include_router(staff_account_router)

@app.get("/api/welcome")
def get_welcome_page():
    return {
        "brand": {
            "name": "UniVoice",
            "logo": "U",
        },
        "navigation": [
            {
                "id": "how-it-works",
                "label": "How it works",
                "href": "#how-it-works",
                "style": "text",
            },
            {
                "id": "login",
                "label": "Log in",
                "href": "/login",
                "style": "secondary",
            },
            {
                "id": "staff-login",
                "label": "Staff sign in",
                "style": "secondary",
                "items": [
                    {
                        "id": "admin-login",
                        "label": "Admin",
                        "href": "/login?as=admin",
                    },
                    {
                        "id": "hod-login",
                        "label": "HOD / VC",
                        "href": "/login?as=hod",
                    },
                ],
            },
            {
                "id": "signup",
                "label": "Sign up",
                "href": "/signup",
                "style": "primary",
            },
        ],
        "hero": {
            "eyebrow": "Department complaint portal",
            "heading": "Your concerns deserve a",
            "highlight": "clear response.",
            "description": (
                "A better department starts with being heard. "
                "Raise a concern, follow its progress, and stay "
                "informed at every step—all in one place."
            ),
            "helper": (
                "Sign in with your student account to get started."
            ),
            "actions": [
                {
                    "id": "file-complaint",
                    "label": "File a complaint ↗",
                    "href": "/login?next=%2Fcomplaints%2Fnew",
                    "style": "primary",
                },
                {
                    "id": "track-complaints",
                    "label": "Track my complaints",
                    "href": "/login?next=%2Fcomplaints",
                    "style": "secondary",
                },
            ],
        },
        "preview": {
            "label": "EXAMPLE COMPLAINT",
            "reference": "CMP-0241",
            "title": "Faulty computers in the lab",
            "category": "Labs & equipment",
            "department": "Computer Engineering",
            "status": "In progress",
            "note": "Illustrative preview · Not a real complaint",
            "steps": [
                {
                    "id": "submitted",
                    "title": "Complaint submitted",
                    "description": "Your concern has been recorded.",
                    "completed": True,
                },
                {
                    "id": "assigned",
                    "title": "Assigned to Lab In-charge",
                    "description": (
                        "The relevant team has received your complaint."
                    ),
                    "completed": True,
                },
                {
                    "id": "awaiting",
                    "title": "Awaiting next update",
                    "description": (
                        "Follow responses from your dashboard."
                    ),
                    "completed": False,
                },
            ],
        },
        "process": {
            "heading": "From a concern to a clear next step.",
            "steps": [
                {
                    "id": "describe",
                    "number": "01",
                    "title": "Tell us what happened",
                    "description": (
                        "Choose a category, describe the issue, "
                        "and attach supporting evidence."
                    ),
                },
                {
                    "id": "follow",
                    "number": "02",
                    "title": "Follow the progress",
                    "description": (
                        "See the assigned team, status changes, "
                        "and responses in your account."
                    ),
                },
                {
                    "id": "review",
                    "number": "03",
                    "title": "Review the outcome",
                    "description": (
                        "Read the resolution and share whether "
                        "it addressed your concern."
                    ),
                },
            ],
        },
        "categories": {
            "heading": "What can you raise?",
            "items": [
                {"id": 1, "name": "Labs & equipment"},
                {"id": 2, "name": "Academic concerns"},
                {"id": 3, "name": "Department facilities"},
                {"id": 4, "name": "Administration"},
                {"id": 5, "name": "Other concerns"},
            ],
        },
        "footer": {
            "text": "UniVoice · Department Complaint Portal",
            "tagline": "Your department. Your voice.",
        },
    }

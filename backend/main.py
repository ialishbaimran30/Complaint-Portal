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

Base.metadata.create_all(bind=engine)

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_auth_db()
    yield


app = FastAPI(
    title="UniVoice API",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# Register login/signup endpoints.
app.include_router(auth_router)
app.include_router(complaints_router)
app.include_router(guided_router)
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
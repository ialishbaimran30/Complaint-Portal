
from datetime import datetime, timezone
from io import BytesIO
import warnings

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
    File,
    Form,
    UploadFile,
)

from pydantic import BaseModel, Field

from sqlalchemy.orm import Session

from auth import (
    get_db,
    get_current_user,
    require_frontend_origin,
    User,
    LoginActivity,
    get_current_student,
)
from PIL import Image, ImageOps, UnidentifiedImageError
from student_models import StudentPhoto
from recovery.service import backup_request, deliver, profile_fields, track_verification_backoff


router = APIRouter(
    prefix="/api/account",
    tags=["Student Account"]
)


# =====================================
# PROFILE UPDATE SCHEMA
# =====================================

class ProfileUpdate(BaseModel):
    backup_email: str | None = Field(default=None, max_length=320)

    full_name: str | None = Field(
        default=None,
        max_length=150
    )

    phone_number: str | None = Field(
        default=None,
        max_length=30
    )


# =====================================
# PROFILE SERIALIZER
# =====================================

def serialize_profile(user, photo=None, recovery_fields=None):

    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "student_id": user.student_id or user.email.split("@")[0],
        "department": user.department or "Computer Engineering",
        "program": user.program or "Bachelors",
        "phone_number": user.phone_number,
        **(recovery_fields or {"profile_complete": bool(user.full_name and user.full_name.strip())}),
        "photo_url": (f"/api/account/profile/photo?v={photo.updated_at.isoformat()}" if photo else None),
        "created_at": (
            user.created_at.isoformat()
            if user.created_at else None
        )
    }


# =====================================
# GET ACCOUNT PROFILE
# =====================================

@router.get("/profile")
def get_profile(

    response: Response,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)

):

    response.headers["Cache-Control"] = "no-store"

    user = db.get(User, current_user.id)

    if not user:
        raise HTTPException(
            status_code=404,
            detail="Account not found."
        )
    return {
        "profile": serialize_profile(user, db.get(StudentPhoto, user.id), profile_fields(db, user))
    }


# =====================================
# UPDATE ACCOUNT PROFILE
# =====================================

@router.patch(
    "/profile",
    dependencies=[Depends(require_frontend_origin)]
)
def update_profile(

    data: ProfileUpdate,

    response: Response,

    db: Session = Depends(get_db),

    current_user=Depends(get_current_user)

):

    user = db.get(User, current_user.id)

    if not user:
        raise HTTPException(
            status_code=404,
            detail="Account not found."
        )

    updates = data.model_dump(exclude_unset=True)
    from recovery.service import backup_request, deliver, profile_fields
    backup = updates.pop('backup_email', None)
    # Serialize backup replacements with verification/password reset.
    user = db.query(User).filter(User.id == current_user.id).with_for_update().one()
    email_job = backup_request(db, user, backup) if backup and user.role == 'student' else None

    for field, value in updates.items():

        if value is not None:
            value = value.strip()

        if field == "full_name" and not value:
            raise HTTPException(
                status_code=422,
                detail="Full name cannot be empty."
            )

        if field == "phone_number" and value == "":
            value = None

        setattr(user, field, value)

    db.commit()
    db.refresh(user)
    delivery = deliver(*email_job, 'backup_verify') if email_job else None
    track_verification_backoff(db, user.id, delivery)

    response.headers["Cache-Control"] = "no-store"

    return {
        "message": "Profile updated successfully.",
        "verification_delivery": delivery,
        "profile": serialize_profile(user, db.get(StudentPhoto, user.id), profile_fields(db, user))
    }


MAX_PHOTO_BYTES = 2 * 1024 * 1024


async def validated_photo(upload):
    data = await upload.read(MAX_PHOTO_BYTES + 1)
    if not data or len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(422, "Choose a non-empty photo up to 2 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                expected = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
                if source.format not in expected or upload.content_type != expected[source.format]:
                    raise ValueError("Unsupported photo type")
                if source.width * source.height > 16_000_000:
                    raise ValueError("Photo dimensions too large")
                source.verify()
            with Image.open(BytesIO(data)) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((512, 512))
                output = BytesIO()
                # Re-encode pixels, excluding source metadata and embedded content.
                image.save(output, format="PNG")
                return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(422, "Choose a valid JPG, PNG or WEBP photo (maximum 16 megapixels).")


@router.post("/profile/setup", dependencies=[Depends(require_frontend_origin)])
async def save_profile(full_name: str = Form(...), phone_number: str = Form(""), backup_email: str = Form(""),
                       photo: UploadFile | None = File(None), db: Session = Depends(get_db),
                       user=Depends(get_current_student)):
    try:
        name, phone = full_name.strip(), phone_number.strip()
        if not name or len(name) > 150 or len(phone) > 30:
            raise HTTPException(422, "Enter a full name up to 150 characters and a phone number up to 30 characters.")
        pixels = await validated_photo(photo) if photo else None
        # Validate everything before persisting name/photo together.
        saved_user = db.query(User).filter(User.id == user.id).with_for_update().one()
        from recovery.service import backup_request, deliver, profile_fields
        email_job = backup_request(db, saved_user, backup_email) if backup_email.strip() else None
        saved_user.full_name = name
        saved_user.phone_number = phone or None
        record = db.get(StudentPhoto, user.id)
        if pixels is not None:
            if record is None:
                record = StudentPhoto(user_id=user.id)
                db.add(record)
            record.image_data = pixels
            record.updated_at = datetime.now(timezone.utc)
        db.commit()
        from starlette.concurrency import run_in_threadpool
        delivery = await run_in_threadpool(deliver, *email_job, 'backup_verify') if email_job else None
        track_verification_backoff(db, saved_user.id, delivery)
        return {"message": "Profile updated successfully.", "verification_delivery": delivery,
                "profile": serialize_profile(saved_user, record, profile_fields(db, saved_user))}
    finally:
        if photo:
            await photo.close()


@router.get("/profile/photo")
def profile_photo(db: Session = Depends(get_db), user=Depends(get_current_student)):
    photo = db.get(StudentPhoto, user.id)
    if photo is None:
        raise HTTPException(404, "No profile photo saved.")
    return Response(content=photo.image_data, media_type="image/png",
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


# =====================================
# LOGIN ACTIVITY
# =====================================

@router.get("/login-activity")
def get_login_activity(

    response: Response,

    db: Session = Depends(get_db),

    current_user=Depends(get_current_user)

):

    activities = (

        db.query(LoginActivity)

        .filter(
            LoginActivity.user_id == current_user.id
        )

        .order_by(
            LoginActivity.created_at.desc(),
            LoginActivity.id.desc()
        )

        .limit(50)

        .all()
    )

    response.headers["Cache-Control"] = "no-store"

    return {
        "activities": [
            {
                "id": activity.id,

                "ip_address": activity.ip_address,

                "user_agent": activity.user_agent,

                "created_at": (
                    activity.created_at.isoformat()
                    if activity.created_at else None
                )
            }

            for activity in activities
        ]
    }

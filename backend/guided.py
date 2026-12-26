
import json
from text_limits import validate_words
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4
from pathlib import Path
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Session

from auth import Base, User, engine, get_db, get_current_user, get_current_student, require_frontend_origin
from complaints import Complaint


# ==========================================
# ROUTER
# ==========================================

router = APIRouter(
    prefix="/api/guided",
    tags=["Guided Complaints"]
)


# ==========================================
# ATTACHMENT CONFIGURATION
# ==========================================

UPLOAD_DIR = (
    Path(__file__).resolve().parent
    / "private_uploads"
)

UPLOAD_DIR.mkdir(
    parents=True,
    exist_ok=True
)

MAX_FILES = 3
MAX_FILE_SIZE = 5 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp"
}


def utc_now():
    return datetime.now(timezone.utc)


def detect_file_type(data: bytes):

    if data.startswith(b"%PDF-"):
        return ".pdf", "application/pdf"

    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"

    if (
        data.startswith(b"RIFF")
        and data[8:12] == b"WEBP"
    ):
        return ".webp", "image/webp"

    return None, None


# ==========================================
# DATABASE MODELS
# ==========================================

class GuidedType(Base):

    __tablename__ = "guided_types"

    id = Column(
        Integer,
        primary_key=True
    )

    code = Column(
        String(60),
        unique=True,
        nullable=False
    )

    name = Column(
        String(120),
        nullable=False
    )

    description = Column(Text)

    icon = Column(String(60))

    department = Column(
        String(100),
        nullable=False
    )

    sort_order = Column(
        Integer,
        default=0
    )

    is_active = Column(
        Boolean,
        default=True,
        nullable=False
    )


class GuidedQuestion(Base):

    __tablename__ = "guided_questions"

    id = Column(
        Integer,
        primary_key=True
    )

    type_id = Column(
        Integer,
        ForeignKey("guided_types.id"),
        nullable=False,
        index=True
    )

    field_key = Column(
        String(80),
        nullable=False
    )

    label = Column(
        String(250),
        nullable=False
    )

    placeholder = Column(Text)

    input_type = Column(
        String(30),
        nullable=False
    )

    required = Column(
        Boolean,
        default=True
    )

    sort_order = Column(
        Integer,
        default=0
    )

    options_json = Column(
        Text,
        nullable=True
    )


class GuidedSubmission(Base):

    __tablename__ = "guided_submissions"

    id = Column(
        Integer,
        primary_key=True
    )

    complaint_id = Column(
        Integer,
        ForeignKey("complaints.id"),
        unique=True,
        nullable=False
    )

    type_id = Column(
        Integer,
        ForeignKey("guided_types.id"),
        nullable=False
    )

    answers_json = Column(
        Text,
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False
    )


class ComplaintUpdate(Base):

    __tablename__ = "complaint_updates"

    id = Column(
        Integer,
        primary_key=True
    )

    complaint_id = Column(
        Integer,
        ForeignKey("complaints.id"),
        nullable=False,
        index=True
    )

    event_type = Column(
        String(50),
        nullable=False
    )

    message = Column(
        Text,
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False
    )


class ComplaintAttachment(Base):

    __tablename__ = "complaint_attachments"

    id = Column(
        Integer,
        primary_key=True
    )

    complaint_id = Column(
        Integer,
        ForeignKey("complaints.id"),
        nullable=False,
        index=True
    )

    original_filename = Column(
        String(255),
        nullable=False
    )

    stored_filename = Column(
        String(100),
        unique=True,
        nullable=False
    )

    content_type = Column(
        String(100),
        nullable=False
    )

    file_size = Column(
        Integer,
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False
    )


# ==========================================
# HELPER FUNCTIONS
# ==========================================


def portal_description(description):
    # Hide the obsolete generated priority question without rewriting records.
    import re
    return re.sub(r"(?m)^How urgent is the issue\?\r?\n(?:Low|Medium|High)(?:\r?\n){0,2}", "", description or "")


def serialize_complaint(complaint, category=None):
    return {
        "id": complaint.id,
        "complaint_code": complaint.complaint_code,
        "title": complaint.title,
        "description": portal_description(complaint.description),
        "category": category or complaint.department,
        "department": complaint.department,
        "status": complaint.status,
        "can_delete": True,  # The existing policy allows owners to delete in every status.
        "assigned_to": complaint.assigned_to,
        "created_at": (
            complaint.created_at.isoformat()
            if complaint.created_at else None
        ),
        "updated_at": (
            complaint.updated_at.isoformat()
            if complaint.updated_at else None
        )
    }



def serialize_update(event, complaint):
    return {
        "id": event.id,
        "complaint_id": complaint.id,
        "complaint_code": complaint.complaint_code,
        "title": complaint.title,
        "status": event.event_type,
        "message": event.message,
        "updated_at": (
            event.created_at.isoformat()
            if event.created_at
            else None
        )
    }


def get_user_complaints(db, user_id):

    return db.query(Complaint).filter(
        Complaint.user_id == user_id
    )


def get_user_updates(db, user_id):

    return (
        db.query(ComplaintUpdate, Complaint)
        .join(
            Complaint,
            ComplaintUpdate.complaint_id
            == Complaint.id
        )
        .filter(
            Complaint.user_id == user_id
        )
    )


# ==========================================
# GET COMPLAINT TYPES
# ==========================================

@router.get("/types")
def get_types(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):

    types = (
        db.query(GuidedType)
        .filter(GuidedType.is_active.is_(True))
        .order_by(
            GuidedType.sort_order,
            GuidedType.id
        )
        .all()
    )

    return [
        {
            "id": item.id,
            "code": item.code,
            "name": item.name,
            "description": item.description,
            "icon": item.icon
        }
        for item in types
    ]


# ==========================================
# GET DYNAMIC QUESTIONS
# ==========================================

@router.get("/types/{type_id}/questions")
def get_questions(
    type_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):

    complaint_type = (
        db.query(GuidedType)
        .filter(
            GuidedType.id == type_id,
            GuidedType.is_active.is_(True)
        )
        .first()
    )

    if not complaint_type:

        raise HTTPException(
            status_code=404,
            detail="Complaint type not found."
        )

    questions = (
        db.query(GuidedQuestion)
        .filter(
            GuidedQuestion.type_id == type_id
        )
        .order_by(
            GuidedQuestion.sort_order,
            GuidedQuestion.id
        )
        .all()
    )

    return {
        "type": {
            "id": complaint_type.id,
            "name": complaint_type.name,
            "description": complaint_type.description
        },

        "questions": [
            {
                "id": question.id,
                "field_key": question.field_key,
                "label": "Tell us what happened" if question.field_key == "details" else question.label,
                "placeholder": question.placeholder,
                "input_type": "textarea" if question.field_key == "details" else question.input_type,
                "required": True if question.field_key == "details" else question.required,
                "options": (
                    json.loads(question.options_json)
                    if question.options_json
                    else []
                )
            }
            for question in questions
            if question.field_key not in {"summary", "urgency"}
        ]
    }

@router.delete("/complaints/{complaint_id}", dependencies=[Depends(require_frontend_origin)])
def delete_complaint(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_student),
):
    complaint = (
        db.query(Complaint)
        .filter(
            Complaint.id == complaint_id,
            Complaint.user_id == current_user.id,
        )
        .with_for_update()
        .first()
    )

    if not complaint:
        raise HTTPException(
            status_code=404,
            detail="Complaint not found.",
        )

    attachments = (
        db.query(ComplaintAttachment)
        .filter(
            ComplaintAttachment.complaint_id == complaint_id
        )
        .all()
    )

    # Keep attachment filenames before deleting database records.
    attachment_paths = [
        UPLOAD_DIR / attachment.stored_filename
        for attachment in attachments
    ]

    # Delete related records first.
    db.query(ComplaintUpdate).filter(
        ComplaintUpdate.complaint_id == complaint_id
    ).delete(synchronize_session=False)

    db.query(ComplaintAttachment).filter(
        ComplaintAttachment.complaint_id == complaint_id
    ).delete(synchronize_session=False)

    db.query(GuidedSubmission).filter(
        GuidedSubmission.complaint_id == complaint_id
    ).delete(synchronize_session=False)

    # Permanently delete complaint.
    db.delete(complaint)
    db.commit()

    # Permanently delete associated uploaded files.
    for file_path in attachment_paths:
        file_path.unlink(missing_ok=True)

    return {
        "message": "Complaint permanently deleted."
    }
# ==========================================
# SUBMIT COMPLAINT WITH OPTIONAL ATTACHMENTS
# ==========================================

@router.post(
    "/submit",
    status_code=201
)
async def submit_guided_complaint(

    type_id: int = Form(...),
    is_anonymous: bool = Form(False),

    answers: str = Form(...),

    attachments: list[UploadFile] | None = File(None),

    db: Session = Depends(get_db),

    current_user=Depends(get_current_student)
):

    files = attachments or []

    saved_paths = []

    if len(files) > MAX_FILES:

        raise HTTPException(
            status_code=422,
            detail="Maximum 3 attachments allowed."
        )

    # Get the selected type from database.

    complaint_type = (
        db.query(GuidedType)
        .filter(
            GuidedType.id == type_id,
            GuidedType.is_active.is_(True)
        )
        .first()
    )

    if not complaint_type:

        raise HTTPException(
            status_code=400,
            detail="Invalid complaint type."
        )

    # Decode submitted answers.

    try:

        submitted_answers = json.loads(answers)

        if not isinstance(submitted_answers, dict):
            raise ValueError()

        if not all(
            isinstance(key, str)
            and isinstance(value, str)
            for key, value in submitted_answers.items()
        ):
            raise ValueError()

    except (ValueError, TypeError):

        raise HTTPException(
            status_code=422,
            detail="Invalid complaint answers."
        )

    # Fetch questions for selected type.

    questions = (
        db.query(GuidedQuestion)
        .filter(
            GuidedQuestion.type_id
            == complaint_type.id
        )
        .order_by(
            GuidedQuestion.sort_order,
            GuidedQuestion.id
        )
        .all()
    )

    if not questions:

        raise HTTPException(
            status_code=400,
            detail="Questions are not configured."
        )

    # Keep legacy summary question rows for old submissions, but exclude them
    # from the new form and validation even before the seed command is rerun.
    questions = [question for question in questions if question.field_key not in {"summary", "urgency"}]
    submitted_answers.pop("urgency", None)  # Ignore cached older forms; never trust client priority.

    allowed_keys = {
        question.field_key
        for question in questions
    }

    if set(submitted_answers) - allowed_keys:

        raise HTTPException(
            status_code=422,
            detail="Unknown question submitted."
        )

    clean_answers = {}

    # Validate each answer.

    for question in questions:

        value = submitted_answers.get(
            question.field_key,
            ""
        ).strip()

        if (question.required or question.field_key == "details") and not value:

            raise HTTPException(
                status_code=422,
                detail=f"{question.label} is required."
            )

        if len(value) > 5000:

            raise HTTPException(
                status_code=422,
                detail=f"Answer too long: {question.label}"
            )

        validate_words(value, question.label)

        if (
            question.input_type == "text"
            and len(value) > 200
        ):

            raise HTTPException(
                status_code=422,
                detail=f"Answer too long: {question.label}"
            )

        if (
            question.input_type == "select"
            and value
        ):

            options = json.loads(
                question.options_json or "[]"
            )

            if value not in options:

                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid option: {question.label}"
                )

        if (
            question.input_type == "date"
            and value
        ):

            try:
                date.fromisoformat(value)

            except ValueError:

                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid date: {question.label}"
                )

        clean_answers[question.field_key] = value

    details = clean_answers.get(
        "details",
        ""
    )

    if not details:

        raise HTTPException(
            status_code=422,
            detail="Tell us what happened is required."
        )

    description = "\n\n".join(

        f"{question.label}\n"
        f"{clean_answers[question.field_key]}"

        for question in questions

        if clean_answers.get(question.field_key)
    )

    # Validate attachments before saving complaint.

    validated_files = []

    try:

        for upload in files:

            original_name = Path(
                (upload.filename or "").replace(
                    "\\",
                    "/"
                )
            ).name

            suffix = Path(
                original_name
            ).suffix.lower()

            if suffix not in ALLOWED_EXTENSIONS:

                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Only PDF, JPG, PNG and "
                        "WEBP files are allowed."
                    )
                )

            content = await upload.read(
                MAX_FILE_SIZE + 1
            )

            if len(content) > MAX_FILE_SIZE:

                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"{original_name}: "
                        "file exceeds 5 MB."
                    )
                )

            if not content:

                raise HTTPException(
                    status_code=422,
                    detail="Empty files are not allowed."
                )

            detected_extension, mime = (
                detect_file_type(content)
            )

            valid_match = (
                detected_extension == suffix
                or (
                    detected_extension == ".jpg"
                    and suffix == ".jpeg"
                )
            )

            if not valid_match:

                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"{original_name}: "
                        "unsupported file content."
                    )
                )

            validated_files.append(
                (
                    original_name[:255],
                    content,
                    detected_extension,
                    mime
                )
            )

        # ==================================
        # SAVE COMPLAINT IN DATABASE
        # ==================================

        complaint = Complaint(

            complaint_code=(
                f"UV-{uuid4().hex[:16].upper()}"
            ),

            # User ID comes from authenticated session.
            user_id=current_user.id,

            title=" ".join(details.split())[:100],

            description=description,

            department=complaint_type.department,

            status="submitted",

            student_reviewed="no",
            is_anonymous=is_anonymous
        )

        db.add(complaint)

        db.flush()

        # Save structured answers.
        from priority_ai.classifier import classifier
        from priority_ai.models import ComplaintPriority
        # Questions and category/routing labels are application text, not the
        # student's report. Keep historical descriptions/Q&A intact for display.
        classification_text='\n\n'.join(value for value in clean_answers.values() if value)
        try:
            classification = await classifier.classify(complaint.title, classification_text, complaint_type.department)
        except Exception:
            from priority_ai.classifier import pending
            classification = pending("AI priority classification failed; human priority review required.",complaint.title,classification_text)
        complaint.ai_priority = ComplaintPriority(complaint_id=complaint.id, **classification)

        submission = GuidedSubmission(

            complaint_id=complaint.id,

            type_id=complaint_type.id,

            answers_json=json.dumps(clean_answers)
        )

        db.add(submission)

        # Record first complaint update.

        update = ComplaintUpdate(

            complaint_id=complaint.id,

            event_type="submitted",

            message=(
                "Your complaint has been submitted."
            )
        )

        db.add(update)

        # Save optional supporting evidence.

        for (
            original_name,
            content,
            extension,
            mime
        ) in validated_files:

            stored_name = (
                f"{uuid4().hex}{extension}"
            )

            target = (
                UPLOAD_DIR / stored_name
            )

            with target.open("xb") as output:

                saved_paths.append(target)

                output.write(content)

            attachment_record = ComplaintAttachment(

                complaint_id=complaint.id,

                original_filename=original_name,

                stored_filename=stored_name,

                content_type=mime,

                file_size=len(content)
            )

            db.add(attachment_record)

        # Commit complaint, answers, updates,
        # and attachment metadata together.

        db.commit()

        return {
            "message": (
                "Complaint submitted successfully."
            ),

            "complaint": {
                "id": complaint.id,
                "complaint_code": (
                    complaint.complaint_code
                ),
                "status": complaint.status,
                "attachment_count": (
                    len(validated_files)
                )
            }
        }

    except Exception:

        db.rollback()

        for path in saved_paths:

            path.unlink(
                missing_ok=True
            )

        raise

    finally:

        for upload in files:

            await upload.close()


# ==========================================
# LIVE BACKEND-DRIVEN DASHBOARD
# ==========================================

@router.get("/dashboard")
def guided_dashboard(

    db: Session = Depends(get_db),

    current_user=Depends(get_current_user)
):

    user_id = current_user.id

    # Only complaints owned by this student.

    user_complaints = get_user_complaints(
        db,
        user_id
    )

    # ==================================
    # STATISTICS
    # ==================================

    total = user_complaints.count()

    submitted = user_complaints.filter(
        Complaint.status == "submitted"
    ).count()

    in_progress = user_complaints.filter(
        Complaint.status == "in_progress"
    ).count()

    resolved = user_complaints.filter(Complaint.status == "resolved").count()

    awaiting_review = user_complaints.filter(
        Complaint.status == "awaiting_review",
        Complaint.student_reviewed == "no"
    ).count()

    # ==================================
    # ACTION REQUIRED
    # ==================================

    actions = (
        get_user_complaints(db, user_id)
        .filter(
            Complaint.status == "awaiting_review",
            Complaint.student_reviewed == "no"
        )
        .order_by(
            Complaint.updated_at.desc(),
            Complaint.id.desc()
        )
        .limit(3)
        .all()
    )

    # ==================================
    # ACTIVE COMPLAINTS
    # ==================================

    active = (
        get_user_complaints(db, user_id)
        .filter(
            Complaint.status.in_([
                "submitted",
                "in_progress",
                "awaiting_review"
            ])
        )
        .order_by(
            Complaint.updated_at.desc(),
            Complaint.id.desc()
        )
        .limit(5)
        .all()
    )

    # ==================================
    # LATEST UPDATES
    # ==================================

    latest = (
        get_user_updates(db, user_id)
        .order_by(
            ComplaintUpdate.created_at.desc(),
            ComplaintUpdate.id.desc()
        )
        .limit(4)
        .all()
    )

    # ==================================
    # RESPONSE
    # ==================================

    return {

        "user": {
            "id": current_user.id,
            "email": current_user.email
        },

        "statistics": {
            "total": total,
            "submitted": submitted,
            "in_progress": in_progress,
            "resolved": resolved,
            "awaiting_review": awaiting_review
        },

        "action_required": [
            {
                **serialize_complaint(complaint),
                "response": complaint.admin_response,
                "is_anonymous": complaint.is_anonymous
            }
            for complaint in actions
        ],

        "active_complaints": [
            serialize_complaint(complaint)
            for complaint in active
        ],

        "latest_updates": [
            serialize_update(event, complaint)
            for event, complaint in latest
        ]

    }


# ==========================================
# COMPLETE UPDATE HISTORY
# ==========================================

@router.get("/updates")
def get_latest_updates(

    limit: int = Query(
        default=20,
        ge=1,
        le=100
    ),

    offset: int = Query(
        default=0,
        ge=0
    ),

    db: Session = Depends(get_db),

    current_user=Depends(get_current_user)
):

    query = get_user_updates(
        db,
        current_user.id
    )

    total = query.count()

    updates = (
        query
        .order_by(
            ComplaintUpdate.created_at.desc(),
            ComplaintUpdate.id.desc()
        )
        .offset(offset)
        .limit(limit)
        .all()
    )

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "updates": [
            serialize_update(event, complaint)
            for event, complaint in updates
        ]
    }


# ==========================================
# GET ALL MY COMPLAINTS
# ==========================================


@router.get("/complaints")
def get_my_guided_complaints(

    db: Session = Depends(get_db),

    current_user=Depends(get_current_user)

):

    complaints = (
        get_user_complaints(
            db,
            current_user.id
        )
        .order_by(
            Complaint.created_at.desc(),
            Complaint.id.desc()
        )
        .all()
    )

    result = []

    for complaint in complaints:

        submission = (
            db.query(GuidedSubmission)
            .filter(
                GuidedSubmission.complaint_id
                == complaint.id
            )
            .first()
        )

        category = complaint.department

        if submission:

            complaint_type = (
                db.query(GuidedType)
                .filter(
                    GuidedType.id == submission.type_id
                )
                .first()
            )

            if complaint_type:
                category = complaint_type.name

        result.append(
            serialize_complaint(
                complaint,
                category
            )
        )

    return result



# ==========================================
# GET OWN COMPLAINT DETAILS
# ==========================================

@router.get("/complaints/{complaint_id}")
def get_guided_complaint_details(

    complaint_id: int,

    db: Session = Depends(get_db),

    current_user=Depends(get_current_user)
):

    complaint = (
        get_user_complaints(
            db,
            current_user.id
        )
        .filter(
            Complaint.id == complaint_id
        )
        .first()
    )

    if not complaint:

        raise HTTPException(
            status_code=404,
            detail="Complaint not found."
        )
    return complaint_detail_payload(db, complaint)


def complaint_detail_payload(db, complaint):
    from staff.models import StaffCase
    from staff.workflow import escalation_available_at
    case=db.get(StaffCase,complaint.id)
    submission = (
        db.query(GuidedSubmission)
        .filter(
            GuidedSubmission.complaint_id
            == complaint.id
        )
        .first()
    )

    submitted_answers = (
    json.loads(submission.answers_json)
    if submission
    else {}
)

    questions = (
        db.query(GuidedQuestion)
        .filter(
            GuidedQuestion.type_id == submission.type_id
        )
        .order_by(
            GuidedQuestion.sort_order,
            GuidedQuestion.id
        )
        .all()
    ) if submission else []

    question_labels = {question.field_key: question.label for question in questions}
    answer_details = [
        {
            "question": question_labels.get(key, key.replace("_", " ").capitalize()),
            "field_key": key,
            "answer": answer,
        }
        for key, answer in submitted_answers.items() if key != "urgency"
    ]


    updates = (
        db.query(ComplaintUpdate)
        .filter(
            ComplaintUpdate.complaint_id
            == complaint.id
        )
        .order_by(
            ComplaintUpdate.created_at.desc(),
            ComplaintUpdate.id.desc()
        )
        .all()
    )

    attachments = (
        db.query(ComplaintAttachment)
        .filter(
            ComplaintAttachment.complaint_id
            == complaint.id
        )
        .all()
    )

    return {
        **serialize_complaint(complaint),

        "escalation_available_at": escalation_available_at(case,complaint),
        "escalated_at": case.escalated_at if case else None,

        "description": portal_description(complaint.description),

        "created_at": (
            complaint.created_at.isoformat()
            if complaint.created_at
            else None
        ),

        "answers": answer_details,
        "rejection_reason": complaint.admin_response if complaint.status == "rejected" else None,

        "updates": [
            {
                "id": update.id,
                "event_type": update.event_type,
                "message": update.message,
                "created_at": (
                    update.created_at.isoformat()
                    if update.created_at
                    else None
                )
            }
            for update in updates
        ],

        "attachments": [
    {
        "id": attachment.id,
        "filename": attachment.original_filename,
        "file_size": attachment.file_size,
        "content_type": attachment.content_type,
        "preview_url": (
            f"/api/guided/attachments/{attachment.id}"
        )
    }
    for attachment in attachments
]
    }


# ==========================================
# AUTHENTICATED ATTACHMENT DOWNLOAD
# ==========================================

@router.get("/attachments/{attachment_id}")
def download_attachment(

    attachment_id: int,

    db: Session = Depends(get_db),

    current_user=Depends(get_current_user)
):

    attachment = (
        db.query(ComplaintAttachment)
        .join(
            Complaint,
            ComplaintAttachment.complaint_id
            == Complaint.id
        )
        .filter(
            ComplaintAttachment.id == attachment_id,
            Complaint.user_id == current_user.id
        )
        .first()
    )

    if not attachment:

        raise HTTPException(
            status_code=404,
            detail="Attachment not found."
        )

    path = (
        UPLOAD_DIR / attachment.stored_filename
    )

    if not path.is_file():

        raise HTTPException(
            status_code=404,
            detail="Attachment file unavailable."
        )

    return FileResponse(
    path=path,
    media_type=attachment.content_type,
    filename=attachment.original_filename,
    content_disposition_type="inline"
)

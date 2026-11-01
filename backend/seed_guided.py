
# backend/seed_guided.py

import json
from sqlalchemy.orm import sessionmaker

from auth import Base, engine
from guided import GuidedType, GuidedQuestion

Base.metadata.create_all(bind=engine)

SessionLocal = sessionmaker(bind=engine)


CONFIG = [
    {
        "code": "academic",
        "name": "Academic Concern",
        "description": "Report issues related to courses, teaching or assessments.",
        "icon": "graduation-cap",
        "department": "Academic Affairs",
        "questions": [
            ("matter", "What is your concern related to?", "select",
             ["Teaching", "Examinations", "Grading", "Attendance", "Other"]),
            ("course", "Which course or subject is involved?", "text", None),
            ("summary", "Briefly summarize your concern", "text", None),
            ("details", "Explain what happened", "textarea", None),
            ("incident_date", "When did this happen?", "date", None),
        ]
    },
    {
        "code": "facilities",
        "name": "Campus Facilities",
        "description": "Report maintenance and campus infrastructure problems.",
        "icon": "building-2",
        "department": "Campus Administration",
        "questions": [
            ("facility", "Which facility is affected?", "select",
             ["Classroom", "Library", "Washroom", "Cafeteria", "Other"]),
            ("location", "Where is the problem located?", "text", None),
            ("urgency", "How urgent is the issue?", "select",
             ["Low", "Medium", "High"]),
            ("summary", "Briefly summarize the problem", "text", None),
            ("details", "Explain the facility issue", "textarea", None),
        ]
    },
    {
        "code": "safety",
        "name": "Safety & Wellbeing",
        "description": "Raise concerns regarding safety, welfare or conduct.",
        "icon": "shield-check",
        "department": "Student Affairs",
        "questions": [
            ("concern", "What does your concern involve?", "select",
             ["Campus Safety", "Harassment", "Bullying",
              "Discrimination", "Other"]),
            ("location", "Where did this happen? (optional)", "text", None),
            ("incident_date", "When did this happen? (optional)", "date", None),
            ("summary", "Briefly summarize your concern", "text", None),
            ("details", "Describe the situation", "textarea", None),
        ]
    },
    {
        "code": "other",
        "name": "Something Else",
        "description": "Share another issue or request university assistance.",
        "icon": "message-circle",
        "department": "Student Support",
        "questions": [
            ("topic", "What kind of concern is this?", "text", None),
            ("summary", "Briefly summarize your concern", "text", None),
            ("details", "Tell us about your concern", "textarea", None),
            ("outcome", "What outcome are you hoping for?", "textarea", None),
        ]
    }
]


def seed():
    db = SessionLocal()

    try:
        for position, item in enumerate(CONFIG):

            existing = db.query(GuidedType).filter(
                GuidedType.code == item["code"]
            ).first()

            if existing:
                # Avoid duplicate types on repeated runs.
                continue

            complaint_type = GuidedType(
                code=item["code"],
                name=item["name"],
                description=item["description"],
                icon=item["icon"],
                department=item["department"],
                sort_order=position,
                is_active=True
            )

            db.add(complaint_type)
            db.flush()

            for order, question in enumerate(item["questions"]):
                key, label, field_type, options = question

                # Additional details may be optional for selected fields.
                optional_keys = {
                    "course", "location", "incident_date",
                    "outcome", "topic"
                }

                db.add(GuidedQuestion(
                    type_id=complaint_type.id,
                    field_key=key,
                    label=label,
                    placeholder="Enter your answer",
                    input_type=field_type,
                    required=key not in optional_keys,
                    sort_order=order,
                    options_json=(
                        json.dumps(options)
                        if options else None
                    )
                ))

        db.commit()
        print("Guided complaint options saved.")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    seed()

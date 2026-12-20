"""Legacy keyword history plus internal contextual-model escalation routing."""
import re

URGENT_WORD = re.compile(r"\burgent\b", re.IGNORECASE)
# Guided descriptions contain question/answer pairs. This application-generated
# prompt is not an explicit use of "urgent" by the student. Keep its answer and
# all other text as historical compatibility data only. This flag no longer
# selects the escalation timer; the contextual AI result below does that.
GENERATED_URGENCY_PROMPT = re.compile(r"(?m)^How urgent is the issue\?\r?\n(?=(?:Low|Medium|High)(?:\r?\n|$))")


def classify_priority(title, description):
    narrative = GENERATED_URGENCY_PROMPT.sub("", description or "")
    return "urgent" if URGENT_WORD.search(f"{title or ''}\n{narrative}") else "standard"


def escalation_hours(complaint):
    """Internal routing. Missing/uncertain inference is conservatively urgent.

    Verified legacy overrides win; otherwise use a confident/context-confirmed
    result. Historical HIGH/CRITICAL and explicit legacy urgent map to four hours.
    Legacy standard alone is not evidence of a completed AI classification.
    """
    row = getattr(complaint, "ai_priority", None)
    if row and row.priority_override:
        return 4 if row.priority_override.upper() in {"URGENT", "HIGH", "CRITICAL"} else 24
    if row and row.priority_review_status not in {"pending", "not_classified"}:
        if row.escalation_route:
            return 4 if row.escalation_route == "urgent" else 24
        if row.priority_level:
            return 4 if row.priority_level.upper() in {"URGENT", "HIGH", "CRITICAL"} else 24
    return 4

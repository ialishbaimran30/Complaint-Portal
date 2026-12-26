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
    """Urgency and review are independent. No urgent-by-default escalation.

    Explicit staff corrections win. New server decisions carry a policy
    version. Older pending/default rows need positive urgency evidence; their
    old urgent default or a review flag is insufficient to escalate immediately.
    """
    from priority_ai.context import ROUTING_POLICY, MIN_URGENT_SCORE, serious_context
    row = getattr(complaint, "ai_priority", None)
    if row and row.priority_override:
        return 4 if row.priority_override.upper() in {"URGENT", "HIGH", "CRITICAL"} else 24
    if row and ROUTING_POLICY in (row.model_version or '').split(';'):
        return 4 if row.escalation_route=='urgent' else 24
    # Legacy descriptions contain generated question prompts. Only the title
    # (derived from student narrative) is safe for this limited fallback.
    title=getattr(complaint,'title','') or ''
    positive=serious_context(title)
    if row and (row.priority_level or '').upper() in {'URGENT','HIGH','CRITICAL'}:
        state=row.priority_review_status
        if state not in {'pending','not_classified'}:
            return 4
        if state=='pending' and (row.ai_priority_score or 0)>=MIN_URGENT_SCORE:
            return 4
    return 4 if positive else 24

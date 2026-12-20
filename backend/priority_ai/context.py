"""Conservative contextual guards supplement (never replace) successful local NLI.

Bounded equipment requests: planned future work or an explicitly negated urgency
request is standard only in the absence of danger/disruption cues. An explicit
immediate need requires both a need/request construction and urgency context.
Unknown language/spelling/context retains NLI uncertainty + urgent fallback.
"""
import re

EQUIPMENT = re.compile(r"projector|پروجیکٹر", re.I)
NEGATED = re.compile(r"not\s+urgent|isn['’]?t\s+urgent|no\s+urgency|urgent\s+(?:nahi|nahin|nai)|فوری\s+نہیں|جلدی\s+نہیں", re.I)
FUTURE = re.compile(r"next\s+(?:week|month)|routine\s+maintenance|agle?\s+(?:haft|mahin)|aglay?\s+(?:haft|mahin)|اگلے\s+(?:ہفتے|مہینے)|معمول\s+کی\s+دیکھ", re.I)
NEED_NOW = re.compile(r"urgent\s+(?:need|requirement|request)|(?:need|require|chahiye|zaroorat).{0,35}(?:immediately|foran|abhi)|(?:foran|abhi).{0,35}(?:chahiye|zaroorat)|فوری\s+ضرورت|فوراً.{0,25}چاہیے", re.I)
RISK = re.compile(r"\b(fire|smoke|injur\w*|danger|threat\w*|harass\w*|gas|sparks?|collapsed?|cancel\w*|stopped|all\s+classes)\b|آگ|دھمکی|خطر|زخمی|بند|aag|dhamki|khatra|zakhmi|classes?\s+band", re.I)


def apply_context(result, title, description):
    if result.get("priority_level") is None:
        return result
    text = title.strip() + "\n" + description.strip()
    if not EQUIPMENT.search(text) or RISK.search(text):
        return result
    standard = bool(NEGATED.search(text) or FUTURE.search(text))
    immediate = bool(NEED_NOW.search(text)) and not standard
    if standard or immediate:
        route = "standard" if standard else "urgent"
        return {**result, "escalation_route": route, "priority_review_status": "context_confirmed",
                "ai_priority_reason": result["ai_priority_reason"] + f" Internal context policy selected {route}: equipment request with " +
                ("explicit negation/planned future timeframe and no recognized safety or major disruption cue." if standard else "an explicit immediate-need construction, without negation or a planned future timeframe.")}
    return result

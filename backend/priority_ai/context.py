"""Conservative contextual guards supplement (never replace) successful local NLI.

Bounded equipment requests: planned future work or an explicitly negated urgency
request is standard in the absence of danger/disruption cues. An explicit
immediate equipment request alone does not establish an emergency.
Unknown language/spelling/context requires review without manufacturing urgency.
"""
import re

ROUTING_POLICY = 'routing-v4'
MIN_URGENT_SCORE = .65
EMERGENCY = re.compile(
    r'\b(?:fire|firre|gas(?:s)?\s+leak\w*|leaking\s+gas|unconscious|cannot breathe|can.t breathe|'
    r'bleeding(?:\s+heavily)?|weapon|knife|electric(?:al)? shock|exposed (?:live )?(?:electrical )?wires?|'
    r'live (?:electrical )?wires?|death threat|threaten\w*.{0,30}(?:kill|attack)|'
    r'harass\w*|stalk\w*|sexual assault|ceiling.{0,20}(?:fall|collaps)|(?:dense|thick) (?:smoke|smke))\b'
    r'|آگ|بے ہوش|سانس نہیں|خون بہ|ہراساں|دھمکی|بجلی کا جھٹکا'
    r'|\b(?:aag|behosh|saans nahi|khoon|jaan se|dhamki)\b',re.I)
RISK_NEGATION = re.compile(r'\b(?:no|not|without|never)\s+(?:(?:a|an|any|one|person|student|has|been|was|actual|current|currently|immediate|active|longer|signs|of|there|is|dangerous)\s+){0,5}$',re.I)
PLANNED_SAFETY = re.compile(r'\b(?:drill|training|poster|lettering|exercise|inspection)\b',re.I)
ACTUAL_DANGER = re.compile(r'\b(?:spreading|burning|caught fire|broke out|trapped|injured|threatening|endangering|dangerous|exposed|unconscious|bleeding|leaking|found|detected)\b',re.I)


def serious_context(text):
    """Supplement ML with affirmative danger evidence, never category labels."""
    for clause in re.split(r'[.;!?\n]|\bbut\b|\blekin\b',text,flags=re.I):
        for match in EMERGENCY.finditer(clause):
            before=clause[max(0,match.start()-55):match.start()]
            after=clause[match.end():match.end()+20]
            if RISK_NEGATION.search(before) or re.match(r'\s+(?:nahi|nahin|نہیں)\b',after,re.I):continue
            if PLANNED_SAFETY.search(clause) and not ACTUAL_DANGER.search(clause):continue
            return True
    return False


def immediate_equipment_request(text):
    # Intent can request review, but is not evidence of an emergency.
    return bool(EQUIPMENT.search(text) and NEED_NOW.search(text) and not (NEGATED.search(text) or FUTURE.search(text)))


def urgent_decision(probability,text,threshold=MIN_URGENT_SCORE):
    return probability>=max(MIN_URGENT_SCORE,threshold) or serious_context(text)

EQUIPMENT = re.compile(r"projector|پروجیکٹر", re.I)
NEGATED = re.compile(r"not\s+urgent|isn['’]?t\s+urgent|no\s+urgency|urgent\s+(?:nahi|nahin|nai)|فوری\s+نہیں|جلدی\s+نہیں", re.I)
FUTURE = re.compile(r"next\s+(?:week|month)|routine\s+maintenance|agle?\s+(?:haft|mahin)|aglay?\s+(?:haft|mahin)|اگلے\s+(?:ہفتے|مہینے)|معمول\s+کی\s+دیکھ", re.I)
NEED_NOW = re.compile(r"\burgent\s+(?:need|requirement|request)|\b(?:need|require|chahiye|zaroorat).{0,35}(?:immediately|foran|abhi)|\b(?:foran|abhi).{0,35}(?:chahiye|zaroorat)|فوری\s+ضرورت|فوراً.{0,25}چاہیے", re.I)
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
        route = "standard"
        return {**result, "escalation_route": route, "priority_review_status": "context_confirmed" if standard else "pending",
                "ai_priority_reason": result["ai_priority_reason"] + f" Internal context policy selected {route}: equipment request with " +
                ("explicit negation/planned future timeframe and no recognized safety or major disruption cue." if standard else "an immediate equipment request without affirmative emergency context; review is separate from urgency.")}
    return result

import re
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from auth import get_current_user, get_db, require_frontend_origin
from assistant import config, index, ollama
from assistant.guides import load_guides
from assistant.tracking import lookup
from text_limits import validate_words

router = APIRouter(prefix="/api/assistant", tags=["Ask UniVoice"])
QUICK = {
    "student": [("How do I file a complaint?", "Main complaint kaise file karun?"),
                ("Check my latest complaint status", "Meri latest complaint ka status batao"),
                ("How do I set up my profile?", "Main apna profile kaise mukammal karun?")],
    "admin": [("How do I acknowledge and accept a complaint?", "Main complaint acknowledge aur accept kaise karun?"),
              ("When can I escalate a complaint?", "Main complaint kab escalate kar sakta hun?"),
              ("Check complaint status", "Complaint ka status batao")],
    "hod": [("How do I resolve a complaint?", "Main complaint resolve kaise karun?"),
            ("How do I mark a complaint In Progress?", "Main complaint In Progress kaise mark karun?"),
            ("How do HOD notifications work?", "HOD notifications kaise kaam karti hain?")],
}


def assistant_user(user=Depends(get_current_user)):
    if user.role not in QUICK:
        raise HTTPException(403, "This account cannot use Ask UniVoice.")
    return user


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=1000)
    language: Literal["auto", "en", "ur"] = "auto"
    tracking_id: str | None = Field(default=None, min_length=1, max_length=40)


def language_for(message, preferred):
    if preferred != "auto":
        return preferred
    return "ur" if re.search(r"\b(kaise|kese|kesay|meri|mera|mujhe|shikayat|batao|karun|karen|hai|kya|madad|dekha)\b", message, re.I) else "en"


def tracking_intent(message, explicit_id):
    if explicit_id:
        return explicit_id.strip(), False, True
    match = re.search(r"\bUV-[A-Za-z0-9-]{1,35}\b", message, re.I)
    if not match:
        match = re.search(r"(?:tracking(?:\s+id)?|complaint\s+id|\bid)\s*[:#]?\s*([A-Za-z0-9]+(?:-[A-Za-z0-9]+)+)\b", message, re.I)
        if match:
            return match.group(1), False, True
    if match:
        return match.group(0), False, True
    if re.fullmatch(r"[A-Z0-9]{2,12}-[A-Z0-9-]{1,27}", message.strip()):
        return message.strip(), False, True
    latest = bool(re.search(r"\b(latest|last complaint|aakhri|akhri|sab se nayi)\b", message, re.I))
    general = bool(re.search(r"(^how\b|\b(?:kaise|kese|kesay|kis tarah)\b)", message.strip(), re.I))
    specific = bool(re.search(r"\b(status|progress|peshraft|update|my complaint|meri complaint|meri shikayat|email sent|email delivered|email open|hod viewed)\b", message, re.I))
    return None, latest, latest or (specific and not general)


@router.get("/config")
def metadata(user=Depends(assistant_user)):
    return {"enabled": config.enabled(), "role": user.role, "read_only": True,
        "quick_actions": [{"en": en, "ur": ur} for en, ur in QUICK[user.role]]}


@router.post("/ask", dependencies=[Depends(require_frontend_origin)])
def ask(data: AskRequest, user=Depends(assistant_user), db: Session = Depends(get_db)):
    if not config.enabled():
        raise HTTPException(503, "Ask UniVoice is disabled.")
    message = data.message.strip()
    if not message:
        raise HTTPException(422, "Enter a question.")
    validate_words(message, "Question")
    language = language_for(message, data.language)
    if re.search(r"\b(priority|priorities|urgency|urgent|classifier|classification|model score|override)\b|ترجیح", message, re.I):
        return {"kind": "help", "source": "builtin", "language": language, "links": [],
                "answer": "Internal routing details are not available in the portal. You can check your complaint status and visible updates." if language == "en" else
                "Internal routing ki tafseel portal mein available nahin. Aap complaint ka status aur visible updates dekh sakte hain."}
    code, latest, tracking = tracking_intent(message, data.tracking_id)
    if tracking:
        if code or (latest and user.role == "student"):
            return lookup(db, user, language, code, latest and not code)
        return {"kind": "clarification", "source": "database", "language": language, "links": [],
            "answer": ("Tracking ID batayen. Student apni latest complaint ka status bhi poochh sakta hai." if language == "ur" else
                "Please provide the tracking ID. Students can also ask for their latest complaint.")}
    guides = [guide for guide in load_guides() if guide["role"] == user.role]
    normalized = message.casefold()
    def score(guide):
        return sum(len(term) for term in guide["terms"] if term in normalized)
    guide = max(guides, key=score)
    if not score(guide) or any(word in normalized for word in ("weather", "tax return", "stock price", "write code", "write python")):
        return {"kind": "help", "source": "builtin", "language": language, "links": [],
            "answer": "Mere UniVoice guides is sawal ko cover nahin karte. Apne portal ke task ke bare mein poochhen." if language == "ur" else
                      "The UniVoice guides do not cover that question. Please ask about a task in your portal."}
    answer = "\n".join(f"{i}. {step}" for i, step in enumerate(guide[language], 1))
    source = "builtin"
    try:
        if index.retrieve(user.role, guide):
            answer = ollama.answer(guide, language)
            source = "local_rag"
    except Exception:
        # Local model/index failures cannot interrupt help or database tracking.
        pass
    return {"kind": "help", "source": source, "language": language, "answer": answer,
            "sources": [guide["title"]], "links": guide["links"]}

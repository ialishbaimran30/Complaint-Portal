from staff.workflow import CLOSED, STATUS_LABELS, escalation_available_at, escalation_eligible


ACTION_LABELS = {
    "approve": "Approve screening",
    "reject": "Screen out",
    "assign": "Assign department",
    "status": "Update status",
    "escalate": "Escalate",
    "review": "Record review",
    "action": "Record action and keep open",
    "resolve": "Resolve complaint",
    "in_progress": "Mark In Progress",
    "escalation": "Escalation",
}

NOTE_REQUIRED = frozenset({"reject"})

EDITABLE_STATUSES = ("in_progress", "awaiting_review")

SCREENING_LABELS = {
    "pending": "Pending screening",
    "eligible": "Accepted",
    "screened_out": "Screened out",
}

ALERT_LABELS = {
    "admin_escalation": "Complaint escalated to the assigned HOD",
    "assignment": "Department assignment",
    "escalation": "Escalated complaint",
}


def options(labels):
    return [{"value": value, "label": label} for value, label in labels.items()]


def available_actions(user, complaint, case):
    if complaint.status in CLOSED:
        return []

    if user.role == "hod":
        return ["in_progress", "resolve"] if case and case.screening == "eligible" else []

    screening = case.screening if case else "pending"
    actions = []

    if screening == "pending":
        actions.extend(("approve", "reject"))

    if not case or case.escalated_at is None:
        actions.append("escalate")

    return actions


def action_fields(user, complaint, case, departments, blocker=None):
    return [
        {
            "action": action,
            "label": "Resolve Complaint" if user.role == "hod" and action == "resolve" else ACTION_LABELS[action],
            "note_required": action in NOTE_REQUIRED,
            "value_field": None,
            "enabled": (escalation_eligible(complaint, case) and not blocker if action == "escalate" else
                        complaint.status != "in_progress" if action == "in_progress" else True),
            "available_at": escalation_available_at(case, complaint) if action == "escalate" else None,
            "blocked_reason": blocker if action == "escalate" else None,
        }
        for action in available_actions(user, complaint, case)
    ]


def workspace_metadata(user):
    root = f"/{user.role}"
    navigation = [
        {"label": "Dashboard", "path": root},
        {"label": "Complaints", "path": f"{root}/complaints"},
    ]

    if user.role == "hod":
        navigation.append(
            {"label": "Notifications", "path": f"{root}/notifications"}
        )

    return {
        "brand": {"name": "UniVoice", "mark": "U"},
        "workspace": {
            "label": {
                "admin": "Admin workspace",
                "hod": "HOD workspace",
            }[user.role],
            "home_path": root,
            "navigation": navigation,
        },
        "copy": {
            "dashboard": {
                "heading": "Dashboard",
                "view_complaints": "View complaints",
            },
            "complaints": {
                "heading": "Complaints",
                "search": "Search",
                "search_placeholder": "Title or tracking code",
                "status": "Status",
                "department": "Department",
                "escalated": "Escalated",
                "all_statuses": "All statuses",
                "all_departments": "All departments",
                "apply_filters": "Apply filters",
                "empty": "No complaints match these filters.",
                "complaint": "Complaint",
                "screening": "Screening",
                "previous": "Previous",
                "next": "Next",
                "page": "Page",
            },
            "detail": {
                "back": "Complaints",
                "heading": "Complaint details",
                "actions": "Complaint actions",
                "evidence": "Evidence",
                "history": "Staff history",
                "empty_history": "No staff actions recorded.",
                "anonymous": "Anonymous",
                "escalated": "Escalated",
                "reviewed": "Reviewed",
                "resolved": "Resolved",
                "action": "Action",
                "choose_action": "Select an action",
                "choose_option": "Select an option",
                "required_note": "Staff note (required)",
                "optional_note": "Staff note (optional)",
                "save": "Save action",
                "saving": "Saving…",
            },
            "notifications": {
                "heading": "Notifications",
                "empty": "No notifications.",
            },
            "common": {
                "logout": "Logout",
                "toggle_sidebar": "Toggle sidebar",
                "loading": "Loading…",
            },
        },
    }

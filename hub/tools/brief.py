"""Daily brief: gathers what the other integrations know about today.

Add calendar or weather here as the team builds those tools.
"""
from datetime import datetime

from .email import list_email
from .notes import search_notes


def daily_brief() -> dict:
    """Collect the material for the user's daily brief: date, time, email and recent notes.
    Summarize the result for the user in a few spoken sentences."""
    now = datetime.now()
    brief = {
        "date": now.strftime("%A %d %B %Y"),
        "time": now.strftime("%H:%M"),
        "recent_notes": search_notes("", limit=5),
    }
    try:
        inbox = list_email("", limit=10)
        unread = [m for m in inbox["messages"] if m["unread"]]
        brief["email"] = {
            "backend": inbox["backend"],
            "unread": len(unread),
            "top_subjects": [m["subject"] for m in unread[:3]],
        }
    except Exception as exc:
        brief["email"] = f"Email not available: {exc}"
    return brief

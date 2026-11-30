"""Daily brief: gathers what the other integrations know about today.

Add email, calendar or weather here as the team builds those tools.
"""
from datetime import datetime

from .gmail import inbox
from .notes import search_notes
from .study import study_schedule


def daily_brief() -> dict:
    """Collect the material for the student's daily brief: date, time, what to study again,
    recent emails and notes. Summarize the result in a few spoken sentences."""
    now = datetime.now()
    mail = inbox(3)
    return {
        "date": now.strftime("%A %d %B %Y"),
        "time": now.strftime("%H:%M"),
        "study_next": study_schedule(3),
        "email": mail["emails"] if mail["connected"] else mail["note"],
        "recent_notes": search_notes("", limit=3),
    }

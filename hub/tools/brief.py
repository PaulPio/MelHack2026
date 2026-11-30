"""Daily brief: gathers what the other integrations know about today.

Add email, calendar or weather here as the team builds those tools.
"""
from datetime import datetime

from .notes import search_notes


def daily_brief() -> dict:
    """Collect the material for the user's daily brief: date, time and recent notes.
    Summarize the result for the user in a few spoken sentences."""
    now = datetime.now()
    return {
        "date": now.strftime("%A %d %B %Y"),
        "time": now.strftime("%H:%M"),
        "recent_notes": search_notes("", limit=5),
        "email": "Email integration not connected yet.",
    }

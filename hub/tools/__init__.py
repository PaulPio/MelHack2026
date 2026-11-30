"""Every function in TOOLS is a tool the agent can call.

To add an integration: write a module here with typed, documented functions,
then add them to TOOLS. Start read-only; anything that sends or writes outside
local notes must be confirmed by the user first (the system prompt enforces this).
"""
from .brief import daily_brief
from .gmail import recent_emails
from .notes import save_note, search_notes
from .study import log_study_session, study_schedule

TOOLS = [
    log_study_session,
    study_schedule,
    recent_emails,
    save_note,
    search_notes,
    daily_brief,
]

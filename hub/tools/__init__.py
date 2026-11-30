"""Every function in TOOLS is a tool the agent can call.

To add an integration: write a module here with typed, documented functions,
then add them to TOOLS. Start read-only; anything that sends or writes outside
local notes must be confirmed by the user first (the system prompt enforces this).
"""
from .brief import daily_brief
from .notes import save_note, search_notes

TOOLS = [
    save_note,
    search_notes,
    daily_brief,
]

"""Every function in TOOLS is a tool the agent can call.

To add an integration: write a module here with typed, documented functions,
then add them to TOOLS. Start read-only; anything that sends or writes outside
local notes must be confirmed by the user first (see confirm.py and the system prompt).
"""
from .brief import daily_brief
from .email import draft_email, list_email, read_email, send_email
from .notes import save_note, search_notes
from .notion import read_notion_page, save_notion_note, search_notion
from .web import web_search

TOOLS = [
    save_note,
    search_notes,
    daily_brief,
    list_email,
    read_email,
    draft_email,
    send_email,
    search_notion,
    read_notion_page,
    save_notion_note,
    web_search,
]

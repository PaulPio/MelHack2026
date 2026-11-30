"""The confirmation gate: anything that leaves the hub needs an explicit yes.

The model asks "send it?"; the user says yes; only then does send_email pass.
A pending action expires so a late "yes" cannot send something stale.
"""
import re
import time

TTL = 300.0

_YES = re.compile(r"\b(yes|yeah|yep|sure|ok|okay|do it|send it|go ahead|confirm|correct)\b", re.I)
_NO = re.compile(r"\b(no|nope|cancel|stop|don'?t|never mind|wait)\b", re.I)


def is_affirmative(text: str) -> bool:
    """True when the text is a clear yes and not also a no."""
    return bool(_YES.search(text or "")) and not _NO.search(text or "")


def is_negative(text: str) -> bool:
    return bool(_NO.search(text or "")) and not _YES.search(text or "")


class Confirm:
    def __init__(self, ttl: float = TTL, clock=time.monotonic):
        self.ttl = ttl
        self.clock = clock
        self.pending: dict | None = None
        self.last_text = ""

    def register(self, action: str, preview: str = "", **args) -> dict:
        """Remember an action the model wants to take, waiting for the user's yes."""
        self.pending = {
            "action": action,
            "args": args,
            "preview": preview,
            "created": self.clock(),
        }
        # A fresh request needs a fresh yes: an old "yes" cannot authorise it.
        self.last_text = ""
        return self.pending

    def peek(self) -> dict | None:
        if self.pending and self._expired():
            self.pending = None
        return self.pending

    def clear(self) -> None:
        self.pending = None

    def remember(self, text: str) -> None:
        """Record a user utterance; an explicit no drops the pending action."""
        self.last_text = text or ""
        if self.pending and is_negative(self.last_text):
            self.pending = None

    def check(self, action: str, **args) -> str:
        """ok, missing, mismatch, expired or denied."""
        if not self.pending:
            return "missing"
        if self._expired():
            self.pending = None
            return "expired"
        if self.pending["action"] != action:
            return "mismatch"
        if args and any(self.pending["args"].get(k) != v for k, v in args.items()):
            return "mismatch"
        if not is_affirmative(self.last_text):
            return "denied"
        return "ok"

    def _expired(self) -> bool:
        return self.pending is not None and (self.clock() - self.pending["created"]) > self.ttl


gate = Confirm()

"""Study tracker for Muse: logs what the student studied and says when to review it again.

Uses spaced repetition. Each time a topic is studied the gap before the next review grows
(1, 2, 4, 7, 14, 30 days), stretched when confidence is high and shortened when it is low.
"""
import json
from datetime import datetime, timedelta

import config

STUDY_FILE = config.DATA_DIR / "study.jsonl"
GAPS_DAYS = [1, 2, 4, 7, 14, 30]
CONFIDENCE_FACTOR = {1: 0.5, 2: 0.75, 3: 1.0, 4: 1.25, 5: 1.5}


def _load() -> list[dict]:
    if not STUDY_FILE.exists():
        return []
    with STUDY_FILE.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _when(due: datetime, now: datetime) -> str:
    """Plain-English due date, good for speaking aloud."""
    if due <= now:
        return "due now"
    days = (due.date() - now.date()).days
    if days == 0:
        return f"today at {due.strftime('%H:%M')}"
    if days == 1:
        return "tomorrow"
    return f"in {days} days"


def topics(now: datetime | None = None) -> list[dict]:
    """Every topic with its next review time, soonest first."""
    now = now or datetime.now()
    by_topic: dict[str, dict] = {}
    for s in _load():
        key = s["topic"].strip().lower()
        t = by_topic.setdefault(key, {"topic": s["topic"].strip(), "sessions": 0})
        t["sessions"] += 1
        t["last_studied"] = s["at"]
        t["confidence"] = s["confidence"]
    out = []
    for t in by_topic.values():
        gap = GAPS_DAYS[min(t["sessions"] - 1, len(GAPS_DAYS) - 1)] * CONFIDENCE_FACTOR[t["confidence"]]
        due = datetime.fromisoformat(t["last_studied"]) + timedelta(days=gap)
        t["next_due"] = due.isoformat(timespec="minutes")
        t["due_in"] = _when(due, now)
        t["status"] = "due" if due <= now else "soon" if due - now <= timedelta(days=2) else "later"
        out.append(t)
    out.sort(key=lambda t: t["next_due"])
    return out


def overview() -> dict:
    """Everything the dashboard needs: topics plus minutes studied on each of the last 7 days."""
    now = datetime.now()
    days = [(now - timedelta(days=i)).date() for i in range(6, -1, -1)]
    minutes = {d.isoformat(): 0 for d in days}
    sessions = {d.isoformat(): 0 for d in days}
    for s in _load():
        day = s["at"][:10]
        if day in minutes:
            minutes[day] += s.get("minutes", 0)
            sessions[day] += 1
    week = [
        {"day": d.strftime("%a").upper(), "date": d.isoformat(),
         "minutes": minutes[d.isoformat()], "sessions": sessions[d.isoformat()]}
        for d in days
    ]
    return {"topics": topics(now), "week": week}


def log_study_session(topic: str, confidence: int = 3, minutes: int = 25) -> dict:
    """Record that the student just studied a topic, and get back when to review it next.

    Args:
        topic: What was studied, for example "organic chemistry" or "chapter 4 calculus".
        confidence: How well the student feels they know it, from 1 (lost) to 5 (solid). Ask if unsure; use 3 if they do not say.
        minutes: How long the session lasted in minutes.
    """
    confidence = max(1, min(5, int(confidence)))
    entry = {"topic": topic.strip(), "confidence": confidence, "minutes": int(minutes),
             "at": datetime.now().isoformat(timespec="minutes")}
    with STUDY_FILE.open("a") as f:
        f.write(json.dumps(entry) + "\n")
    key = entry["topic"].lower()
    nxt = next(t for t in topics() if t["topic"].lower() == key)
    return {"logged": entry["topic"], "review_again": nxt["due_in"], "next_due": nxt["next_due"]}


def study_schedule(limit: int = 5) -> list[dict]:
    """What the student should study again and when, soonest first. Use this to answer
    "what should I study?" or "when do I review X?". An empty list means nothing is logged yet.

    Args:
        limit: Maximum number of topics to return.
    """
    return [
        {"topic": t["topic"], "due": t["due_in"], "confidence": t["confidence"], "sessions": t["sessions"]}
        for t in topics()[:limit]
    ]

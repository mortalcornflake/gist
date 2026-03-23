"""Trip-level memory — aggregates context across sessions within a trip.

A trip groups sessions together and accumulates learnings (cultural notes,
price references, vocabulary) that carry forward into future sessions'
Gemini prompts. This gives Gist cross-session recall within a trip.
"""

import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

AWST = timezone(timedelta(hours=8))
DATA_DIR = Path(__file__).parent.parent / "data"
TRIPS_DIR = DATA_DIR / "trips"
ACTIVE_TRIP_FILE = DATA_DIR / "active_trip.json"

# Safety regex for trip IDs
_SAFE_TRIP_ID = re.compile(r'^[\w\-\.]+$')

# Max learnings to inject into Gemini prompt (keep it focused)
MAX_PROMPT_LEARNINGS = 30


def _ensure_dirs():
    TRIPS_DIR.mkdir(parents=True, exist_ok=True)


def _trip_path(trip_id: str) -> Path:
    if not _SAFE_TRIP_ID.match(trip_id) or '..' in trip_id:
        raise ValueError(f"Invalid trip_id: {trip_id}")
    return TRIPS_DIR / f"{trip_id}.json"


def _load_trip(trip_id: str) -> Optional[dict]:
    path = _trip_path(trip_id)
    if path.exists():
        return json.loads(path.read_text())
    return None


def _save_trip(trip_id: str, data: dict) -> None:
    _ensure_dirs()
    path = _trip_path(trip_id)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))


def create_trip(
    trip_id: str,
    name: str,
    languages: list[str] = None,
    activate: bool = True,
) -> dict:
    """Create a new trip and optionally set it as active."""
    _ensure_dirs()
    now = datetime.now(AWST).isoformat()
    trip = {
        "trip_id": trip_id,
        "name": name,
        "created_at": now,
        "languages": languages or [],
        "session_ids": [],
        "learnings": [],
    }
    _save_trip(trip_id, trip)

    if activate:
        set_active_trip(trip_id)

    return trip


def get_trip(trip_id: str) -> Optional[dict]:
    return _load_trip(trip_id)


def list_trips() -> list[dict]:
    _ensure_dirs()
    results = []
    for f in sorted(TRIPS_DIR.glob("*.json"), reverse=True):
        try:
            data = json.loads(f.read_text())
            results.append({
                "trip_id": data["trip_id"],
                "name": data["name"],
                "created_at": data["created_at"],
                "session_count": len(data.get("session_ids", [])),
                "learning_count": len(data.get("learnings", [])),
                "languages": data.get("languages", []),
            })
        except (json.JSONDecodeError, KeyError):
            continue
    return results


def set_active_trip(trip_id: str) -> None:
    """Set a trip as the active trip. New sessions auto-associate with it."""
    trip = _load_trip(trip_id)
    if not trip:
        raise ValueError(f"Trip not found: {trip_id}")
    ACTIVE_TRIP_FILE.write_text(json.dumps({"trip_id": trip_id}))


def clear_active_trip() -> None:
    """Deactivate the current trip."""
    if ACTIVE_TRIP_FILE.exists():
        ACTIVE_TRIP_FILE.unlink()


def get_active_trip_id() -> Optional[str]:
    """Get the currently active trip ID, or None."""
    if not ACTIVE_TRIP_FILE.exists():
        return None
    try:
        data = json.loads(ACTIVE_TRIP_FILE.read_text())
        return data.get("trip_id")
    except (json.JSONDecodeError, KeyError):
        return None


def get_active_trip() -> Optional[dict]:
    """Get the full active trip data."""
    trip_id = get_active_trip_id()
    if not trip_id:
        return None
    return _load_trip(trip_id)


def link_session(trip_id: str, session_id: str) -> None:
    """Associate a session with a trip."""
    trip = _load_trip(trip_id)
    if not trip:
        raise ValueError(f"Trip not found: {trip_id}")
    if session_id not in trip["session_ids"]:
        trip["session_ids"].append(session_id)
        _save_trip(trip_id, trip)


def add_learning(trip_id: str, learning: str, category: str = "cultural",
                 source_session: str = None) -> bool:
    """Add a learning to a trip's accumulated memory. Returns False if duplicate."""
    trip = _load_trip(trip_id)
    if not trip:
        raise ValueError(f"Trip not found: {trip_id}")

    # Deduplicate — check if substantially similar learning exists
    normalized = _normalize_for_dedup(learning)
    for existing in trip.get("learnings", []):
        if _normalize_for_dedup(existing["text"]) == normalized:
            return False

    trip["learnings"].append({
        "text": learning,
        "category": category,
        "source_session": source_session,
        "added_at": datetime.now(AWST).isoformat(),
    })
    _save_trip(trip_id, trip)
    return True


def _normalize_for_dedup(text: str) -> str:
    """Normalize text for deduplication — lowercase, strip whitespace/punctuation."""
    text = text.lower().strip()
    text = re.sub(r'[^\w\s]', '', text)
    text = re.sub(r'\s+', ' ', text)
    return text


def get_trip_context_for_prompt(trip_id: str) -> str:
    """Build trip context string for injection into Gemini translation prompt.

    Returns a compact summary of accumulated trip learnings, formatted
    for the interpreter prompt. Empty string if no learnings.
    """
    trip = _load_trip(trip_id)
    if not trip:
        return ""

    learnings = trip.get("learnings", [])
    if not learnings:
        return ""

    # Take the most recent learnings (capped for prompt size)
    recent = learnings[-MAX_PROMPT_LEARNINGS:]

    lines = []
    for l in recent:
        lines.append(f"- {l['text']}")

    return "\n".join(lines)


def extract_and_store_learning(trip_id: str, cultural_notes: str,
                               session_id: str = None) -> bool:
    """Extract a learning from cultural_notes and store in trip memory.

    Returns True if a new learning was added, False if duplicate or empty.
    """
    if not cultural_notes or not cultural_notes.strip():
        return False

    # Cultural notes from Gemini are already well-formed single insights
    return add_learning(
        trip_id=trip_id,
        learning=cultural_notes.strip(),
        category="cultural",
        source_session=session_id,
    )

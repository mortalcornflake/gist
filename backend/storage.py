"""Storage layer for Gist sessions — audio files + structured JSON."""

import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

from models import Utterance, SessionSummary, SessionDetail

AWST = timezone(timedelta(hours=8))
DATA_DIR = Path(__file__).parent.parent / "data"

# Session IDs must be alphanumeric with hyphens, underscores, dots
_SAFE_SESSION_ID = re.compile(r'^[\w\-\.]+$')


def _session_dir(session_id: str) -> Path:
    if not _SAFE_SESSION_ID.match(session_id) or '..' in session_id:
        raise ValueError(f"Invalid session_id: {session_id}")
    d = DATA_DIR / "sessions" / session_id
    resolved = d.resolve()
    if not str(resolved).startswith(str((DATA_DIR / "sessions").resolve())):
        raise ValueError("Path traversal detected")
    d.mkdir(parents=True, exist_ok=True)
    (d / "audio").mkdir(exist_ok=True)
    return d


def _load_conversation(session_id: str) -> dict:
    path = _session_dir(session_id) / "conversation.json"
    if path.exists():
        return json.loads(path.read_text())
    return {"utterances": [], "languages": set()}


def _save_conversation(session_id: str, data: dict) -> None:
    path = _session_dir(session_id) / "conversation.json"
    save_data = {**data}
    if isinstance(save_data.get("languages"), set):
        save_data["languages"] = sorted(save_data["languages"])
    path.write_text(json.dumps(save_data, indent=2, ensure_ascii=False))


def _load_session_meta(session_id: str) -> dict:
    path = _session_dir(session_id) / "session.json"
    if path.exists():
        return json.loads(path.read_text())
    return {}


def _save_session_meta(session_id: str, meta: dict) -> None:
    path = _session_dir(session_id) / "session.json"
    path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))


def create_session(session_id: str, label: Optional[str] = None,
                   target_language: Optional[str] = None,
                   latitude: Optional[float] = None,
                   longitude: Optional[float] = None,
                   trip_id: Optional[str] = None) -> str:
    _session_dir(session_id)
    now = datetime.now(AWST).isoformat()
    meta = {
        "session_id": session_id,
        "created_at": now,
        "label": label,
        "target_language": target_language,
        "latitude": latitude,
        "longitude": longitude,
        "context_notes": [],
        "trip_id": trip_id,
    }
    _save_session_meta(session_id, meta)
    _save_conversation(session_id, {"utterances": [], "languages": []})
    return now


def get_session_trip_id(session_id: str) -> Optional[str]:
    """Get the trip_id associated with a session, if any."""
    meta = _load_session_meta(session_id)
    return meta.get("trip_id")


def add_context_note(session_id: str, context: str) -> None:
    """Add a context note from the English speaker to help the interpreter."""
    meta = _load_session_meta(session_id)
    notes = meta.get("context_notes", [])
    notes.append({
        "text": context,
        "timestamp": datetime.now(AWST).isoformat(),
    })
    meta["context_notes"] = notes
    _save_session_meta(session_id, meta)


def get_context_notes(session_id: str) -> list[dict]:
    """Get all context notes for a session."""
    meta = _load_session_meta(session_id)
    return meta.get("context_notes", [])


def save_audio(session_id: str, index: int, speaker: str, audio_bytes: bytes) -> str:
    filename = f"{index:03d}_{speaker}.webm"
    audio_path = _session_dir(session_id) / "audio" / filename
    audio_path.write_bytes(audio_bytes)
    return filename


def add_utterance(session_id: str, utterance: dict) -> int:
    conv = _load_conversation(session_id)
    utterances = conv.get("utterances", [])
    languages = set(conv.get("languages", []))

    index = len(utterances)
    utterance["index"] = index
    utterances.append(utterance)

    detected = utterance.get("detected_language")
    if detected:
        languages.add(detected)

    conv["utterances"] = utterances
    conv["languages"] = languages
    _save_conversation(session_id, conv)
    return index


def get_conversation_history(session_id: str) -> list[dict]:
    conv = _load_conversation(session_id)
    return conv.get("utterances", [])


def get_target_language(session_id: str) -> Optional[str]:
    meta = _load_session_meta(session_id)
    return meta.get("target_language")


def list_sessions() -> list[SessionSummary]:
    sessions_dir = DATA_DIR / "sessions"
    if not sessions_dir.exists():
        return []

    results = []
    for d in sorted(sessions_dir.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        meta = {}
        meta_path = d / "session.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text())

        conv_path = d / "conversation.json"
        utterance_count = 0
        languages = []
        if conv_path.exists():
            conv = json.loads(conv_path.read_text())
            utterance_count = len(conv.get("utterances", []))
            languages = conv.get("languages", [])

        results.append(SessionSummary(
            session_id=d.name,
            created_at=meta.get("created_at", ""),
            utterance_count=utterance_count,
            languages=languages,
            location_name=meta.get("label"),
        ))

    return results


def get_session(session_id: str) -> Optional[SessionDetail]:
    session_dir = DATA_DIR / "sessions" / session_id
    if not session_dir.exists():
        return None

    meta = _load_session_meta(session_id)
    conv = _load_conversation(session_id)

    utterances = []
    for u in conv.get("utterances", []):
        utterances.append(Utterance(
            index=u["index"],
            speaker=u["speaker"],
            timestamp=u["timestamp"],
            original_transcript=u["original_transcript"],
            detected_language=u["detected_language"],
            literal_translation=u["literal_translation"],
            interpreted_translation=u["interpreted_translation"],
            cultural_notes=u.get("cultural_notes"),
            audio_filename=u.get("audio_filename"),
            image_filename=u.get("image_filename"),
            latitude=u.get("latitude"),
            longitude=u.get("longitude"),
        ))

    return SessionDetail(
        session_id=session_id,
        created_at=meta.get("created_at", ""),
        utterances=utterances,
        languages=conv.get("languages", []),
        location_name=meta.get("label"),
    )

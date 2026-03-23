"""Gist — AI Interpreter backend.

Two-speaker push-to-talk interpreter powered by Groq Whisper + Gemini.
"""

import asyncio
import hashlib
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, File, Form, UploadFile, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import analytics
import interpreter
import storage
import trips
from models import (
    InterpretResponse,
    NewSessionRequest,
    NewSessionResponse,
    NewTripRequest,
    SessionDetail,
    SessionSummary,
    SetContextRequest,
    TranslationResult,
    TripDetail,
    TripResponse,
    TripSummary,
)

logger = logging.getLogger(__name__)

AWST = timezone(timedelta(hours=8))
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
MAX_AUDIO_SIZE = 10 * 1024 * 1024  # 10MB
ALLOWED_AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/aac", "audio/x-m4a"}
API_TOKEN = os.environ.get("API_TOKEN", "")
ANALYTICS_API_KEY = os.environ.get("ANALYTICS_API_KEY", "")


def _compute_build_version() -> str:
    """Content hash of frontend files — changes when any asset changes."""
    h = hashlib.md5()
    for f in sorted(FRONTEND_DIR.iterdir()):
        if f.is_file() and f.suffix in ('.html', '.css', '.js'):
            h.update(f.read_bytes())
    return h.hexdigest()[:8]


BUILD_VERSION = _compute_build_version()


@asynccontextmanager
async def lifespan(app: FastAPI):
    (Path(__file__).parent.parent / "data" / "sessions").mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="Gist", docs_url=None, redoc_url=None, lifespan=lifespan)

# CORS
allowed_origins = os.environ.get("ALLOWED_ORIGINS", "").split(",")
allowed_origins = [o.strip() for o in allowed_origins if o.strip()]
if not allowed_origins:
    allowed_origins = ["https://interpreter.modicum.studio"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def auth_check(request: Request, call_next):
    """Simple bearer token auth for API endpoints. Static files and analytics events are public."""
    path = request.url.path
    # /api/events is public (frontend tracking), /api/analytics is protected by its own key
    if API_TOKEN and path.startswith("/api/") and path not in ("/api/events", "/api/analytics"):
        auth = request.headers.get("Authorization", "")
        if auth != f"Bearer {API_TOKEN}":
            return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(self), microphone=(self)"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "media-src 'self' blob:; "
        "worker-src 'self'"
    )
    # Prevent browser caching of frontend assets — SW handles offline fallback
    path = request.url.path
    if path.endswith(('.html', '.css', '.js')) or path == '/' or path == '':
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


# --- Health ---

@app.get("/health")
async def health():
    return {"status": "ok", "service": "gist"}


# --- Sessions ---

@app.post("/api/sessions", response_model=NewSessionResponse)
async def create_session(req: NewSessionRequest, request: Request):
    import secrets
    session_id = f"{datetime.now(AWST).strftime('%Y-%m-%dT%H-%M-%S')}_{secrets.token_hex(3)}"
    if req.label:
        safe_label = "".join(c if c.isalnum() or c in "-_ " else "" for c in req.label[:50])
        safe_label = safe_label.strip().replace(" ", "-").lower()
        if safe_label:
            session_id = f"{session_id}_{safe_label}"

    # Auto-link to active trip
    active_trip_id = trips.get_active_trip_id()

    created_at = storage.create_session(
        session_id, label=req.label,
        target_language=req.target_language,
        latitude=req.latitude, longitude=req.longitude,
        trip_id=active_trip_id,
    )

    # Register session with trip
    if active_trip_id:
        try:
            trips.link_session(active_trip_id, session_id)
        except ValueError:
            logger.warning(f"Active trip {active_trip_id} not found, skipping link")

    # Track session creation
    analytics.log_usage(
        session_id=session_id, event_type="session_create",
        language=req.target_language,
        latitude=req.latitude, longitude=req.longitude,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )

    return NewSessionResponse(session_id=session_id, created_at=created_at)


@app.get("/api/sessions", response_model=list[SessionSummary])
async def list_sessions():
    return storage.list_sessions()


@app.get("/api/sessions/{session_id}", response_model=SessionDetail)
async def get_session(session_id: str):
    detail = storage.get_session(session_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Session not found")
    return detail


# --- Context Notes (English speaker → interpreter) ---

@app.post("/api/context")
async def add_context(req: SetContextRequest):
    """Add a context note from the English speaker to help the interpreter.
    e.g. 'I'm at a pharmacy trying to buy cold medicine' or 'negotiating price for a motorbike rental'
    """
    storage.add_context_note(req.session_id, req.context)
    return {"status": "ok", "context": req.context}


# --- Transcribe (voice-to-text only, for context notes) ---

@app.post("/api/transcribe")
async def transcribe_audio_only(
    audio: UploadFile = File(...),
):
    """Transcribe audio to text without translation. Used for voice context notes."""
    # Strip codec params (e.g. "audio/webm;codecs=opus" → "audio/webm")
    base_type = audio.content_type.split(";")[0].strip() if audio.content_type else None
    if base_type and base_type not in ALLOWED_AUDIO_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported audio format: {audio.content_type}")

    audio_bytes = await audio.read()
    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(status_code=413, detail="Audio file too large (max 10MB)")
    if len(audio_bytes) < 100:
        raise HTTPException(status_code=400, detail="Audio too short")

    try:
        audio_ct = audio.content_type or "audio/webm"
        audio_fn = audio.filename or "audio.webm"
        result = await interpreter.transcribe_audio(audio_bytes, filename=audio_fn, content_type=audio_ct)
    except RuntimeError as e:
        logger.error(f"Transcription failed: {e}")
        raise HTTPException(status_code=502, detail="Transcription service temporarily unavailable")

    return {"text": result["text"], "language": result["language"]}


# --- Interpret ---

@app.post("/api/interpret", response_model=InterpretResponse)
async def interpret_audio(
    request: Request,
    audio: UploadFile = File(...),
    session_id: str = Form(...),
    speaker: str = Form(...),
    latitude: float = Form(None),
    longitude: float = Form(None),
    geo_accuracy: float = Form(None),
    target_language: str = Form(None),
):
    """Process an audio recording: transcribe → translate → store → return."""
    t_start = time.monotonic()

    if speaker not in ("speaker_a", "speaker_b"):
        raise HTTPException(status_code=400, detail="speaker must be 'speaker_a' or 'speaker_b'")

    # Validate audio content type — strip codec params (e.g. "audio/webm;codecs=opus" → "audio/webm")
    base_type = audio.content_type.split(";")[0].strip() if audio.content_type else None
    if base_type and base_type not in ALLOWED_AUDIO_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported audio format: {audio.content_type}")

    # Validate target_language if provided
    if target_language and target_language.lower() not in interpreter.VALID_LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported target language: {target_language}")

    audio_bytes = await audio.read()
    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(status_code=413, detail="Audio file too large (max 10MB)")
    if len(audio_bytes) < 100:
        raise HTTPException(status_code=400, detail="Audio file too small — recording may have failed")

    # Validate session exists
    try:
        history = storage.get_conversation_history(session_id)
        context_notes = storage.get_context_notes(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session ID")

    # Resolve target language from session if not specified
    effective_target = target_language or storage.get_target_language(session_id)

    # Load trip context if session belongs to a trip
    trip_context_str = None
    session_trip_id = storage.get_session_trip_id(session_id)
    if session_trip_id:
        trip_context_str = trips.get_trip_context_for_prompt(session_trip_id)

    # Step 1: Transcribe with Whisper via Groq
    try:
        audio_ct = audio.content_type or "audio/webm"
        audio_fn = audio.filename or "audio.webm"
        transcription = await interpreter.transcribe_audio(audio_bytes, filename=audio_fn, content_type=audio_ct)
    except RuntimeError as e:
        logger.error(f"Transcription failed: {e}")
        raise HTTPException(status_code=502, detail="Transcription service temporarily unavailable")
    transcript = transcription["text"]
    detected_language = transcription["language"]

    if not transcript:
        raise HTTPException(status_code=422, detail="Could not transcribe audio — no speech detected")

    # Step 2: Translate with Gemini (with trip context)
    try:
        translation = await interpreter.translate(
            transcript=transcript,
            detected_language=detected_language,
            speaker=speaker,
            conversation_history=history,
            context_notes=context_notes,
            target_language=effective_target,
            trip_context=trip_context_str,
        )
    except (RuntimeError, asyncio.TimeoutError) as e:
        logger.error(f"Translation failed: {e}")
        raise HTTPException(status_code=502, detail="Translation service temporarily unavailable")

    # Step 3: Store audio
    next_index = len(history)
    audio_filename = storage.save_audio(session_id, next_index, speaker, audio_bytes)

    # Step 4: Store utterance
    now = datetime.now(AWST).isoformat()
    utterance_data = {
        "speaker": speaker,
        "timestamp": now,
        "original_transcript": transcript,
        "detected_language": detected_language,
        "literal_translation": translation["literal_translation"],
        "interpreted_translation": translation["interpreted_translation"],
        "cultural_notes": translation.get("cultural_notes"),
        "audio_filename": audio_filename,
        "latitude": latitude,
        "longitude": longitude,
    }
    stored_index = storage.add_utterance(session_id, utterance_data)

    # Accumulate cultural notes into trip memory
    if session_trip_id and translation.get("cultural_notes"):
        try:
            trips.extract_and_store_learning(
                trip_id=session_trip_id,
                cultural_notes=translation["cultural_notes"],
                session_id=session_id,
            )
        except Exception as e:
            logger.warning(f"Failed to store trip learning: {e}")

    # Track usage
    duration_ms = int((time.monotonic() - t_start) * 1000)
    analytics.log_usage(
        session_id=session_id, event_type="interpret",
        speaker=speaker, language=effective_target or detected_language,
        latitude=latitude, longitude=longitude,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        duration_ms=duration_ms,
    )

    return InterpretResponse(
        session_id=session_id,
        utterance_index=stored_index,
        speaker=speaker,
        timestamp=now,
        translation=TranslationResult(
            original_transcript=transcript,
            detected_language=detected_language,
            literal_translation=translation["literal_translation"],
            interpreted_translation=translation["interpreted_translation"],
            cultural_notes=translation.get("cultural_notes"),
        ),
        audio_filename=audio_filename,
    )


# --- Analytics ---

class EventsBatch(BaseModel):
    events: list[dict]


@app.post("/api/events")
async def receive_events(batch: EventsBatch, request: Request):
    """Receive batched frontend analytics events. Public endpoint."""
    if len(batch.events) > 50:
        raise HTTPException(status_code=400, detail="Max 50 events per batch")
    analytics.log_events_batch(
        batch.events,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return {"status": "ok", "count": len(batch.events)}


@app.get("/api/analytics")
async def get_analytics(request: Request, days: int = 7):
    """Aggregated analytics summary. Protected by ANALYTICS_API_KEY."""
    if ANALYTICS_API_KEY:
        auth = request.headers.get("Authorization", "")
        if auth != f"Bearer {ANALYTICS_API_KEY}":
            raise HTTPException(status_code=401, detail="Unauthorized")
    if days < 1 or days > 365:
        days = 7
    return analytics.get_summary(days=days)


# --- Trips ---

@app.post("/api/trips", response_model=TripResponse)
async def create_trip(req: NewTripRequest):
    """Create a new trip. Optionally set as active (default: True)."""
    import secrets
    trip_id = f"{datetime.now(AWST).strftime('%Y-%m-%d')}_{secrets.token_hex(3)}"
    safe_name = "".join(c if c.isalnum() or c in "-_ " else "" for c in req.name[:50])
    safe_name = safe_name.strip().replace(" ", "-").lower()
    if safe_name:
        trip_id = f"{trip_id}_{safe_name}"

    trip = trips.create_trip(
        trip_id=trip_id,
        name=req.name,
        languages=req.languages,
        activate=req.activate,
    )
    return TripResponse(
        trip_id=trip["trip_id"],
        name=trip["name"],
        created_at=trip["created_at"],
    )


@app.get("/api/trips", response_model=list[TripSummary])
async def list_trips_endpoint():
    return trips.list_trips()


@app.get("/api/trips/active")
async def get_active_trip():
    """Get the currently active trip, or null."""
    trip = trips.get_active_trip()
    if not trip:
        return {"trip": None}
    return {"trip": {
        "trip_id": trip["trip_id"],
        "name": trip["name"],
        "created_at": trip["created_at"],
        "session_count": len(trip.get("session_ids", [])),
        "learning_count": len(trip.get("learnings", [])),
    }}


@app.post("/api/trips/{trip_id}/activate")
async def activate_trip(trip_id: str):
    try:
        trips.set_active_trip(trip_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Trip not found")
    return {"status": "ok", "active_trip": trip_id}


@app.post("/api/trips/deactivate")
async def deactivate_trip():
    trips.clear_active_trip()
    return {"status": "ok"}


@app.get("/api/trips/{trip_id}", response_model=TripDetail)
async def get_trip(trip_id: str):
    trip = trips.get_trip(trip_id)
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    return TripDetail(**trip)


# --- Version ---

@app.get("/api/version")
async def get_version():
    return {"version": BUILD_VERSION}


# --- Serve frontend ---

@app.get("/", response_class=HTMLResponse)
@app.get("/index.html", response_class=HTMLResponse)
async def serve_index():
    html = (FRONTEND_DIR / "index.html").read_text()
    html = html.replace("__BUILD_VERSION__", BUILD_VERSION)
    return HTMLResponse(content=html)


app.mount("/", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend")

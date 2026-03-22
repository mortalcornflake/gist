"""Gist — AI Interpreter backend.

Two-speaker push-to-talk interpreter powered by Groq Whisper + Gemini.
"""

import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, File, Form, UploadFile, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

import interpreter
import storage
from models import (
    InterpretResponse,
    NewSessionRequest,
    NewSessionResponse,
    SessionDetail,
    SessionSummary,
    SetContextRequest,
    TranslationResult,
)

AWST = timezone(timedelta(hours=8))
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
MAX_AUDIO_SIZE = 10 * 1024 * 1024  # 10MB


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
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), geolocation=(self), microphone=(self)"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; "
        "media-src 'self' blob:; "
        "worker-src 'self'"
    )
    return response


# --- Health ---

@app.get("/health")
async def health():
    return {"status": "ok", "service": "gist"}


# --- Sessions ---

@app.post("/api/sessions", response_model=NewSessionResponse)
async def create_session(req: NewSessionRequest):
    session_id = datetime.now(AWST).strftime("%Y-%m-%dT%H-%M-%S")
    if req.label:
        safe_label = "".join(c if c.isalnum() or c in "-_ " else "" for c in req.label[:50])
        safe_label = safe_label.strip().replace(" ", "-").lower()
        if safe_label:
            session_id = f"{session_id}_{safe_label}"

    created_at = storage.create_session(
        session_id, label=req.label,
        target_language=req.target_language,
        latitude=req.latitude, longitude=req.longitude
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


# --- Interpret ---

@app.post("/api/interpret", response_model=InterpretResponse)
async def interpret_audio(
    audio: UploadFile = File(...),
    session_id: str = Form(...),
    speaker: str = Form(...),
    latitude: float = Form(None),
    longitude: float = Form(None),
    geo_accuracy: float = Form(None),
    target_language: str = Form(None),
):
    """Process an audio recording: transcribe → translate → store → return."""

    if speaker not in ("speaker_a", "speaker_b"):
        raise HTTPException(status_code=400, detail="speaker must be 'speaker_a' or 'speaker_b'")

    audio_bytes = await audio.read()
    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(status_code=413, detail="Audio file too large (max 10MB)")
    if len(audio_bytes) < 100:
        raise HTTPException(status_code=400, detail="Audio file too small — recording may have failed")

    # Get conversation history and context
    history = storage.get_conversation_history(session_id)
    context_notes = storage.get_context_notes(session_id)

    # Resolve target language from session if not specified
    effective_target = target_language or storage.get_target_language(session_id)

    # Step 1: Transcribe with Whisper via Groq
    transcription = await interpreter.transcribe_audio(audio_bytes)
    transcript = transcription["text"]
    detected_language = transcription["language"]

    if not transcript:
        raise HTTPException(status_code=422, detail="Could not transcribe audio — no speech detected")

    # Step 2: Translate with Gemini
    translation = await interpreter.translate(
        transcript=transcript,
        detected_language=detected_language,
        speaker=speaker,
        conversation_history=history,
        context_notes=context_notes,
        target_language=effective_target,
    )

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


# --- Serve frontend ---
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

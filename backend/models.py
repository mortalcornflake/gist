"""Pydantic models for the Gist API."""

from typing import Optional

from pydantic import BaseModel, Field


class TranslationResult(BaseModel):
    original_transcript: str
    detected_language: str
    literal_translation: str
    interpreted_translation: str
    cultural_notes: Optional[str] = None


class InterpretResponse(BaseModel):
    session_id: str
    utterance_index: int
    speaker: str
    timestamp: str
    translation: TranslationResult
    audio_filename: str


class Utterance(BaseModel):
    index: int
    speaker: str
    timestamp: str
    original_transcript: str
    detected_language: str
    literal_translation: str
    interpreted_translation: str
    cultural_notes: Optional[str] = None
    audio_filename: Optional[str] = None
    image_filename: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class SessionSummary(BaseModel):
    session_id: str
    created_at: str
    utterance_count: int
    languages: list[str]
    location_name: Optional[str] = None


class SessionDetail(BaseModel):
    session_id: str
    created_at: str
    utterances: list[Utterance]
    languages: list[str]
    location_name: Optional[str] = None


class NewSessionRequest(BaseModel):
    label: Optional[str] = Field(None, max_length=200)
    target_language: Optional[str] = Field(None, max_length=50)
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class NewSessionResponse(BaseModel):
    session_id: str
    created_at: str


class SetContextRequest(BaseModel):
    session_id: str
    context: str = Field(..., max_length=2000, description="Brief context note for the interpreter")


# --- Trip models ---

class NewTripRequest(BaseModel):
    name: str = Field(..., max_length=200)
    languages: list[str] = Field(default_factory=list)
    activate: bool = Field(True, description="Set as active trip on creation")


class TripSummary(BaseModel):
    trip_id: str
    name: str
    created_at: str
    session_count: int
    learning_count: int
    languages: list[str]


class TripDetail(BaseModel):
    trip_id: str
    name: str
    created_at: str
    languages: list[str]
    session_ids: list[str]
    learnings: list[dict]


class TripResponse(BaseModel):
    trip_id: str
    name: str
    created_at: str

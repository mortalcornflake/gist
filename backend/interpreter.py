"""Core interpreter logic — Groq Whisper transcription + Gemini translation."""

import asyncio
import json
import logging
import os
import re
from typing import Optional

import httpx
from google import genai

logger = logging.getLogger(__name__)

GROQ_API_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
WHISPER_MODEL = "whisper-large-v3"
GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_TIMEOUT = 60  # seconds

VALID_LANGUAGES = {
    "vietnamese", "thai", "lao", "khmer", "burmese", "bahasa",
    "mandarin", "japanese", "korean", "auto",
}


async def transcribe_audio(audio_bytes: bytes, filename: str = "audio.webm", content_type: str = "audio/webm") -> dict:
    """Transcribe audio via Groq Whisper API.

    Returns: {"text": str, "language": str}
    """
    groq_key = os.environ.get("GROQ_API_KEY", "")
    if not groq_key:
        raise RuntimeError("GROQ_API_KEY not set")

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            GROQ_API_URL,
            headers={"Authorization": f"Bearer {groq_key}"},
            files={"file": (filename, audio_bytes, content_type)},
            data={"model": WHISPER_MODEL, "response_format": "verbose_json"},
            timeout=30.0,
        )

    if resp.status_code != 200:
        raise RuntimeError(f"Whisper API error: {resp.status_code} — {resp.text[:200]}")

    result = resp.json()
    return {
        "text": result.get("text", "").strip(),
        "language": result.get("language", "unknown"),
    }


def _build_translation_prompt(
    transcript: str,
    detected_language: str,
    speaker: str,
    conversation_history: list[dict],
    context_notes: list[dict],
    target_language: Optional[str] = None,
    trip_context: Optional[str] = None,
) -> str:
    """Build the Gemini prompt with conversation context, trip memory, and interpreter notes."""

    # Build conversation context
    history_text = ""
    if conversation_history:
        history_lines = []
        for u in conversation_history[-20:]:
            label = "English speaker" if u["speaker"] == "speaker_a" else "Other speaker"
            history_lines.append(
                f"{label}: {u['original_transcript']}\n"
                f"  → {u['interpreted_translation']}"
            )
        history_text = "\n".join(history_lines)

    # Build context notes from the English speaker
    context_text = ""
    if context_notes:
        context_lines = [n["text"] for n in context_notes]
        context_text = "\n".join(context_lines)

    # Build trip memory section
    trip_section = ""
    if trip_context:
        trip_section = f"""
From earlier in this trip, you've learned:
{trip_context}
Use these learnings to give better interpretations — reference past prices, cultural patterns, or vocabulary when relevant."""

    speaker_label = "English speaker" if speaker == "speaker_a" else "Other language speaker"
    translate_direction = (
        f"from {detected_language} to English"
        if speaker == "speaker_b"
        else f"from English to {target_language or 'the other language in this conversation'}"
    )

    return f"""You are a professional interpreter helping two people have a real conversation.
You understand cultural nuance, idiom, context, and intent — not just words.

{f"The English speaker has given you these context notes:{chr(10)}{context_text}" if context_text else ""}
{trip_section}

{speaker_label} just said: "{transcript}"
Detected language: {detected_language}
Translate {translate_direction}.

{"Previous conversation:" if history_text else "This is the start of the conversation."}
{history_text}

Respond with ONLY a JSON object (no markdown, no code blocks):
{{
  "literal_translation": "direct word-for-word translation in quotes",
  "interpreted_translation": "what they actually mean — natural, contextual, conversational",
  "cultural_notes": "only if there's a cultural nuance, idiom, formality level, indirect meaning, or important context. null if nothing noteworthy."
}}

Guidelines:
- The literal translation should be a faithful word-for-word rendering
- The interpreted translation should convey the actual intent and meaning naturally — match the length and depth of the original
- If the speaker gave a long, detailed explanation, the translation should be equally long and detailed — do NOT truncate or summarise
- Use conversation history to resolve ambiguity (e.g. "how much?" in context of what's being discussed)
- Cultural notes: explain polite hedging, indirect refusals, formality levels, local customs, bargaining conventions
- For prices/currencies, include the local amount and approximate AUD conversion
- If the English speaker provided context notes, use them to improve your interpretation"""


def _parse_llm_json(response_text: str) -> dict:
    """Parse JSON from LLM response, handling markdown wrapping and edge cases."""
    if not response_text:
        raise RuntimeError("LLM returned empty response — may have been blocked by safety filters")

    text = response_text.strip()

    # Strip markdown code fences (handles ```json, ```, etc.)
    text = re.sub(r'^```(?:json)?\s*\n?', '', text)
    text = re.sub(r'\n?```\s*$', '', text)
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to extract JSON object from surrounding text
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        # Try to repair truncated JSON (Gemini sometimes hits token limit mid-response)
        # Close any open strings, then close the object
        repaired = text.rstrip()
        if repaired and not repaired.endswith('}'):
            # If we're mid-string, close it
            quote_count = repaired.count('"') - repaired.count('\\"')
            if quote_count % 2 == 1:
                repaired += '"'
            # Close the object
            repaired += '}'
            try:
                return json.loads(repaired)
            except json.JSONDecodeError:
                pass

        raise RuntimeError(f"Could not parse LLM response as JSON: {text[:200]}")


async def _call_gemini(client, model: str, contents, config) -> str:
    """Call Gemini with timeout, running sync SDK in thread pool."""
    def _sync_call():
        return client.models.generate_content(
            model=model, contents=contents, config=config
        )

    response = await asyncio.wait_for(
        asyncio.to_thread(_sync_call),
        timeout=GEMINI_TIMEOUT,
    )

    if not response.text:
        raise RuntimeError("Gemini returned empty response — may have been blocked by safety filters")
    return response.text


async def translate(
    transcript: str,
    detected_language: str,
    speaker: str,
    conversation_history: list[dict],
    context_notes: list[dict] = None,
    target_language: Optional[str] = None,
    trip_context: Optional[str] = None,
) -> dict:
    """Translate using Gemini with full conversation + trip context.

    Returns: {"literal_translation": str, "interpreted_translation": str, "cultural_notes": str|None}
    """
    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY not set")

    prompt = _build_translation_prompt(
        transcript, detected_language, speaker, conversation_history,
        context_notes or [], target_language, trip_context=trip_context,
    )

    client = genai.Client(api_key=api_key)

    response_text = await _call_gemini(
        client, GEMINI_MODEL,
        contents=prompt,
        config=genai.types.GenerateContentConfig(
            temperature=0.3,
            max_output_tokens=8192,
        ),
    )

    result = _parse_llm_json(response_text)
    return {
        "literal_translation": result.get("literal_translation", ""),
        "interpreted_translation": result.get("interpreted_translation", ""),
        "cultural_notes": result.get("cultural_notes"),
    }

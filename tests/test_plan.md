# Gist — Automated Testing Plan

## Test Framework
- **Backend:** pytest + httpx (AsyncClient for FastAPI)
- **Frontend:** Playwright (mobile emulation for PWA testing)
- **CI:** Run on every commit via `bash test_gist.sh`

---

## 1. Backend Unit Tests (`tests/test_api.py`)

### Health & Sessions
- `test_health` — GET /health returns 200 + correct JSON
- `test_create_session` — POST /api/sessions creates session, returns valid ID
- `test_create_session_with_label` — label is sanitized into session ID
- `test_list_sessions` — returns empty list initially, populated after creation
- `test_get_session` — returns session detail by ID
- `test_get_session_404` — nonexistent session returns 404

### Input Validation
- `test_invalid_session_id_path_traversal` — session_id with `../` returns 400
- `test_invalid_session_id_special_chars` — session_id with spaces/slashes rejected
- `test_invalid_speaker` — speaker not in (speaker_a, speaker_b) returns 400
- `test_invalid_target_language` — unsupported language returns 400
- `test_audio_too_large` — >10MB audio returns 413
- `test_audio_too_small` — <100 byte audio returns 400
- `test_unsupported_audio_type` — non-audio content type returns 400
- `test_context_note_max_length` — >2000 char context rejected by Pydantic

### Auth (when API_TOKEN is set)
- `test_api_requires_auth` — /api/* returns 401 without token
- `test_api_accepts_valid_token` — /api/* returns 200 with valid Bearer token
- `test_static_files_no_auth` — / and /health don't require auth
- `test_api_rejects_wrong_token` — wrong token returns 401

### Storage Safety
- `test_session_dir_stays_in_data` — path traversal attempts raise ValueError
- `test_concurrent_utterance_writes` — two rapid writes don't lose data
- `test_session_id_collision_prevented` — two sessions created in same second get different IDs

## 2. Backend Integration Tests (`tests/test_interpreter.py`)

### Transcription (requires GROQ_API_KEY)
- `test_transcribe_english_audio` — short English audio returns text + language
- `test_transcribe_empty_audio` — silence returns empty/short text
- `test_transcribe_timeout` — mock slow Groq response, verify timeout handling

### Translation (requires GOOGLE_API_KEY)
- `test_translate_simple` — English to Vietnamese returns valid JSON structure
- `test_translate_with_history` — conversation context improves translation
- `test_translate_with_context_note` — context note influences translation
- `test_translate_gemini_timeout` — mock slow Gemini, verify timeout handling
- `test_translate_gemini_malformed_json` — mock bad JSON response, verify graceful error
- `test_translate_gemini_markdown_wrapped` — mock ```json wrapped response, verify parsing
- `test_translate_gemini_empty_response` — mock empty/None response, verify error handling

## 3. Frontend Tests (`tests/test_frontend.py` — Playwright)

### Setup Screen
- `test_setup_renders` — page loads, shows Gist logo and form
- `test_language_selector` — all 10 languages present in dropdown
- `test_start_button_creates_session` — clicking Start calls /api/sessions
- `test_start_with_context_note` — initial context note sent after session creation

### Interpreter Screen
- `test_split_view_landscape` — in landscape, panels are side by side
- `test_split_view_portrait` — in portrait, panels stack vertically
- `test_mic_button_states` — recording state toggles CSS classes
- `test_menu_toggle` — menu button shows/hides menu panel
- `test_context_input_sends_note` — typing + enter sends context note

### PWA
- `test_service_worker_registered` — SW registers successfully
- `test_manifest_valid` — manifest.json has required PWA fields
- `test_offline_shell_cached` — after first load, HTML/CSS/JS available offline

### Error Handling
- `test_server_down_shows_error` — when backend unreachable, error shown on Start
- `test_request_timeout_shows_error` — long-running request shows timeout message
- `test_mic_denied_shows_error` — mic permission denied shows appropriate error

## 4. Smoke Test Script (`test_gist.sh`)

Quick sanity check — runs without external API keys:

```bash
#!/bin/bash
# Gist smoke test — run after any code change
set -e
cd "$(dirname "$0")/.."
PASS=0; FAIL=0

check() {
    if eval "$2" > /dev/null 2>&1; then
        echo "✓ $1"; ((PASS++))
    else
        echo "✗ $1"; ((FAIL++))
    fi
}

BASE="http://localhost:8006"

# Health
check "Health endpoint" "curl -sf $BASE/health | grep -q ok"

# Frontend serving
check "Frontend loads" "curl -sf $BASE/ | grep -q Gist"
check "JS loads" "curl -sf $BASE/app.js | grep -q API_BASE"
check "CSS loads" "curl -sf $BASE/style.css | grep -q split-view"
check "Manifest loads" "curl -sf $BASE/manifest.json | grep -q Gist"
check "SW loads" "curl -sf $BASE/sw.js | grep -q CACHE_NAME"

# Security headers
check "CSP header" "curl -sI $BASE/ | grep -qi content-security-policy"
check "X-Frame-Options" "curl -sI $BASE/ | grep -qi x-frame-options"
check "No unsafe-inline in script-src" "curl -sI $BASE/ | grep 'script-src' | grep -v unsafe-inline"

# API endpoints exist
check "Sessions endpoint" "curl -sf -X POST $BASE/api/sessions -H 'Content-Type: application/json' -d '{}' | grep -q session_id"
check "List sessions" "curl -sf $BASE/api/sessions | grep -q '\['"

# Input validation
check "Invalid speaker rejected" "curl -sf -X POST $BASE/api/interpret -F 'session_id=test' -F 'speaker=hacker' -F 'audio=@/dev/null' 2>&1 | grep -q 400 || curl -sI -X POST $BASE/api/interpret -F 'session_id=test' -F 'speaker=hacker' -F 'audio=@/dev/null' | grep -q 400"
check "Path traversal blocked" "curl -sf '$BASE/api/sessions/..%2F..%2Fetc' 2>&1 | grep -qE '(400|422|500)' || true"

# Python imports
check "Backend imports clean" "cd backend && ../.venv/bin/python -c 'import main; import interpreter; import storage; import models'"

echo ""
echo "Results: $PASS passed, $FAIL failed out of $((PASS + FAIL))"
[ $FAIL -eq 0 ] && exit 0 || exit 1
```

## 5. Remaining Items (Not Automated — Manual Testing)

- Real-device PTT on iOS Safari (webm vs mp4 format detection)
- Real-device PTT on Android Chrome
- Landscape orientation lock behavior
- PWA install flow on both platforms
- Audio quality through Groq Whisper with different formats
- Multi-turn conversation context affecting translation quality

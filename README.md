# Gist — The Local Friend You Wish You Had

**An AI interpreter that remembers your trip, not just your words.**

Every travel translation app does the same thing: you speak, it translates, it forgets. The next sentence starts from zero. No context, no memory, no understanding of what you're actually trying to do.

Gist is different. It works like a human interpreter would — one who builds a model of you and your trip over days and weeks. By day 3, it knows you're vegetarian, it knows you got ripped off at that one shop so now it negotiates harder, it knows you're looking for a specific fabric for your mum, it remembers the mechanic's name from Tuesday in case you need to go back.

The translation is table stakes. The relationship is the product.

## What Makes Gist Different

**Trip-level memory.** Every conversation feeds the next one. "The same coffee I had in Hanoi" actually works because the interpreter remembers that conversation. Budget patterns carry across negotiations. Cultural learnings accumulate — "last time you tipped 20% and the guide seemed surprised, 10% is standard here."

**Triple output.** Every exchange gives you three things:
- The **literal translation** (what they actually said)
- The **interpreted meaning** (what they meant)
- **Cultural notes** (what you'd miss without a local friend)

**Natural conversation.** Talk to Gist like you'd talk to a human interpreter — "tell him I need a mechanic" or just "I need a mechanic." It handles both naturally.

**Context briefing.** Tell the interpreter what's going on before you start — "I'm haggling for a motorbike rental" or "I'm at a pharmacy buying cold medicine." It uses this to produce better translations, just like a human interpreter would.

## How It Works

Two-speaker push-to-talk on your phone. Your language on the right, theirs on the left. Tap to record, tap to stop. Hold the phone out and the other person sees their language flag on their side — no reading required.

**Tech stack:**
- Groq Whisper for transcription (~2s, auto language detection)
- Gemini 2.5 Flash for contextual translation
- FastAPI backend, vanilla PWA frontend (no app store needed)
- Full conversation history feeds every translation

**Supported languages:** Vietnamese, Thai, Lao, Khmer, Burmese, Bahasa (Indonesian/Malay), Mandarin, Japanese, Korean

**Cost to run:** ~$0.003 per exchange. Essentially free.

## Self-Hosting

Gist is open source. Bring your own API keys and run it anywhere.

### Requirements

- Python 3.10+
- A [Google AI API key](https://aistudio.google.com/) (for Gemini translation)
- A [Groq API key](https://console.groq.com/) (for Whisper transcription — free tier works)

### Setup

```bash
git clone https://github.com/mortalcornflake/gist.git
cd gist
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env with your API keys

cd backend
uvicorn main:app --host 0.0.0.0 --port 8006
```

Open `http://localhost:8006` in your phone browser. Add to home screen for the full PWA experience.

### Environment Variables

| Variable | Required | Description |
|---|---|---|
| `GOOGLE_API_KEY` | Yes | Google AI API key (Gemini 2.5 Flash) |
| `GROQ_API_KEY` | Yes | Groq API key (Whisper transcription) |
| `ALLOWED_ORIGINS` | No | CORS origins, comma-separated. Default: `https://interpreter.modicum.studio` |
| `API_TOKEN` | No | Bearer token for API authentication. Leave unset to disable auth |

## Project Structure

```
gist/
├── frontend/
│   ├── index.html        # PWA shell
│   ├── app.js            # Recording, API calls, split-panel UI
│   ├── style.css         # Dark theme, mobile-first
│   ├── manifest.json     # PWA manifest
│   └── sw.js             # Service worker (offline shell cache)
├── backend/
│   ├── main.py           # FastAPI app, routes, security middleware
│   ├── interpreter.py    # Groq Whisper + Gemini orchestration
│   ├── storage.py        # Audio + metadata persistence
│   └── models.py         # Pydantic schemas
├── data/                 # Sessions + audio (gitignored)
├── tests/                # Test plan + test suite
├── .env.example          # Environment template
├── requirements.txt      # Python dependencies
└── deploy.sh             # Deployment script
```

## The Vision

Most translation apps treat language as a math problem — input words, output words. But real communication is contextual. A human interpreter doesn't just translate words, they translate *intent*. They know when you're being polite vs firm, when to add cultural context, when to warn you that your offer is insultingly low.

Gist aims to be that interpreter. One that learns your patterns, remembers your trip, and gets better the more you use it. The AI doesn't just process language — it builds a working model of you, the people you're talking to, and the cultural context you're operating in.

No competitor does this. Every other app resets to zero every utterance. That's the moat — not the translation engine, but the relationship.

## License

MIT — use it however you want.

## Built By

[Modicum Studio](https://modicum.studio) — from the road in Southeast Asia, where "can you translate this?" became "why doesn't my translator remember anything?"

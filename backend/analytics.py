"""Gist analytics — lightweight SQLite-based usage tracking.

Tracks two categories:
1. Frontend events (page views, button clicks, visitor sessions)
2. Backend API usage (interpret, transcribe, context calls with session/geo metadata)

No external dependencies — SQLite only, non-blocking writes.
"""

import json
import logging
import sqlite3
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

AWST = timezone(timedelta(hours=8))
DB_PATH = Path(__file__).parent.parent / "data" / "analytics.db"

_local = threading.local()


def _get_conn() -> sqlite3.Connection:
    """Thread-local SQLite connection."""
    if not hasattr(_local, "conn") or _local.conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _local.conn = sqlite3.connect(str(DB_PATH), timeout=5)
        _local.conn.row_factory = sqlite3.Row
        _local.conn.execute("PRAGMA journal_mode=WAL")
        _local.conn.execute("PRAGMA synchronous=NORMAL")
        _init_tables(_local.conn)
    return _local.conn


def _init_tables(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            visitor_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            page TEXT,
            metadata TEXT,
            ip TEXT,
            user_agent TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_events_visitor ON events (visitor_id);
        CREATE INDEX IF NOT EXISTS idx_events_type ON events (event_type);
        CREATE INDEX IF NOT EXISTS idx_events_created ON events (created_at);

        CREATE TABLE IF NOT EXISTS usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            speaker TEXT,
            language TEXT,
            latitude REAL,
            longitude REAL,
            ip TEXT,
            user_agent TEXT,
            duration_ms INTEGER,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_usage_session ON usage (session_id);
        CREATE INDEX IF NOT EXISTS idx_usage_type ON usage (event_type);
        CREATE INDEX IF NOT EXISTS idx_usage_created ON usage (created_at);
    """)


def log_event(visitor_id: str, event_type: str, page: str = None,
              metadata: dict = None, ip: str = None, user_agent: str = None):
    """Log a frontend analytics event. Non-blocking — silently fails."""
    try:
        conn = _get_conn()
        conn.execute(
            "INSERT INTO events (visitor_id, event_type, page, metadata, ip, user_agent, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (visitor_id, event_type, page, json.dumps(metadata) if metadata else None,
             ip, user_agent, datetime.now(AWST).isoformat())
        )
        conn.commit()
    except Exception as e:
        logger.warning(f"Analytics event write failed: {e}")


def log_events_batch(events: list[dict], ip: str = None, user_agent: str = None):
    """Log a batch of frontend events. Non-blocking."""
    try:
        conn = _get_conn()
        now = datetime.now(AWST).isoformat()
        rows = []
        for ev in events:
            rows.append((
                ev.get("visitor_id", "unknown"),
                ev.get("event_type", "unknown"),
                ev.get("page"),
                json.dumps(ev.get("metadata")) if ev.get("metadata") else None,
                ip, user_agent,
                ev.get("ts") or now,
            ))
        conn.executemany(
            "INSERT INTO events (visitor_id, event_type, page, metadata, ip, user_agent, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows
        )
        conn.commit()
    except Exception as e:
        logger.warning(f"Analytics batch write failed: {e}")


def log_usage(session_id: str, event_type: str, speaker: str = None,
              language: str = None, latitude: float = None, longitude: float = None,
              ip: str = None, user_agent: str = None, duration_ms: int = None):
    """Log a backend API usage event. Non-blocking."""
    try:
        conn = _get_conn()
        conn.execute(
            "INSERT INTO usage (session_id, event_type, speaker, language, latitude, longitude, "
            "ip, user_agent, duration_ms, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, event_type, speaker, language, latitude, longitude,
             ip, user_agent, duration_ms, datetime.now(AWST).isoformat())
        )
        conn.commit()
    except Exception as e:
        logger.warning(f"Analytics usage write failed: {e}")


def get_summary(days: int = 7) -> dict:
    """Aggregate analytics summary for the given period."""
    conn = _get_conn()
    cutoff = (datetime.now(AWST) - timedelta(days=days)).isoformat()

    def q(sql, params=()):
        return conn.execute(sql, params).fetchone()

    def qa(sql, params=()):
        return conn.execute(sql, params).fetchall()

    # Sessions
    total_sessions = q(
        "SELECT COUNT(DISTINCT session_id) FROM usage WHERE created_at > ? AND event_type = 'session_create'",
        (cutoff,)
    )[0]

    active_sessions = q(
        "SELECT COUNT(DISTINCT session_id) FROM usage WHERE created_at > ? AND event_type = 'interpret'",
        (cutoff,)
    )[0]

    # Exchanges
    total_exchanges = q(
        "SELECT COUNT(*) FROM usage WHERE created_at > ? AND event_type = 'interpret'",
        (cutoff,)
    )[0]

    avg_exchanges = 0
    if active_sessions > 0:
        avg_exchanges = round(total_exchanges / active_sessions, 1)

    # Exchanges per session distribution
    exchanges_dist = qa(
        "SELECT session_id, COUNT(*) as cnt FROM usage "
        "WHERE created_at > ? AND event_type = 'interpret' "
        "GROUP BY session_id ORDER BY cnt DESC LIMIT 20",
        (cutoff,)
    )

    # Unique visitors (from frontend events)
    unique_visitors = q(
        "SELECT COUNT(DISTINCT visitor_id) FROM events WHERE created_at > ?",
        (cutoff,)
    )[0]

    # Return visitors (seen on >1 distinct day)
    return_visitors = q(
        "SELECT COUNT(*) FROM ("
        "  SELECT visitor_id FROM events WHERE created_at > ? "
        "  GROUP BY visitor_id HAVING COUNT(DISTINCT date(created_at)) > 1"
        ")",
        (cutoff,)
    )[0]

    # Page views
    page_views = q(
        "SELECT COUNT(*) FROM events WHERE created_at > ? AND event_type = 'page_view'",
        (cutoff,)
    )[0]

    # Languages used
    languages = qa(
        "SELECT language, COUNT(*) as cnt FROM usage "
        "WHERE created_at > ? AND event_type IN ('interpret', 'session_create') AND language IS NOT NULL "
        "GROUP BY language ORDER BY cnt DESC",
        (cutoff,)
    )

    # Geographic distribution (unique lat/long clusters rounded to 1 decimal)
    geo = qa(
        "SELECT ROUND(latitude, 1) as lat, ROUND(longitude, 1) as lng, COUNT(*) as cnt "
        "FROM usage WHERE created_at > ? AND event_type = 'interpret' "
        "AND latitude IS NOT NULL AND longitude IS NOT NULL "
        "GROUP BY lat, lng ORDER BY cnt DESC LIMIT 20",
        (cutoff,)
    )

    # Unique IPs (proxy for unique users without accounts)
    unique_ips = q(
        "SELECT COUNT(DISTINCT ip) FROM usage WHERE created_at > ? AND event_type = 'interpret' AND ip IS NOT NULL",
        (cutoff,)
    )[0]

    # Return users by IP (seen on >1 distinct day)
    return_ips = q(
        "SELECT COUNT(*) FROM ("
        "  SELECT ip FROM usage WHERE created_at > ? AND event_type = 'interpret' AND ip IS NOT NULL "
        "  GROUP BY ip HAVING COUNT(DISTINCT date(created_at)) > 1"
        ")",
        (cutoff,)
    )[0]

    # WTP survey responses
    wtp_shown = q(
        "SELECT COUNT(*) FROM events WHERE created_at > ? AND event_type = 'wtp_shown'",
        (cutoff,)
    )[0]

    wtp_responses = qa(
        "SELECT json_extract(metadata, '$.answer') as answer, COUNT(*) as cnt "
        "FROM events WHERE created_at > ? AND event_type = 'wtp_response' AND metadata IS NOT NULL "
        "GROUP BY answer ORDER BY cnt DESC",
        (cutoff,)
    )

    wtp_dismissed = q(
        "SELECT COUNT(*) FROM events WHERE created_at > ? AND event_type = 'wtp_dismissed'",
        (cutoff,)
    )[0]

    return {
        "period_days": days,
        "sessions": {
            "total_created": total_sessions,
            "with_exchanges": active_sessions,
        },
        "exchanges": {
            "total": total_exchanges,
            "avg_per_session": avg_exchanges,
            "per_session": [{"session_id": r[0], "count": r[1]} for r in exchanges_dist],
        },
        "visitors": {
            "unique": unique_visitors,
            "returning": return_visitors,
            "page_views": page_views,
        },
        "users_by_ip": {
            "unique": unique_ips,
            "returning": return_ips,
        },
        "languages": [{"language": r[0], "count": r[1]} for r in languages],
        "geography": [{"lat": r[0], "lng": r[1], "count": r[2]} for r in geo],
        "wtp_survey": {
            "shown": wtp_shown,
            "dismissed": wtp_dismissed,
            "responses": [{"answer": r[0], "count": r[1]} for r in wtp_responses],
        },
    }

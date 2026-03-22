/**
 * Gist — lightweight self-hosted analytics.
 * Batches events and flushes to /api/events.
 * No cookies, no fingerprinting — sessionStorage visitor ID only.
 */

const FLUSH_INTERVAL = 15000; // 15 seconds
const MAX_BATCH = 30;

// Detect base path (works at / and /gist/)
const _aLoc = window.location.pathname;
const ANALYTICS_BASE = _aLoc.endsWith('/') ? _aLoc.slice(0, -1) : _aLoc.replace(/\/[^/]*$/, '');

let queue = [];

function getVisitorId() {
    let id = sessionStorage.getItem('gist_vid');
    if (!id) {
        id = crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now().toString(36);
        sessionStorage.setItem('gist_vid', id);
    }
    return id;
}

function enqueue(event) {
    event.visitor_id = getVisitorId();
    event.ts = new Date().toISOString();
    queue.push(event);
    if (queue.length >= MAX_BATCH) flush();
}

function flush() {
    if (queue.length === 0) return;
    const batch = queue.splice(0, MAX_BATCH);
    const body = JSON.stringify({ events: batch });

    // Use sendBeacon if available (survives page unload), fall back to fetch
    const url = `${ANALYTICS_BASE}/api/events`;
    if (navigator.sendBeacon) {
        navigator.sendBeacon(url, new Blob([body], { type: 'application/json' }));
    } else {
        fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: true }).catch(() => {});
    }
}

// --- Public API ---

function trackPageView(page) {
    enqueue({ event_type: 'page_view', page: page || window.location.pathname });
}

function trackEvent(eventType, metadata) {
    enqueue({ event_type: eventType, metadata });
}

function trackLanguageSelect(language) {
    enqueue({ event_type: 'language_select', metadata: { language } });
}

function trackExchange(sessionId, speaker, language) {
    enqueue({ event_type: 'exchange', metadata: { session_id: sessionId, speaker, language } });
}

function trackSessionStart(sessionId, language) {
    enqueue({ event_type: 'session_start', metadata: { session_id: sessionId, language } });
}

// --- Auto-flush ---

setInterval(flush, FLUSH_INTERVAL);

// Flush on page unload or visibility change
document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') flush();
});
window.addEventListener('pagehide', flush);

// Initial page view
trackPageView();

// Expose globally
window.gistAnalytics = { trackPageView, trackEvent, trackLanguageSelect, trackExchange, trackSessionStart, flush };

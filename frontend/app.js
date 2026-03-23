/**
 * Gist — AI Interpreter
 * Simplified portrait layout:
 * - Top third: context/instructions
 * - Bottom two thirds: Vietnamese (left) + English (right)
 * - Tap to start / tap to stop recording
 */

// Detect base path — works at root (/) and under subpath (/gist/)
const _loc = window.location.pathname;
const API_BASE = _loc.endsWith('/') ? _loc.slice(0, -1) : _loc.replace(/\/[^/]*$/, '');
const API_TIMEOUT = 45000;

// --- Language config ---
const LANGUAGES = [
    { id: 'vietnamese',  flag: '🇻🇳', name: 'Vietnamese', native: 'Tiếng Việt',  hint: 'Nhấn mic để nói' },
    { id: 'thai',        flag: '🇹🇭', name: 'Thai',       native: 'ภาษาไทย',     hint: 'แตะไมค์เพื่อพูด' },
    { id: 'lao',         flag: '🇱🇦', name: 'Lao',        native: 'ພາສາລາວ',     hint: 'ແຕະໄມເພື່ອເວົ້າ' },
    { id: 'khmer',       flag: '🇰🇭', name: 'Khmer',      native: 'ភាសាខ្មែរ',      hint: 'ចុចមីក្រូហ្វូន' },
    { id: 'burmese',     flag: '🇲🇲', name: 'Burmese',    native: 'မြန်မာဘာသာ',   hint: 'မိုက်ကိုနှိပ်ပါ' },
    { id: 'bahasa',      flag: '🇮🇩', name: 'Bahasa',     native: 'Bahasa Indonesia', hint: 'Ketuk mic untuk berbicara' },
    { id: 'mandarin',    flag: '🇨🇳', name: 'Mandarin',   native: '中文',          hint: '点击麦克风说话' },
    { id: 'japanese',    flag: '🇯🇵', name: 'Japanese',   native: '日本語',        hint: 'マイクをタップ' },
    { id: 'korean',      flag: '🇰🇷', name: 'Korean',     native: '한국어',         hint: '마이크를 탭하세요' },
];

function getLangConfig(langId) {
    return LANGUAGES.find(l => l.id === langId) || LANGUAGES[0];
}

// --- Settings (localStorage persistence) ---
const SETTINGS_KEY = 'gist_settings';
const DEFAULT_SETTINGS = {
    defaultLanguage: 'vietnamese',
    showCulturalNotes: true,
    showInterpreted: true,
    locationSharing: true,
};

function loadSettings() {
    try {
        const saved = localStorage.getItem(SETTINGS_KEY);
        if (saved) return { ...DEFAULT_SETTINGS, ...JSON.parse(saved) };
    } catch (e) { /* ignore parse errors */ }
    return { ...DEFAULT_SETTINGS };
}

function saveSettings(settings) {
    try {
        localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
    } catch (e) { /* storage full or unavailable */ }
}

let settings = loadSettings();

// --- State ---
let currentSessionId = null;
let targetLanguage = settings.defaultLanguage;
let mediaRecorder = null;
let audioMimeType = 'audio/webm';
let audioChunks = [];
let isRecording = false;
let currentSpeaker = null;
let currentPosition = null;

// --- DOM ---
const contextInput = document.getElementById('context-input');
const btnSendContext = document.getElementById('btn-send-context');
const btnVoiceContext = document.getElementById('btn-voice-context');
const statusBar = document.getElementById('status-bar');
const statusText = document.getElementById('status-text');
const chatThem = document.getElementById('chat-them');
const chatEn = document.getElementById('chat-en');
const btnMicThem = document.getElementById('btn-mic-them');
const btnMicEn = document.getElementById('btn-mic-en');
const btnConversations = document.getElementById('btn-conversations');
const btnNewConversation = document.getElementById('btn-new-conversation');
const conversationsOverlay = document.getElementById('conversations-overlay');
const conversationsList = document.getElementById('conversations-list');
const btnCloseConversations = document.getElementById('btn-close-conversations');
const btnLangPicker = document.getElementById('btn-lang-picker');
const langPickerOverlay = document.getElementById('lang-picker-overlay');
const langPickerList = document.getElementById('lang-picker-list');
const flagThem = document.getElementById('flag-them');
const labelThem = document.getElementById('label-them');

// --- Geolocation ---
let geoWatchId = null;

function startLocationWatch() {
    if (!navigator.geolocation || !settings.locationSharing) return;
    geoWatchId = navigator.geolocation.watchPosition(
        (pos) => {
            currentPosition = {
                latitude: pos.coords.latitude,
                longitude: pos.coords.longitude,
                accuracy: pos.coords.accuracy,
            };
        },
        () => {},
        { enableHighAccuracy: true, maximumAge: 30000, timeout: 10000 }
    );
}

function stopLocationWatch() {
    if (geoWatchId !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(geoWatchId);
        geoWatchId = null;
    }
    currentPosition = null;
}

// --- Audio Recording ---
async function initMediaRecorder() {
    try {
        const stream = await navigator.mediaDevices.getUserMedia({
            audio: {
                channelCount: 1,
                sampleRate: 16000,
                echoCancellation: true,
                noiseSuppression: true,
            }
        });

        const formats = [
            'audio/webm;codecs=opus',
            'audio/webm',
            'audio/mp4',
            'audio/aac',
            'audio/ogg;codecs=opus',
        ];
        const supportedFormat = formats.find(f => MediaRecorder.isTypeSupported(f));

        if (!supportedFormat) {
            showStatus('Browser does not support audio recording', 'error');
            return false;
        }

        audioMimeType = supportedFormat;
        mediaRecorder = new MediaRecorder(stream, { mimeType: supportedFormat });
        mediaRecorder.ondataavailable = (e) => {
            if (e.data.size > 0) audioChunks.push(e.data);
        };
        return true;
    } catch (err) {
        console.error('Microphone access failed:', err);
        showStatus('Microphone access required', 'error');
        return false;
    }
}

// Tap to start / tap to stop
function toggleRecording(speaker) {
    if (isRecording && currentSpeaker === speaker) {
        stopRecording();
    } else if (isRecording) {
        // Already recording the other speaker — stop first, then start new
        stopRecording().then(() => startRecording(speaker));
    } else {
        startRecording(speaker);
    }
}

async function startRecording(speaker) {
    if (isRecording) return;

    // Acquire mic on-demand (released in stopRecording)
    const ready = await initMediaRecorder();
    if (!ready) return;

    isRecording = true;
    currentSpeaker = speaker;
    audioChunks = [];

    const btn = speaker === 'speaker_a' ? btnMicEn : btnMicThem;
    btn.classList.add('recording');
    const label = btn.querySelector('.mic-label');
    if (label) label.textContent = 'TAP TO STOP';

    const otherBtn = speaker === 'speaker_a' ? btnMicThem : btnMicEn;
    otherBtn.disabled = true;

    showStatus('Recording...', 'recording');
    mediaRecorder.start(100);
}

async function stopRecording() {
    if (!isRecording || !mediaRecorder) return;

    return new Promise((resolve) => {
        mediaRecorder.onstop = async () => {
            // Release microphone immediately
            mediaRecorder.stream.getTracks().forEach(t => t.stop());
            mediaRecorder = null;

            const blob = new Blob(audioChunks, { type: audioMimeType });
            audioChunks = [];
            isRecording = false;

            btnMicEn.classList.remove('recording');
            btnMicThem.classList.remove('recording');
            btnMicEn.disabled = false;
            btnMicThem.disabled = false;

            // Reset labels
            const enLabel = btnMicEn.querySelector('.mic-label');
            const vnLabel = btnMicThem.querySelector('.mic-label');
            if (enLabel) enLabel.textContent = 'TAP TO SPEAK';
            if (vnLabel) vnLabel.textContent = 'TAP TO SPEAK';

            if (blob.size < 100) {
                showStatus('Recording too short', 'error');
                setTimeout(hideStatus, 2000);
                resolve();
                return;
            }

            await processAudio(blob, currentSpeaker);
            resolve();
        };
        mediaRecorder.stop();
    });
}

// --- API Calls ---
async function ensureSession() {
    if (currentSessionId) return;
    const body = { target_language: targetLanguage };
    if (currentPosition) {
        body.latitude = currentPosition.latitude;
        body.longitude = currentPosition.longitude;
    }
    const resp = await fetch(`${API_BASE}/api/sessions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    });
    if (!resp.ok) throw new Error('Failed to create session');
    const data = await resp.json();
    currentSessionId = data.session_id;
    if (window.gistAnalytics) window.gistAnalytics.trackSessionStart(currentSessionId, targetLanguage);
}

async function processAudio(blob, speaker) {
    showStatus('Interpreting...', 'processing');

    try {
        await ensureSession();
    } catch (err) {
        showStatus(`Cannot connect: ${err.message}`, 'error');
        setTimeout(hideStatus, 4000);
        return;
    }

    const formData = new FormData();
    const ext = audioMimeType.includes('mp4') ? 'mp4' : audioMimeType.includes('aac') ? 'aac' : audioMimeType.includes('ogg') ? 'ogg' : 'webm';
    formData.append('audio', blob, `recording.${ext}`);
    formData.append('session_id', currentSessionId);
    formData.append('speaker', speaker);
    if (targetLanguage !== 'auto') {
        formData.append('target_language', targetLanguage);
    }
    if (currentPosition) {
        formData.append('latitude', currentPosition.latitude);
        formData.append('longitude', currentPosition.longitude);
        formData.append('geo_accuracy', currentPosition.accuracy);
    }

    try {
        btnMicEn.disabled = true;
        btnMicThem.disabled = true;

        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), API_TIMEOUT);
        const resp = await fetch(`${API_BASE}/api/interpret`, {
            method: 'POST',
            body: formData,
            signal: controller.signal,
        });
        clearTimeout(timeout);

        if (!resp.ok) {
            const err = await resp.json().catch(() => ({ detail: 'Unknown error' }));
            throw new Error(err.detail || `HTTP ${resp.status}`);
        }

        const result = await resp.json();
        addBubbles(result);
        hideStatus();
        if (window.gistAnalytics) window.gistAnalytics.trackExchange(currentSessionId, speaker, targetLanguage);
        onExchangeComplete();
    } catch (err) {
        console.error('Interpret error:', err);
        showStatus(`Error: ${err.message}`, 'error');
        setTimeout(hideStatus, 4000);
    } finally {
        btnMicEn.disabled = false;
        btnMicThem.disabled = false;
    }
}

async function sendContextNote(text) {
    if (!text.trim()) return;

    try {
        await ensureSession();
    } catch (err) {
        showStatus(`Cannot connect: ${err.message}`, 'error');
        setTimeout(hideStatus, 4000);
        return;
    }

    try {
        await fetch(`${API_BASE}/api/context`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_id: currentSessionId, context: text.trim() }),
        });

        // Show in English panel as a context note
        const bubble = document.createElement('div');
        bubble.className = 'bubble context-note';
        bubble.textContent = `Context: ${text.trim()}`;
        chatEn.appendChild(bubble);
        scrollToBottom(chatEn);
    } catch (err) {
        console.error('Context note error:', err);
    }
}

// --- UI: Add bubbles ---
function addBubbles(result) {
    const t = result.translation;
    const isSpeakerA = result.speaker === 'speaker_a';

    clearEmptyHints();

    // ENGLISH PANEL (right)
    const enBubble = document.createElement('div');
    enBubble.className = `bubble ${isSpeakerA ? 'outgoing' : 'incoming'}`;

    if (isSpeakerA) {
        // Aaron spoke — English panel shows what he said
        enBubble.innerHTML = `<div class="original">${esc(t.original_transcript)}</div>`;
    } else {
        // Other person spoke — English panel shows translation (interpreter style)
        let html = `<div class="translation">`;
        html += `<div class="literal">${esc(t.literal_translation)}</div>`;
        if (settings.showInterpreted && t.interpreted_translation && t.interpreted_translation !== t.literal_translation) {
            html += `<div class="interpreted">${esc(t.interpreted_translation)}</div>`;
        }
        if (settings.showCulturalNotes && t.cultural_notes) {
            html += `<div class="cultural-note">${esc(t.cultural_notes)}</div>`;
        }
        html += `</div>`;
        enBubble.innerHTML = html;
    }
    chatEn.appendChild(enBubble);
    scrollToBottom(chatEn);

    // VIETNAMESE PANEL (left)
    const vnBubble = document.createElement('div');
    vnBubble.className = `bubble ${isSpeakerA ? 'incoming' : 'outgoing'}`;

    if (isSpeakerA) {
        // Aaron spoke — Vietnamese panel shows translation for the other person
        vnBubble.innerHTML = `<div class="original">${esc(t.literal_translation)}</div>`;
    } else {
        // Other person spoke — Vietnamese panel shows what they said
        vnBubble.innerHTML = `<div class="original">${esc(t.original_transcript)}</div>`;
    }
    chatThem.appendChild(vnBubble);
    scrollToBottom(chatThem);
}

function clearEmptyHints() {
    chatEn.querySelectorAll('.empty-hint').forEach(el => el.remove());
    chatThem.querySelectorAll('.empty-hint').forEach(el => el.remove());
}

function scrollToBottom(el) {
    requestAnimationFrame(() => {
        el.scrollTop = el.scrollHeight;
    });
}

function showStatus(text, type) {
    statusBar.classList.remove('hidden', 'recording', 'processing', 'error');
    statusBar.classList.add(type);
    statusText.textContent = text;
}

function hideStatus() {
    statusBar.classList.add('hidden');
}

function esc(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// --- Conversations sidebar ---
async function loadConversations() {
    try {
        const resp = await fetch(`${API_BASE}/api/sessions`);
        if (!resp.ok) return;
        const sessions = await resp.json();

        if (sessions.length === 0) {
            conversationsList.innerHTML = '<div class="empty-hint">No conversations yet</div>';
            return;
        }

        conversationsList.innerHTML = '';
        sessions.forEach(s => {
            const item = document.createElement('div');
            item.className = 'conversation-item' + (s.session_id === currentSessionId ? ' active' : '');

            const title = s.location_name || formatSessionDate(s.created_at);
            const meta = `${s.utterance_count} exchanges`;

            item.innerHTML = `
                <div class="conv-title">${esc(title)}</div>
                <div class="conv-meta">${esc(meta)} &middot; ${formatTimeAgo(s.created_at)}</div>
            `;
            item.addEventListener('click', () => loadSession(s.session_id));
            conversationsList.appendChild(item);
        });
    } catch (err) {
        console.error('Failed to load conversations:', err);
    }
}

async function loadSession(sessionId) {
    try {
        const resp = await fetch(`${API_BASE}/api/sessions/${sessionId}`);
        if (!resp.ok) return;
        const session = await resp.json();

        currentSessionId = sessionId;
        targetLanguage = session.target_language || 'vietnamese';
        updateLanguageUI();

        // Clear chat areas
        chatEn.innerHTML = '';
        chatThem.innerHTML = '';

        // Replay utterances
        if (session.utterances.length === 0) {
            chatEn.innerHTML = '<div class="empty-hint">Tap mic to speak</div>';
            const lang = getLangConfig(targetLanguage);
            chatThem.innerHTML = `<div class="empty-hint">${lang.hint}</div>`;
        } else {
            session.utterances.forEach(u => {
                addBubbles({
                    speaker: u.speaker,
                    translation: {
                        original_transcript: u.original_transcript,
                        literal_translation: u.literal_translation,
                        interpreted_translation: u.interpreted_translation,
                        cultural_notes: u.cultural_notes,
                    }
                });
            });
        }

        // Close sidebar
        conversationsOverlay.classList.add('hidden');
    } catch (err) {
        console.error('Failed to load session:', err);
    }
}

function startNewConversation() {
    currentSessionId = null;
    chatEn.innerHTML = '<div class="empty-hint">Tap mic to speak</div>';
    const lang = getLangConfig(targetLanguage);
    chatThem.innerHTML = `<div class="empty-hint">${lang.hint}</div>`;
    contextInput.value = '';
    conversationsOverlay.classList.add('hidden');
}

function formatSessionDate(isoStr) {
    if (!isoStr) return 'Unknown';
    try {
        const d = new Date(isoStr);
        return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
    } catch {
        return isoStr;
    }
}

function formatTimeAgo(isoStr) {
    if (!isoStr) return '';
    try {
        const d = new Date(isoStr);
        const now = new Date();
        const mins = Math.floor((now - d) / 60000);
        if (mins < 1) return 'just now';
        if (mins < 60) return `${mins}m ago`;
        const hrs = Math.floor(mins / 60);
        if (hrs < 24) return `${hrs}h ago`;
        const days = Math.floor(hrs / 24);
        return `${days}d ago`;
    } catch {
        return '';
    }
}

// --- Voice context recording ---
let contextRecorder = null;
let contextChunks = [];
let isContextRecording = false;

async function initContextRecorder() {
    try {
        const stream = await navigator.mediaDevices.getUserMedia({
            audio: { channelCount: 1, sampleRate: 16000, echoCancellation: true, noiseSuppression: true }
        });
        const formats = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/aac', 'audio/ogg;codecs=opus'];
        const fmt = formats.find(f => MediaRecorder.isTypeSupported(f));
        if (!fmt) return false;
        contextRecorder = new MediaRecorder(stream, { mimeType: fmt });
        contextRecorder.ondataavailable = (e) => { if (e.data.size > 0) contextChunks.push(e.data); };
        return true;
    } catch (err) {
        return false;
    }
}

async function startContextRecording() {
    if (isContextRecording) return;

    // Acquire mic on-demand (released in stopContextRecording)
    const ready = await initContextRecorder();
    if (!ready) return;

    isContextRecording = true;
    contextChunks = [];
    btnVoiceContext.classList.add('recording');
    contextRecorder.start(100);
}

async function stopContextRecording() {
    if (!isContextRecording || !contextRecorder) return;
    return new Promise((resolve) => {
        contextRecorder.onstop = async () => {
            // Release microphone immediately
            const mimeType = contextRecorder.mimeType;
            contextRecorder.stream.getTracks().forEach(t => t.stop());
            contextRecorder = null;

            const blob = new Blob(contextChunks, { type: mimeType });
            contextChunks = [];
            isContextRecording = false;
            btnVoiceContext.classList.remove('recording');

            if (blob.size < 100) { resolve(); return; }

            // Transcribe
            btnVoiceContext.style.opacity = '0.5';
            try {
                const formData = new FormData();
                const ext = contextRecorder.mimeType.includes('mp4') ? 'mp4' : 'webm';
                formData.append('audio', blob, `context.${ext}`);
                const controller = new AbortController();
                const timeout = setTimeout(() => controller.abort(), 30000);
                const resp = await fetch(`${API_BASE}/api/transcribe`, {
                    method: 'POST', body: formData, signal: controller.signal,
                });
                clearTimeout(timeout);
                if (resp.ok) {
                    const data = await resp.json();
                    if (data.text) {
                        const existing = contextInput.value.trim();
                        contextInput.value = existing ? `${existing} ${data.text}` : data.text;
                    }
                }
            } catch (err) {
                console.error('Context transcription error:', err);
            }
            btnVoiceContext.style.opacity = '1';
            resolve();
        };
        contextRecorder.stop();
    });
}

// --- Language picker ---
function updateLanguageUI() {
    const lang = getLangConfig(targetLanguage);
    flagThem.textContent = lang.flag;
    labelThem.textContent = lang.native;

    // Update empty hint if chat is empty
    const hint = chatThem.querySelector('.empty-hint');
    if (hint) hint.textContent = lang.hint;
}

function openLanguagePicker() {
    langPickerList.innerHTML = '';
    LANGUAGES.forEach(lang => {
        const btn = document.createElement('button');
        btn.className = 'lang-option' + (lang.id === targetLanguage ? ' active' : '');
        btn.innerHTML = `
            <span class="lang-option-flag">${lang.flag}</span>
            <div>
                <div class="lang-option-name">${lang.name}</div>
                <div class="lang-option-native">${lang.native}</div>
            </div>
            ${lang.id === targetLanguage ? '<span class="lang-option-check">✓</span>' : ''}
        `;
        btn.addEventListener('click', () => {
            targetLanguage = lang.id;
            settings.defaultLanguage = lang.id;
            saveSettings(settings);
            updateLanguageUI();
            updateSettingsLangValue();
            langPickerOverlay.classList.add('hidden');
            // Start fresh session with new language
            currentSessionId = null;
            if (window.gistAnalytics) window.gistAnalytics.trackLanguageSelect(lang.id);
        });
        langPickerList.appendChild(btn);
    });
    langPickerOverlay.classList.remove('hidden');
}

// --- Settings panel ---
const settingsOverlay = document.getElementById('settings-overlay');
const btnSettings = document.getElementById('btn-settings');
const btnCloseSettings = document.getElementById('btn-close-settings');
const settingCulturalNotes = document.getElementById('setting-cultural-notes');
const settingInterpreted = document.getElementById('setting-interpreted');
const settingLocation = document.getElementById('setting-location');
const settingDefaultLang = document.getElementById('setting-default-lang');
const settingLangValue = document.getElementById('setting-lang-value');
const settingsVersion = document.getElementById('settings-version');

function updateSettingsLangValue() {
    const lang = getLangConfig(settings.defaultLanguage);
    settingLangValue.textContent = `${lang.flag} ${lang.name}`;
}

function openSettings() {
    // Sync UI to current settings
    settingCulturalNotes.checked = settings.showCulturalNotes;
    settingInterpreted.checked = settings.showInterpreted;
    settingLocation.checked = settings.locationSharing;
    updateSettingsLangValue();

    // Fetch version
    fetch(`${API_BASE}/api/version`)
        .then(r => r.json())
        .then(d => { settingsVersion.textContent = `v${d.version}`; })
        .catch(() => { settingsVersion.textContent = ''; });

    // Close conversations sidebar first
    conversationsOverlay.classList.add('hidden');
    settingsOverlay.classList.remove('hidden');
}

function closeSettings() {
    settingsOverlay.classList.add('hidden');
}

function initSettingsListeners() {
    btnSettings.addEventListener('click', openSettings);
    btnCloseSettings.addEventListener('click', closeSettings);

    settingsOverlay.addEventListener('click', (e) => {
        if (e.target === settingsOverlay) closeSettings();
    });

    // Default language — opens the existing language picker
    settingDefaultLang.addEventListener('click', () => {
        closeSettings();
        openLanguagePicker();
    });

    // Toggle: cultural notes
    settingCulturalNotes.addEventListener('change', () => {
        settings.showCulturalNotes = settingCulturalNotes.checked;
        saveSettings(settings);
    });

    // Toggle: interpreted translation
    settingInterpreted.addEventListener('change', () => {
        settings.showInterpreted = settingInterpreted.checked;
        saveSettings(settings);
    });

    // Toggle: location sharing
    settingLocation.addEventListener('change', () => {
        settings.locationSharing = settingLocation.checked;
        saveSettings(settings);
        if (settings.locationSharing) {
            startLocationWatch();
        } else {
            stopLocationWatch();
        }
    });
}

// --- WTP Survey ---
const WTP_EXCHANGE_KEY = 'gist_total_exchanges';
const WTP_SHOWN_KEY = 'gist_wtp_shown';
const WTP_TRIGGER = 10;

function getExchangeCount() {
    return parseInt(localStorage.getItem(WTP_EXCHANGE_KEY) || '0', 10);
}

function incrementExchangeCount() {
    const count = getExchangeCount() + 1;
    localStorage.setItem(WTP_EXCHANGE_KEY, String(count));
    return count;
}

function shouldShowWtpSurvey() {
    return !localStorage.getItem(WTP_SHOWN_KEY) && getExchangeCount() >= WTP_TRIGGER;
}

function showWtpSurvey() {
    const overlay = document.getElementById('wtp-overlay');
    if (!overlay) return;
    overlay.classList.remove('hidden');
    if (window.gistAnalytics) window.gistAnalytics.trackEvent('wtp_shown');
}

function closeWtpSurvey() {
    const overlay = document.getElementById('wtp-overlay');
    if (overlay) overlay.classList.add('hidden');
    localStorage.setItem(WTP_SHOWN_KEY, 'dismissed');
    if (window.gistAnalytics) window.gistAnalytics.trackEvent('wtp_dismissed');
}

function submitWtpResponse(answer) {
    localStorage.setItem(WTP_SHOWN_KEY, answer);
    if (window.gistAnalytics) window.gistAnalytics.trackEvent('wtp_response', { answer });

    // Show thank-you state
    const overlay = document.getElementById('wtp-overlay');
    const sheet = overlay.querySelector('.wtp-sheet');
    sheet.innerHTML = '<div class="wtp-thanks"><div class="wtp-thanks-emoji">🙏</div><div class="wtp-thanks-text">Thanks for the feedback!</div></div>';
    setTimeout(() => { overlay.classList.add('hidden'); }, 1500);
}

function initWtpListeners() {
    const closeBtn = document.getElementById('btn-close-wtp');
    if (closeBtn) closeBtn.addEventListener('click', closeWtpSurvey);

    const overlay = document.getElementById('wtp-overlay');
    if (overlay) {
        overlay.addEventListener('click', (e) => {
            if (e.target === overlay) closeWtpSurvey();
        });
        overlay.querySelectorAll('.wtp-btn').forEach(btn => {
            btn.addEventListener('click', () => submitWtpResponse(btn.dataset.answer));
        });
    }
}

function onExchangeComplete() {
    const count = incrementExchangeCount();
    if (count === WTP_TRIGGER && shouldShowWtpSurvey()) {
        // Delay slightly so the translation result renders first
        setTimeout(showWtpSurvey, 1500);
    }
}

// --- Init ---
async function init() {
    // Set initial language UI
    updateLanguageUI();

    // Mic buttons — tap to toggle
    btnMicEn.addEventListener('click', () => toggleRecording('speaker_a'));
    btnMicThem.addEventListener('click', () => toggleRecording('speaker_b'));

    // Context input
    btnSendContext.addEventListener('click', () => {
        const text = contextInput.value;
        if (text.trim()) {
            sendContextNote(text);
            contextInput.value = '';
        }
    });

    contextInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            const text = contextInput.value;
            if (text.trim()) {
                sendContextNote(text);
                contextInput.value = '';
            }
        }
    });

    // Voice context
    btnVoiceContext.addEventListener('click', async () => {
        if (isContextRecording) {
            await stopContextRecording();
        } else {
            await startContextRecording();
        }
    });

    // Conversations sidebar
    btnConversations.addEventListener('click', () => {
        loadConversations();
        conversationsOverlay.classList.remove('hidden');
    });

    btnCloseConversations.addEventListener('click', () => {
        conversationsOverlay.classList.add('hidden');
    });

    conversationsOverlay.addEventListener('click', (e) => {
        if (e.target === conversationsOverlay) {
            conversationsOverlay.classList.add('hidden');
        }
    });

    // Language picker
    btnLangPicker.addEventListener('click', openLanguagePicker);
    langPickerOverlay.addEventListener('click', (e) => {
        if (e.target === langPickerOverlay) {
            langPickerOverlay.classList.add('hidden');
        }
    });

    // New conversation
    btnNewConversation.addEventListener('click', startNewConversation);

    // Settings
    initSettingsListeners();

    // WTP Survey
    initWtpListeners();

    // Location (respects settings)
    startLocationWatch();

    // Mic is acquired on-demand in startRecording() — no eager init needed

    // Unregister old service worker and clear caches
    if ('serviceWorker' in navigator) {
        try {
            // Force fetch the self-destructing sw.js to replace any cached version
            const reg = await navigator.serviceWorker.getRegistration();
            if (reg) {
                await reg.update();
                // Also manually clear caches in case SW update is slow
                const keys = await caches.keys();
                await Promise.all(keys.map((k) => caches.delete(k)));
            }
        } catch (err) {
            console.log('SW cleanup:', err);
        }
    }
}

init();

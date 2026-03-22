/**
 * Gist — AI Interpreter PWA
 * Landscape split-screen with asymmetric UX:
 * - Left (YOU): Interpreter mode — context notes, literal + interpreted + cultural notes
 * - Right (THEM): Simple translate view — just shows the translation they need
 */

const API_BASE = '';

// --- State ---
let currentSessionId = null;
let targetLanguage = null;
let mediaRecorder = null;
let audioChunks = [];
let isRecording = false;
let currentSpeaker = null;
let currentPosition = null;

// --- Setup screen DOM ---
const setupScreen = document.getElementById('setup-screen');
const interpreterScreen = document.getElementById('interpreter-screen');
const targetLangSelect = document.getElementById('target-lang');
const sessionLabelInput = document.getElementById('session-label');
const contextNoteInput = document.getElementById('context-note');
const btnStart = document.getElementById('btn-start');
const btnResume = document.getElementById('btn-resume');

// --- Interpreter screen DOM ---
const chatLeft = document.getElementById('chat-left');
const chatRight = document.getElementById('chat-right');
const statusBar = document.getElementById('status-bar');
const statusText = document.getElementById('status-text');
const btnMicLeft = document.getElementById('btn-mic-left');
const btnMicRight = document.getElementById('btn-mic-right');
const contextInput = document.getElementById('context-input');
const btnSendContext = document.getElementById('btn-send-context');
const otherLangLabel = document.getElementById('other-lang-label');
const btnMenu = document.getElementById('btn-menu');
const menuPanel = document.getElementById('menu-panel');
const btnNewSessionMenu = document.getElementById('btn-new-session-menu');
const btnAddContextMenu = document.getElementById('btn-add-context-menu');
const btnBackSetup = document.getElementById('btn-back-setup');

// Language display names
const LANG_NAMES = {
    vietnamese: 'Tiếng Việt',
    thai: 'ไทย',
    lao: 'ລາວ',
    khmer: 'ខ្មែរ',
    burmese: 'မြန်မာ',
    bahasa: 'Bahasa',
    mandarin: '中文',
    japanese: '日本語',
    korean: '한국어',
    auto: 'Auto',
};

const LANG_HINTS = {
    vietnamese: 'Nhấn và giữ để nói',
    thai: 'กดค้างเพื่อพูด',
    lao: 'ກົດຄ້າງໄວ້ເພື່ອເວົ້າ',
    khmer: 'ចុចឱ្យជាប់ដើម្បីនិយាយ',
    burmese: 'စကားပြောရန် ဖိထားပါ',
    bahasa: 'Tekan dan tahan untuk bicara',
    mandarin: '按住说话',
    japanese: '長押しで話す',
    korean: '길게 눌러 말하기',
    auto: 'Press and hold to speak',
};

// --- Geolocation ---
function startLocationWatch() {
    if (!navigator.geolocation) return;
    navigator.geolocation.watchPosition(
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
        mediaRecorder = new MediaRecorder(stream, {
            mimeType: MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
                ? 'audio/webm;codecs=opus'
                : 'audio/webm'
        });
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

function startRecording(speaker) {
    if (isRecording || !mediaRecorder) return;
    isRecording = true;
    currentSpeaker = speaker;
    audioChunks = [];

    const btn = speaker === 'speaker_a' ? btnMicLeft : btnMicRight;
    btn.classList.add('recording');

    const otherBtn = speaker === 'speaker_a' ? btnMicRight : btnMicLeft;
    otherBtn.disabled = true;

    showStatus(speaker === 'speaker_a' ? '🔴 Recording...' : '🔴 Recording...', 'recording');
    mediaRecorder.start(100);
}

async function stopRecording() {
    if (!isRecording || !mediaRecorder) return;

    return new Promise((resolve) => {
        mediaRecorder.onstop = async () => {
            const blob = new Blob(audioChunks, { type: 'audio/webm' });
            audioChunks = [];
            isRecording = false;

            btnMicLeft.classList.remove('recording');
            btnMicRight.classList.remove('recording');
            btnMicLeft.disabled = false;
            btnMicRight.disabled = false;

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
async function processAudio(blob, speaker) {
    showStatus('Interpreting...', 'processing');

    if (!currentSessionId) {
        await createSession();
    }

    const formData = new FormData();
    formData.append('audio', blob, 'recording.webm');
    formData.append('session_id', currentSessionId);
    formData.append('speaker', speaker);
    if (targetLanguage && targetLanguage !== 'auto') {
        formData.append('target_language', targetLanguage);
    }
    if (currentPosition) {
        formData.append('latitude', currentPosition.latitude);
        formData.append('longitude', currentPosition.longitude);
        formData.append('geo_accuracy', currentPosition.accuracy);
    }

    try {
        btnMicLeft.disabled = true;
        btnMicRight.disabled = true;

        const resp = await fetch(`${API_BASE}/api/interpret`, {
            method: 'POST',
            body: formData,
        });

        if (!resp.ok) {
            const err = await resp.json().catch(() => ({ detail: 'Unknown error' }));
            throw new Error(err.detail || `HTTP ${resp.status}`);
        }

        const result = await resp.json();
        addBubbles(result);
        hideStatus();
    } catch (err) {
        console.error('Interpret error:', err);
        showStatus(`Error: ${err.message}`, 'error');
        setTimeout(hideStatus, 4000);
    } finally {
        btnMicLeft.disabled = false;
        btnMicRight.disabled = false;
    }
}

async function createSession(label, lang) {
    const body = {};
    if (label) body.label = label;
    if (lang) body.target_language = lang;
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
    return data;
}

async function sendContextNote(text) {
    if (!currentSessionId || !text.trim()) return;

    try {
        await fetch(`${API_BASE}/api/context`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_id: currentSessionId, context: text.trim() }),
        });

        // Show in left panel as a context note
        const bubble = document.createElement('div');
        bubble.className = 'bubble context-note';
        bubble.textContent = `📝 ${text.trim()}`;
        chatLeft.appendChild(bubble);
        scrollToBottom(chatLeft);
    } catch (err) {
        console.error('Context note error:', err);
    }
}

// --- UI: Add bubbles to both panels ---
function addBubbles(result) {
    const t = result.translation;
    const isSpeakerA = result.speaker === 'speaker_a';

    // Clear empty hints
    clearEmptyHints();

    // LEFT PANEL (English/interpreter view)
    const leftBubble = document.createElement('div');
    leftBubble.className = `bubble ${isSpeakerA ? 'outgoing' : 'incoming'}`;

    if (isSpeakerA) {
        // Aaron spoke English — left shows what he said
        leftBubble.innerHTML = `
            <div class="original">${esc(t.original_transcript)}</div>
        `;
    } else {
        // Other person spoke — left shows English translation (interpreter style)
        let leftHtml = `<div class="translation">`;
        leftHtml += `<div class="literal">${esc(t.literal_translation)}</div>`;
        if (t.interpreted_translation && t.interpreted_translation !== t.literal_translation) {
            leftHtml += `<div class="interpreted">${esc(t.interpreted_translation)}</div>`;
        }
        if (t.cultural_notes) {
            leftHtml += `<div class="cultural-note">💡 ${esc(t.cultural_notes)}</div>`;
        }
        leftHtml += `</div>`;
        leftBubble.innerHTML = leftHtml;
    }
    chatLeft.appendChild(leftBubble);
    scrollToBottom(chatLeft);

    // RIGHT PANEL (Other language / translate view — clean, simple)
    const rightBubble = document.createElement('div');
    rightBubble.className = `bubble ${isSpeakerA ? 'incoming' : 'outgoing'}`;

    if (isSpeakerA) {
        // Aaron spoke — right shows translation for the other person (Google Translate style)
        rightBubble.innerHTML = `
            <div class="original">${esc(t.literal_translation)}</div>
        `;
    } else {
        // Other person spoke — right shows what they said in their language
        rightBubble.innerHTML = `
            <div class="original">${esc(t.original_transcript)}</div>
        `;
    }
    chatRight.appendChild(rightBubble);
    scrollToBottom(chatRight);
}

function clearEmptyHints() {
    chatLeft.querySelectorAll('.empty-hint').forEach(el => el.remove());
    chatRight.querySelectorAll('.empty-hint').forEach(el => el.remove());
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

// --- Mic button setup ---
function setupMicButton(btn, speaker) {
    let touchStarted = false;

    btn.addEventListener('touchstart', (e) => {
        e.preventDefault();
        touchStarted = true;
        startRecording(speaker);
    }, { passive: false });

    btn.addEventListener('touchend', (e) => {
        e.preventDefault();
        if (touchStarted) {
            touchStarted = false;
            stopRecording();
        }
    }, { passive: false });

    btn.addEventListener('touchcancel', (e) => {
        e.preventDefault();
        if (touchStarted) {
            touchStarted = false;
            stopRecording();
        }
    }, { passive: false });

    btn.addEventListener('mousedown', () => {
        if (!touchStarted) startRecording(speaker);
    });

    btn.addEventListener('mouseup', () => {
        if (!touchStarted && isRecording) stopRecording();
    });

    btn.addEventListener('mouseleave', () => {
        if (!touchStarted && isRecording) stopRecording();
    });
}

// --- Screen transitions ---
async function startInterpreting() {
    targetLanguage = targetLangSelect.value;
    const label = sessionLabelInput.value.trim() || null;
    const context = contextNoteInput.value.trim();

    // Update other side label
    otherLangLabel.textContent = LANG_NAMES[targetLanguage] || targetLanguage;

    // Update right panel hint
    const rightHint = chatRight.querySelector('.empty-hint');
    if (rightHint) {
        rightHint.textContent = LANG_HINTS[targetLanguage] || LANG_HINTS.auto;
    }

    // Create session
    await createSession(label, targetLanguage);

    // Send initial context if provided
    if (context) {
        await sendContextNote(context);
    }

    // Switch screens
    setupScreen.classList.add('hidden');
    interpreterScreen.classList.remove('hidden');

    // Try to lock to landscape
    try {
        if (screen.orientation && screen.orientation.lock) {
            await screen.orientation.lock('landscape');
        }
    } catch (e) {
        // Not all browsers support this, that's fine
    }
}

function backToSetup() {
    interpreterScreen.classList.add('hidden');
    setupScreen.classList.remove('hidden');
    menuPanel.classList.add('hidden');

    // Unlock orientation
    try {
        if (screen.orientation && screen.orientation.unlock) {
            screen.orientation.unlock();
        }
    } catch (e) {}
}

// --- Init ---
async function init() {
    const micReady = await initMediaRecorder();
    if (!micReady) return;

    startLocationWatch();

    // Setup mic buttons
    setupMicButton(btnMicLeft, 'speaker_a');
    setupMicButton(btnMicRight, 'speaker_b');

    // Start button
    btnStart.addEventListener('click', startInterpreting);

    // Context input
    btnSendContext.addEventListener('click', () => {
        const text = contextInput.value;
        if (text.trim()) {
            sendContextNote(text);
            contextInput.value = '';
        }
    });

    contextInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            const text = contextInput.value;
            if (text.trim()) {
                sendContextNote(text);
                contextInput.value = '';
            }
        }
    });

    // Menu
    btnMenu.addEventListener('click', () => {
        menuPanel.classList.toggle('hidden');
    });

    btnNewSessionMenu.addEventListener('click', async () => {
        menuPanel.classList.add('hidden');
        chatLeft.innerHTML = '<div class="empty-hint">Press and hold to speak</div>';
        chatRight.innerHTML = `<div class="empty-hint">${LANG_HINTS[targetLanguage] || LANG_HINTS.auto}</div>`;
        currentSessionId = null;
        await createSession(null, targetLanguage);
    });

    btnAddContextMenu.addEventListener('click', () => {
        menuPanel.classList.add('hidden');
        contextInput.focus();
    });

    btnBackSetup.addEventListener('click', () => {
        menuPanel.classList.add('hidden');
        backToSetup();
    });

    // Close menu on outside tap
    document.addEventListener('click', (e) => {
        if (!menuPanel.contains(e.target) && e.target !== btnMenu) {
            menuPanel.classList.add('hidden');
        }
    });

    // Register service worker
    if ('serviceWorker' in navigator) {
        try {
            await navigator.serviceWorker.register('/sw.js');
        } catch (err) {
            console.log('SW registration failed:', err);
        }
    }
}

init();

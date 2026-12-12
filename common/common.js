/**
 * DARK ZEUS v4.0.0
 * Developed by rayzien
 * 3-Color Pokémon Theme Common Shared Engine
 */

window.PROJECT_INFO = {
    name: "DARK ZEUS",
    version: "v4.0.0",
    developer: "rayzien"
};

let socket = null;
let localConfig = {};
let notificationsEnabled = false;
let structuredCatches = [];

// Dynamic Audio Synthesizer Hook
const AudioContext = window.AudioContext || window.webkitAudioContext;
let audioCtx = null;
const NOT_CAUGHT_AUDIO_SRC = '/assets/pokemon_not_caught.mp3';
let notCaughtAudio = null;

function _playWebAudioFallback(type) {
    if (!audioCtx) {
        audioCtx = new AudioContext();
    }
    if (audioCtx.state === 'suspended') {
        audioCtx.resume();
    }
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    const now = audioCtx.currentTime;

    if (type === 'click') {
        osc.type = 'sine';
        osc.frequency.setValueAtTime(800, now);
        osc.frequency.exponentialRampToValueAtTime(150, now + 0.1);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.linearRampToValueAtTime(0.001, now + 0.1);
        osc.start(now);
        osc.stop(now + 0.1);
    } else if (type === 'toggle-on') {
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(300, now);
        osc.frequency.exponentialRampToValueAtTime(600, now + 0.15);
        gain.gain.setValueAtTime(0.06, now);
        gain.gain.linearRampToValueAtTime(0.001, now + 0.15);
        osc.start(now);
        osc.stop(now + 0.15);
    } else if (type === 'toggle-off') {
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(500, now);
        osc.frequency.exponentialRampToValueAtTime(250, now + 0.15);
        gain.gain.setValueAtTime(0.06, now);
        gain.gain.linearRampToValueAtTime(0.001, now + 0.15);
        osc.start(now);
        osc.stop(now + 0.15);
    } else if (type === 'success') {
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(523.25, now);
        osc.frequency.setValueAtTime(659.25, now + 0.09);
        osc.frequency.setValueAtTime(783.99, now + 0.18);
        osc.frequency.setValueAtTime(1046.50, now + 0.27);
        gain.gain.setValueAtTime(0.14, now);
        gain.gain.linearRampToValueAtTime(0.001, now + 0.55);
        osc.start(now);
        osc.stop(now + 0.55);
    } else if (type === 'fail' || type === 'not_caught') {
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(330, now);
        osc.frequency.exponentialRampToValueAtTime(110, now + 0.35);
        gain.gain.setValueAtTime(0.04, now);
        gain.gain.linearRampToValueAtTime(0.001, now + 0.35);
        osc.start(now);
        osc.stop(now + 0.35);
    } else if (type === 'toast') {
        osc.type = 'sine';
        osc.frequency.setValueAtTime(440, now);
        osc.frequency.exponentialRampToValueAtTime(880, now + 0.2);
        gain.gain.setValueAtTime(0.06, now);
        gain.gain.linearRampToValueAtTime(0.001, now + 0.2);
        osc.start(now);
        osc.stop(now + 0.2);
    }
}

function playSound(type) {
    try {
        if (type === 'fail' || type === 'not_caught') {
            window.__lastSoundPlayed = NOT_CAUGHT_AUDIO_SRC;
            try {
                if (!notCaughtAudio) {
                    notCaughtAudio = new Audio(NOT_CAUGHT_AUDIO_SRC);
                    notCaughtAudio.preload = 'auto';
                    notCaughtAudio.volume = 0.75;
                }
                notCaughtAudio.currentTime = 0;
                const playPromise = notCaughtAudio.play();
                if (playPromise && typeof playPromise.catch === 'function') {
                    playPromise.catch(() => _playWebAudioFallback('fail'));
                }
                return;
            } catch (err) {}
        }
        window.__lastSoundPlayed = type;
        _playWebAudioFallback(type);
    } catch (e) {
        console.error("Audio synthesis error:", e);
    }
}

/* ─── NEW UI NOTIFICATION TOAST ─── */
let notificationHistory = [];
let logEntriesCache = [];
let logActiveFilter = 'all';
let logAutoScroll = true;

try {
    const savedNotifs = localStorage.getItem('darkzeus_notif_history');
    if (savedNotifs) notificationHistory = JSON.parse(savedNotifs) || [];
} catch (e) {}

function _nowTimeStr() {
    const d = new Date();
    return d.toTimeString().slice(0, 8);
}

function renderNotifHistory() {
    const listEl = document.getElementById('notif-history-list');
    const dotEl = document.getElementById('notif-dot') || document.querySelector('.notif-dot');
    if (dotEl) {
        dotEl.classList.toggle('has-unread', notificationHistory.length > 0);
    }
    if (!listEl) return;
    if (notificationHistory.length === 0) {
        listEl.innerHTML = '<div class="notif-empty">No notifications yet.</div>';
        return;
    }
    listEl.innerHTML = notificationHistory.map(item => {
        const cls = item.kind === 'success' ? 'is-success' : (item.kind === 'fail' ? 'is-fail' : '');
        return `<div class="notif-history-item ${cls}">
            <div class="notif-item-top"><span>${item.title || 'SYSTEM'}</span><span class="notif-item-time">${item.time || ''}</span></div>
            <div class="notif-item-body">${item.body || ''}</div>
        </div>`;
    }).join('');
}

function recordNotificationEvent(title, body, kind = 'info', timeStr = '') {
    const cleanTitle = String(title || 'SYSTEM');
    const cleanBody = String(body || '');
    const tVal = String(timeStr || _nowTimeStr());
    if (notificationHistory.some(x => x.title === cleanTitle && x.body === cleanBody && x.time === tVal)) {
        return;
    }
    const entry = {
        time: tVal,
        title: cleanTitle,
        body: cleanBody,
        kind: kind
    };
    notificationHistory.unshift(entry);
    if (notificationHistory.length > 100) notificationHistory.pop();
    try {
        localStorage.setItem('darkzeus_notif_history', JSON.stringify(notificationHistory));
    } catch (e) {}
    renderNotifHistory();
}

function _notifSigFromCatch(item) {
    if (!item || typeof item !== 'object') return '';
    return `${item.time || ''}|${item.name || ''}|${item.status || ''}`;
}

function syncNotificationsFromCatches(catches) {
    if (!Array.isArray(catches) || catches.length === 0) return;
    let clearedSig = '';
    try {
        clearedSig = localStorage.getItem('darkzeus_notif_cleared_sig') || '';
    } catch (e) {}

    const freshItems = [];
    for (const row of catches.slice(0, 60)) {
        const sig = _notifSigFromCatch(row);
        if (clearedSig && sig === clearedSig) break;
        const status = String(row.status || 'success').toLowerCase();
        const title = status === 'success' ? 'SECURED' : 'FAILED';
        const body = `${row.name || 'Pokemon'} (${row.rarity || 'COMMON'})`;
        const kind = status === 'success' ? 'success' : 'fail';
        freshItems.push({
            time: String(row.time || ''),
            title,
            body,
            kind,
        });
    }
    if (freshItems.length === 0) return;

    const merged = [];
    const seen = new Set();
    const pushUnique = (entry) => {
        const key = `${entry.time}|${entry.title}|${entry.body}`;
        if (!seen.has(key)) {
            seen.add(key);
            merged.push(entry);
        }
    };
    freshItems.forEach(pushUnique);
    notificationHistory.forEach(pushUnique);
    notificationHistory = merged.slice(0, 100);
    try {
        localStorage.setItem('darkzeus_notif_history', JSON.stringify(notificationHistory));
    } catch (e) {}
    renderNotifHistory();
}

function toggleNotifHistory(forceState) {
    const panel = document.getElementById('notif-history-panel');
    if (!panel) return;
    const nextOpen = typeof forceState === 'boolean' ? forceState : !panel.classList.contains('open');
    panel.classList.toggle('open', nextOpen);
    panel.setAttribute('aria-hidden', nextOpen ? 'false' : 'true');
    if (nextOpen) renderNotifHistory();
}

function clearNotifHistory(fromServerReset = false) {
    notificationHistory = [];
    try {
        localStorage.removeItem('darkzeus_notif_history');
        if (!fromServerReset && structuredCatches.length > 0) {
            localStorage.setItem('darkzeus_notif_cleared_sig', _notifSigFromCatch(structuredCatches[0]));
        } else if (fromServerReset) {
            localStorage.removeItem('darkzeus_notif_cleared_sig');
        }
    } catch (e) {}
    renderNotifHistory();
}

function showToast(title, body, timeStr = '') {
    playSound('toast');
    const ntTitle = document.getElementById('nt-title');
    const ntBody = document.getElementById('nt-body');
    const t = document.getElementById('notif-toast');

    if (title !== 'SYSTEM' || !String(body || '').includes('WebSocket Connected')) {
        const lowT = String(title || '').toLowerCase();
        const kind = lowT.includes('secured') || lowT.includes('caught') ? 'success' : (lowT.includes('fail') || lowT.includes('error') ? 'fail' : 'info');
        recordNotificationEvent(title, body, kind, timeStr);
    }

    if (ntTitle) ntTitle.textContent = title;
    if (ntBody) ntBody.textContent = body;
    if (t) {
        t.classList.add('show');
        setTimeout(() => t.classList.remove('show'), 4500);
    }
}

function closeToast() { 
    const t = document.getElementById('notif-toast');
    if (t) t.classList.remove('show');
}

function syncDashboardFromServer() {
    fetch('/api/history').then(r => r.ok ? r.json() : null).then(rows => {
        if (Array.isArray(rows)) {
            structuredCatches = rows;
            try {
                localStorage.setItem('structuredCatches', JSON.stringify(structuredCatches));
            } catch (e) {}
            if (document.getElementById('catchesGallery')) renderCatchesGallery();
            updateAcquisitionsMetrics();
            syncNotificationsFromCatches(rows);
        }
    }).catch(() => {});

    fetch('/api/config').then(r => r.ok ? r.json() : null).then(cfg => {
        if (cfg && typeof cfg === 'object') {
            localConfig = cfg;
            renderConfigToInputs();
            loadNavbarUserProfile();
            if (document.getElementById('profiles-container')) renderDynamicProfiles();
        }
    }).catch(() => {});

    if (document.getElementById('log-feed')) {
        fetch('/api/logs').then(r => r.ok ? r.json() : null).then(rows => {
            if (Array.isArray(rows)) {
                logEntriesCache = rows;
                renderLogsFeed();
            }
        }).catch(() => {});
    }
}

function connectWebSocket() {
    const badge = document.getElementById('net-badge');
    const badgetxt = document.getElementById('badge-txt');
    const wsProto = window.location.protocol === 'https:' ? 'wss://' : 'ws://';

    socket = new WebSocket(wsProto + window.location.host + '/ws');

    socket.onopen = () => {
        if (badge && badgetxt) {
            badge.className = 'status-badge connected';
            badgetxt.textContent = 'System Active';
        }
        showToast('SYSTEM', 'WebSocket Connected');
    };

    socket.onclose = () => {
        if (badge && badgetxt) {
            badge.className = 'status-badge';
            badgetxt.textContent = 'System Offline';
        }
        setTimeout(connectWebSocket, 4000);
    };

    socket.onmessage = (event) => {
        const frame = JSON.parse(event.data);
        const msg = frame;
        if (frame.type === 'config') {
            localConfig = frame.data;
            renderConfigToInputs();
            loadNavbarUserProfile();
            if (document.getElementById('profiles-container')) {
                renderDynamicProfiles();
            }
        } else if (frame.type === 'logs') {
            logEntriesCache = Array.isArray(frame.data) ? frame.data : [];
            renderLogsFeed();
        } else if (frame.type === 'logs_cleared') {
            logEntriesCache = [];
            renderLogsFeed();
        } else if (frame.type === 'log') {
            appendSystemLog(frame.data, false);
        } else if (msg.type === 'structured_logs') {
            structuredCatches = msg.data || [];
            localStorage.setItem('structuredCatches', JSON.stringify(structuredCatches));
            if (document.getElementById('catchesGallery')) {
                renderCatchesGallery();
            }
            updateAcquisitionsMetrics();
            syncNotificationsFromCatches(structuredCatches);
        } else if (msg.type === 'history_cleared') {
            structuredCatches = [];
            localStorage.setItem('structuredCatches', JSON.stringify(structuredCatches));
            clearNotifHistory(true);
            handleEngineState('reset');
            if (document.getElementById('catchesGallery')) {
                renderCatchesGallery();
            }
            updateAcquisitionsMetrics();
            showToast('History Cleared', 'The catch history database has been wiped.');
        } else if (msg.type === 'structured_log') {
            handleNewCaptureLog(frame.data);
        } else if (frame.type === 'engine_state') {
            handleEngineState(frame.data, frame.image_url);
        } else if (frame.type === 'balance_update') {
            const pEl = document.getElementById('metric-pokecoins');
            if (pEl) {
                pEl.textContent = parseInt(frame.data || 0).toLocaleString();
            }
        } else if (frame.type === 'action_result') {
            const d = frame.data || {};
            showToast(d.success ? 'ACTION OK' : 'ACTION FAILED', d.success ? `${d.action || 'Action'} executed` : (d.error || 'Unknown error'));
        }
    };
}

let heroResetTimer = null;
let currentStepperStage = 'reset';
let navbarProfileTokenLoaded = '';
let _lastHeroEventSig = '';
let _lastHeroEventTs = 0;

function cleanPokemonDisplayName(rawName) {
    let n = String(rawName || '').trim();
    if (!n) return 'Pokemon';
    n = n.replace(/\bnidoran\s*(?:\u2640\ufe0f?|:female:|<a?:female[^:>]*:\d+>)/ig, 'Nidoran-F');
    n = n.replace(/\bnidoran\s*(?:\u2642\ufe0f?|:male:|<a?:male[^:>]*:\d+>)/ig, 'Nidoran-M');
    n = n.replace(/<a?:[^:>]*:\d+>|<\d+>/g, '');
    n = n.replace(/:(?:female|male|shiny|unknown):/ig, '');
    n = n.replace(/\(\s*[\d.,]+\s*%\s*\)/g, '');
    n = n.replace(/[\u2640\u2642\u2728\ufe0f\u200d]+/g, '');
    n = n.replace(/\s+/g, ' ').replace(/^[.,!\s-]+|[.,!\s-]+$/g, '').trim();
    return n || 'Pokemon';
}

function getPokemonSpriteCandidates(rawName, discordFallbackUrl = '') {
    const displayName = cleanPokemonDisplayName(rawName);
    const low = displayName.toLowerCase();
    const skipCustomThirdParty = (
        !displayName ||
        low === 'pokemon' ||
        low === 'button catch' ||
        low.includes('chef ') ||
        low.includes('prof ') ||
        low.includes('mosslax') ||
        low.includes('santa ') ||
        low.includes('halloween ') ||
        low.includes('valentine ')
    );

    const out = [];
    if (!skipCustomThirdParty) {
        // Normalize regional & special form slugs for Showdown animated GIF + PokemonDB Home PNG
        let ascii = low.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[’'`.:]/g, '');
        let sdSlug = '';
        let dbSlug = '';

        const trimMatch = ascii.match(/^(heart|star|diamond|debutante|matron|dandy|la reine|kabuki|pharaoh)\s+trim\s+furfrou$/);
        if (trimMatch) {
            const trimKey = trimMatch[1].replace(/\s+/g, '');
            const trimDash = trimMatch[1].replace(/\s+/g, '-');
            sdSlug = `furfrou${trimKey}`;
            dbSlug = `furfrou-${trimDash}`;
        } else if (ascii === 'roaming gimmighoul' || ascii === 'gimmighoul roaming') {
            sdSlug = 'gimmighoulroaming';
            dbSlug = 'gimmighoul-roaming';
        } else if (ascii.startsWith('alolan ')) {
            const base = ascii.slice(7).trim();
            sdSlug = base.replace(/[^a-z0-9]/g, '') + 'alola';
            dbSlug = base.replace(/[^a-z0-9]+/g, '-') + '-alolan';
        } else if (ascii.startsWith('galarian ')) {
            const base = ascii.slice(9).trim();
            sdSlug = base.replace(/[^a-z0-9]/g, '') + 'galar';
            dbSlug = base.replace(/[^a-z0-9]+/g, '-') + '-galarian';
        } else if (ascii.startsWith('hisuian ')) {
            const base = ascii.slice(8).trim();
            sdSlug = base.replace(/[^a-z0-9]/g, '') + 'hisui';
            dbSlug = base.replace(/[^a-z0-9]+/g, '-') + '-hisuian';
        } else if (ascii.startsWith('paldean ')) {
            const base = ascii.slice(8).trim();
            sdSlug = base.replace(/[^a-z0-9]/g, '') + 'paldea';
            dbSlug = base.replace(/[^a-z0-9]+/g, '-') + '-paldean';
        } else {
            sdSlug = ascii.replace(/[^a-z0-9]/g, '');
            dbSlug = ascii.replace(/[^a-z0-9-]+/g, '-').replace(/^-+|-+$/g, '');
        }

        if (dbSlug) out.push(`https://img.pokemondb.net/sprites/home/normal/${dbSlug}.png`);
        if (sdSlug) out.push(`https://play.pokemonshowdown.com/sprites/ani/${sdSlug}.gif`);
    }

    const cleanFallback = String(discordFallbackUrl || '').trim();
    if (cleanFallback && cleanFallback.startsWith('http')) {
        out.push(cleanFallback);
    }
    return { displayName, sources: out };
}

function _applyImgWithFallback(imgEl, sources, onAllFailed, onLoaded) {
    if (!imgEl) return;
    if (!sources || sources.length === 0) {
        imgEl.onload = null;
        imgEl.onerror = null;
        imgEl.removeAttribute('src');
        imgEl.style.display = 'none';
        if (onAllFailed) onAllFailed();
        return;
    }
    let idx = 0;
    imgEl.onload = () => {
        if (onLoaded) onLoaded(imgEl);
    };
    imgEl.onerror = () => {
        idx += 1;
        if (idx < sources.length) {
            imgEl.src = sources[idx];
        } else {
            imgEl.onload = null;
            imgEl.onerror = null;
            imgEl.removeAttribute('src');
            imgEl.style.display = 'none';
            if (onAllFailed) onAllFailed();
        }
    };
    imgEl.style.display = 'block';
    imgEl.src = sources[0];
    if (imgEl.complete && imgEl.naturalWidth > 0 && onLoaded) {
        onLoaded(imgEl);
    }
}

function getDiscordAvatarUrl(data) {
    if (!data || !data.id) return '/logo.png';
    if (data.avatar) {
        const ext = String(data.avatar).startsWith('a_') ? 'gif' : 'png';
        return `https://cdn.discordapp.com/avatars/${data.id}/${data.avatar}.${ext}?size=128`;
    }
    const discrim = parseInt(data.discriminator || '0', 10);
    let idx = 0;
    if (!Number.isNaN(discrim) && discrim > 0) {
        idx = discrim % 5;
    } else {
        try {
            idx = Number((BigInt(String(data.id)) >> 22n) % 6n);
        } catch (e) {
            idx = 0;
        }
    }
    return `https://cdn.discordapp.com/embed/avatars/${idx}.png`;
}

async function loadNavbarUserProfile(forceApply = false) {
    const pill = document.getElementById('nav-user-pill');
    const avatarEl = document.getElementById('nav-user-avatar');
    const nameEl = document.getElementById('nav-user-name');
    if (!pill || !avatarEl || !nameEl) {
        if (!forceApply) {
            setTimeout(() => loadNavbarUserProfile(true), 120);
        }
        return;
    }

    const tok = (localConfig && localConfig.token ? String(localConfig.token) : '').trim();
    if (!tok || tok === 'YOUR_DISCORD_USER_TOKEN' || tok === 'YOUR_TOKEN_HERE') {
        try {
            const cachedRaw = sessionStorage.getItem('darkzeus_nav_profile');
            if (cachedRaw) {
                const cached = JSON.parse(cachedRaw);
                if (cached.avatarUrl && cached.displayName) {
                    avatarEl.src = cached.avatarUrl;
                    nameEl.textContent = cached.displayName;
                    return;
                }
            }
        } catch (e) {}
        nameEl.textContent = 'NO ACCOUNT';
        avatarEl.src = '/logo.png';
        return;
    }

    try {
        const cachedRaw = sessionStorage.getItem('darkzeus_nav_profile');
        if (cachedRaw) {
            const cached = JSON.parse(cachedRaw);
            if (cached.token === tok && cached.avatarUrl && cached.displayName) {
                avatarEl.src = cached.avatarUrl;
                nameEl.textContent = cached.displayName;
                if (navbarProfileTokenLoaded === tok) return;
            }
        }
    } catch (e) {}

    if (!forceApply && navbarProfileTokenLoaded === tok) return;
    navbarProfileTokenLoaded = tok;

    try {
        const r = await fetch(`/api/discord/me?token=${encodeURIComponent(tok)}`);
        if (!r.ok) return;
        const data = await r.json();
        if (data && data.id) {
            const avatarUrl = getDiscordAvatarUrl(data);
            const displayName = data.global_name || data.username || 'DISCORD';
            avatarEl.src = avatarUrl;
            nameEl.textContent = displayName;
            try {
                sessionStorage.setItem('darkzeus_nav_profile', JSON.stringify({
                    token: tok,
                    avatarUrl,
                    displayName
                }));
            } catch (e) {}
        }
    } catch (e) {}
}

function setStepperStage(stage, detailText) {
    const fBar = document.getElementById('flow-bar');
    const fDetails = document.getElementById('flow-details');
    const n1 = document.getElementById('flow-node-1');
    const n2 = document.getElementById('flow-node-2');
    const n3 = document.getElementById('flow-node-3');
    const l1 = document.getElementById('flow-label-1');
    const l2 = document.getElementById('flow-label-2');
    const l3 = document.getElementById('flow-label-3');
    if (!fBar || !fDetails || !n1 || !n2 || !n3) return;

    currentStepperStage = stage || 'reset';
    if (l1) l1.classList.remove('is-lit');
    if (l2) l2.classList.remove('is-lit');
    if (l3) l3.classList.remove('is-lit');

    if (stage === 'detected') {
        n1.className = 'flow-node-wrapper active-detect is-current';
        n2.className = 'flow-node-wrapper';
        n3.className = 'flow-node-wrapper';
        fBar.className = 'hp-bar-inner is-flowing';
        fBar.style.width = '22%';
        fDetails.style.color = '#ff3b4e';
        if (l1) l1.classList.add('is-lit');
    } else if (stage === 'identified') {
        n1.className = 'flow-node-wrapper active-detect';
        n2.className = 'flow-node-wrapper active-sent is-current';
        n3.className = 'flow-node-wrapper';
        fBar.className = 'hp-bar-inner is-flowing';
        fBar.style.width = '42%';
        fDetails.style.color = 'var(--c2)';
        if (l1) l1.classList.add('is-lit');
        if (l2) l2.classList.add('is-lit');
    } else if (stage === 'catch_sent') {
        n1.className = 'flow-node-wrapper active-detect';
        n2.className = 'flow-node-wrapper active-sent is-current';
        n3.className = 'flow-node-wrapper';
        fBar.className = 'hp-bar-inner is-flowing';
        fBar.style.width = '50%';
        fDetails.style.color = 'var(--c2)';
        if (l1) l1.classList.add('is-lit');
        if (l2) l2.classList.add('is-lit');
    } else if (stage === 'caught') {
        n1.className = 'flow-node-wrapper active-detect';
        n2.className = 'flow-node-wrapper active-sent';
        n3.className = 'flow-node-wrapper active-caught is-current';
        fBar.className = 'hp-bar-inner is-caught';
        fBar.style.width = '100%';
        fDetails.style.color = '#ffffff';
        if (l1) l1.classList.add('is-lit');
        if (l2) l2.classList.add('is-lit');
        if (l3) l3.classList.add('is-lit');
    } else if (stage === 'missed') {
        n1.className = 'flow-node-wrapper active-detect';
        n2.className = 'flow-node-wrapper active-sent';
        n3.className = 'flow-node-wrapper active-missed is-current';
        fBar.className = 'hp-bar-inner is-missed';
        fBar.style.width = '100%';
        fDetails.style.color = '#ff3b4e';
        if (l1) l1.classList.add('is-lit');
        if (l2) l2.classList.add('is-lit');
        if (l3) l3.classList.add('is-lit');
    } else {
        n1.className = 'flow-node-wrapper';
        n2.className = 'flow-node-wrapper';
        n3.className = 'flow-node-wrapper';
        fBar.className = 'hp-bar-inner';
        fBar.style.width = '0%';
        fDetails.style.color = 'var(--c2)';
    }

    if (detailText) {
        fDetails.textContent = detailText;
    }
}

function _triggerHeroMotionClass(imgEl, classes) {
    if (!imgEl) return;
    imgEl.className = '';
    void imgEl.offsetWidth; // Restart right-to-left entrance smoothly
    imgEl.className = classes;
}

let _heroRevealSafetyTimer = null;

function _applyShowdownSprite(imgEl, name, motionClasses, syncCtx) {
    const resolved = getPokemonSpriteCandidates(name);
    const ctx = syncCtx || {};
    let revealed = false;

    if (_heroRevealSafetyTimer) {
        clearTimeout(_heroRevealSafetyTimer);
        _heroRevealSafetyTimer = null;
    }

    const revealTogether = (withImg) => {
        if (revealed) return;
        revealed = true;
        if (_heroRevealSafetyTimer) {
            clearTimeout(_heroRevealSafetyTimer);
            _heroRevealSafetyTimer = null;
        }
        requestAnimationFrame(() => {
            if (withImg && imgEl) {
                imgEl.style.opacity = '';
                imgEl.style.display = 'block';
                if (motionClasses) {
                    _triggerHeroMotionClass(imgEl, motionClasses);
                }
            }
            if (ctx.nameEl && ctx.displayLabel) {
                ctx.nameEl.textContent = ctx.displayLabel;
                ctx.nameEl.style.display = 'block';
                ctx.nameEl.classList.remove('is-revealing');
                void ctx.nameEl.offsetWidth;
                ctx.nameEl.classList.add('is-revealing');
            }
            if (ctx.bgEl && ctx.bgClass) {
                ctx.bgEl.className = ctx.bgClass;
            }
            if (ctx.onRevealed) ctx.onRevealed();
        });
    };

    if (ctx.nameEl) {
        ctx.nameEl.style.display = 'none';
    }
    if (imgEl && resolved.sources.length > 0) {
        imgEl.style.opacity = '0';
        _heroRevealSafetyTimer = setTimeout(() => revealTogether(true), 700);
    }

    _applyImgWithFallback(
        imgEl,
        resolved.sources,
        () => revealTogether(false),
        () => revealTogether(true)
    );
    return resolved.displayName;
}

function handleEngineState(state, imageUrl) {
    const imgEl = document.getElementById('hero-detected-img');
    const nameEl = document.getElementById('hero-detected-name');
    const bgEl = document.getElementById('hero-pokemon-bg');
    const detectHudEl = document.getElementById('hero-detecting-hud');

    const cleanedTarget = imageUrl ? cleanPokemonDisplayName(imageUrl) : '';
    const sig = `${state}|${cleanedTarget}`;
    const now = Date.now();
    if (detectHudEl && state !== 'detected') {
        detectHudEl.classList.remove('is-visible');
    }
    if ((state === 'caught' || state === 'missed') && sig === _lastHeroEventSig && (now - _lastHeroEventTs) < 2500) {
        return;
    }
    _lastHeroEventSig = sig;
    _lastHeroEventTs = now;

    if (heroResetTimer) {
        clearTimeout(heroResetTimer);
        heroResetTimer = null;
    }
    if (_heroRevealSafetyTimer) {
        clearTimeout(_heroRevealSafetyTimer);
        _heroRevealSafetyTimer = null;
    }

    if (state === 'detected') {
        setStepperStage('detected', 'Attempting Catch...');
        heroResetTimer = setTimeout(() => {
            handleEngineState('reset');
            heroResetTimer = null;
        }, 18000);
    } else if (state === 'identified') {
        setStepperStage('identified', `${(cleanedTarget || 'POKÉMON').toUpperCase()} — DISPATCHING CATCH`);
        heroResetTimer = setTimeout(() => {
            handleEngineState('reset');
            heroResetTimer = null;
        }, 18000);
    } else if (state === 'catch_sent') {
        setStepperStage('catch_sent', 'Command Transmitted — Awaiting Confirmation...');
        heroResetTimer = setTimeout(() => {
            handleEngineState('reset');
            heroResetTimer = null;
        }, 18000);
    } else if (state === 'caught') {
        setStepperStage('caught', cleanedTarget ? `CAUGHT: ${cleanedTarget.toUpperCase()}` : 'SUCCESSFULLY SECURED');
    } else if (state === 'missed') {
        setStepperStage('missed', cleanedTarget ? `MISSED ${cleanedTarget.toUpperCase()} — LEARNED FOR NEXT TIME` : 'MISSED — VISUAL MEMORY UPDATED');
    } else if (state === 'reset') {
        setStepperStage('reset', 'Awaiting Discord Gate Events...');
    }

    if (!imgEl) return;

    const persistHeroState = (activeState) => {
        try {
            localStorage.setItem('hero_pokemon_state', JSON.stringify({
                state: activeState,
                imageUrl: cleanedTarget || imageUrl || '',
                src: imgEl.getAttribute('src') || '',
                name: nameEl ? nameEl.textContent : '',
                filter: imgEl.style.filter || '',
                ts: Date.now()
            }));
        } catch(e) {}
    };

    if (state === 'detected') {
        // Clear previous last-caught showcase only when a brand new wild Pokemon is detected
        imgEl.onload = null;
        imgEl.onerror = null;
        imgEl.removeAttribute('src');
        imgEl.style.display = 'none';
        imgEl.style.opacity = '';
        imgEl.className = '';
        if (nameEl) {
            nameEl.textContent = '';
            nameEl.style.display = 'none';
            nameEl.classList.remove('is-revealing');
        }
        if (detectHudEl) detectHudEl.classList.add('is-visible');
        if (bgEl) bgEl.className = 'hero-backdrop-wrap';
    } else if (state === 'identified') {
        if (detectHudEl) detectHudEl.classList.remove('is-visible');
        if (cleanedTarget) {
            const label = cleanedTarget.toUpperCase();
            imgEl.style.filter = 'drop-shadow(0 0 28px var(--c2))';
            _applyShowdownSprite(imgEl, cleanedTarget, 'is-appearing', {
                nameEl,
                displayLabel: label,
                bgEl,
                bgClass: 'hero-backdrop-wrap is-active',
                onRevealed: () => persistHeroState(state)
            });
            return;
        } else if (bgEl) {
            bgEl.className = 'hero-backdrop-wrap';
        }
    } else if (state === 'catch_sent') {
        if (detectHudEl) detectHudEl.classList.remove('is-visible');
        const hasVisibleSprite = imgEl.style.display !== 'none' && Boolean(imgEl.getAttribute('src'));
        if (hasVisibleSprite && !imgEl.classList.contains('is-appearing')) {
            _triggerHeroMotionClass(imgEl, 'is-floating');
        }
        imgEl.style.filter = 'drop-shadow(0 0 30px var(--c1))';
        if (bgEl) bgEl.className = hasVisibleSprite ? 'hero-backdrop-wrap is-active' : 'hero-backdrop-wrap';
    } else if (state === 'caught' || state === 'missed') {
        if (detectHudEl) detectHudEl.classList.remove('is-visible');
        const cls = state === 'caught' ? 'is-caught is-appearing' : 'is-appearing';
        imgEl.style.filter = state === 'caught'
            ? 'drop-shadow(0 0 38px rgba(255, 60, 80, 0.9)) drop-shadow(0 0 18px rgba(255, 255, 255, 0.35))'
            : 'drop-shadow(0 0 34px #ff3344)';

        const notifyCatch = () => {
            if (state === 'caught' && notificationsEnabled && typeof Notification !== 'undefined' && Notification.permission === 'granted') {
                try {
                    new Notification('DARK ZEUS', {
                        body: cleanedTarget ? `Caught ${cleanedTarget}!` : `Catch attempt complete!`,
                        icon: imgEl.src || '/logo.png'
                    });
                } catch(e) { console.error(e); }
            }
        };

        if (cleanedTarget) {
            const label = (state === 'caught' ? cleanedTarget : `LEARNED ${cleanedTarget}`).toUpperCase();
            const targetBgCls = state === 'caught' ? 'hero-backdrop-wrap is-active is-caught' : 'hero-backdrop-wrap is-active';
            _applyShowdownSprite(imgEl, cleanedTarget, cls, {
                nameEl,
                displayLabel: label,
                bgEl,
                bgClass: targetBgCls,
                onRevealed: () => {
                    persistHeroState(state);
                    notifyCatch();
                }
            });
            return;
        } else {
            _triggerHeroMotionClass(imgEl, cls);
            const hasPokemonNow = imgEl.style.display !== 'none' && Boolean(imgEl.getAttribute('src'));
            if (bgEl) {
                bgEl.className = hasPokemonNow
                    ? (state === 'caught' ? 'hero-backdrop-wrap is-active is-caught' : 'hero-backdrop-wrap is-active')
                    : 'hero-backdrop-wrap';
            }
            notifyCatch();
        }
    } else if (state === 'reset') {
        if (detectHudEl) detectHudEl.classList.remove('is-visible');
        imgEl.onload = null;
        imgEl.onerror = null;
        imgEl.removeAttribute('src');
        imgEl.style.display = 'none';
        imgEl.style.opacity = '';
        imgEl.className = '';
        imgEl.style.filter = 'none';
        if (bgEl) bgEl.className = 'hero-backdrop-wrap';
        if (nameEl) {
            nameEl.textContent = '';
            nameEl.style.display = 'none';
            nameEl.classList.remove('is-revealing');
        }
        localStorage.removeItem('hero_pokemon_state');
        return;
    }

    persistHeroState(state);
}

function restoreHeroPokemonPreview() {
    try {
        const stored = localStorage.getItem('hero_pokemon_state');
        if (!stored) return;
        const data = JSON.parse(stored);
        const ageMs = Date.now() - Number(data.ts || 0);
        const isPersistentOutcome = data.state === 'caught' || data.state === 'missed';
        if (!data.ts || ageMs < 0 || data.state === 'reset' || (!isPersistentOutcome && ageMs > 15000)) {
            localStorage.removeItem('hero_pokemon_state');
            return;
        }
        const imgEl = document.getElementById('hero-detected-img');
        const nameEl = document.getElementById('hero-detected-name');
        const bgEl = document.getElementById('hero-pokemon-bg');
        const detectHudEl = document.getElementById('hero-detecting-hud');
        if (data.state === 'detected') {
            if (detectHudEl) detectHudEl.classList.add('is-visible');
            if (bgEl) bgEl.className = 'hero-backdrop-wrap';
            setStepperStage('detected', 'Attempting Catch...');
            if (heroResetTimer) clearTimeout(heroResetTimer);
            heroResetTimer = setTimeout(() => {
                handleEngineState('reset');
                heroResetTimer = null;
            }, Math.max(1000, 15000 - ageMs));
            return;
        }
        if (detectHudEl) detectHudEl.classList.remove('is-visible');
        if (imgEl && data.src) {
            imgEl.style.opacity = '';
            imgEl.src = data.src;
            imgEl.style.display = 'block';
            imgEl.className = data.state === 'caught' ? 'is-caught is-floating' : 'is-floating';
            if (data.filter) imgEl.style.filter = data.filter;
        }
        if (nameEl && data.name) {
            nameEl.textContent = data.name;
            nameEl.style.display = 'block';
        }
        if (bgEl) bgEl.className = data.state === 'caught' ? 'hero-backdrop-wrap is-active is-caught' : 'hero-backdrop-wrap is-active';
        if (!isPersistentOutcome) {
            if (heroResetTimer) clearTimeout(heroResetTimer);
            heroResetTimer = setTimeout(() => {
                handleEngineState('reset');
                heroResetTimer = null;
            }, Math.max(1000, 15000 - ageMs));
        }
    } catch(e) {
        try { localStorage.removeItem('hero_pokemon_state'); } catch(_) {}
    }
}

document.addEventListener('DOMContentLoaded', restoreHeroPokemonPreview);


function renderConfigToInputs() {
    const active = document.activeElement;
    if (active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA')) {
        return; // Prevent focus reset and typing glitches
    }

    const setVal = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.value = val || '';
    };

    setVal('huggingface_token', localConfig.huggingface_token);
    setVal('huggingface_model', localConfig.huggingface_model);
    setVal('prefix', localConfig.prefix || '.');
    setVal('spam_channel_id', localConfig.spam_channel_id);
    setVal('spam_custom_message', localConfig.spam_custom_message);
    setVal('spam_count', localConfig.spam_count || '0');
    setVal('spam_delay', localConfig.spam_delay || '45.0');

    const pEl = document.getElementById('metric-pokecoins');
    if (pEl && localConfig.pokecoins_balance !== undefined) {
        pEl.textContent = parseInt(localConfig.pokecoins_balance || 0).toLocaleString();
    }
    
    let listenerRaw = localConfig.listener_id || 'self';
    let listenerIds = listenerRaw.split(',').map(s => s.trim()).filter(s => s);
    selfListenEnabled = listenerIds.includes('self');
    const restrictSwitch = document.getElementById('restrictSwitch');
    if (restrictSwitch) restrictSwitch.className = 'toggle-switch' + (selfListenEnabled ? ' active' : '');
    
    let otherIds = listenerIds.filter(s => s !== 'self');
    setVal('listener_id', otherIds.join(', '));
    loadUserProfiles();
    
    notificationsEnabled = localConfig.notifications_enabled === 'true';
    const notifySwitch = document.getElementById('notifySwitch');
    if (notifySwitch) notifySwitch.className = 'toggle-switch' + (notificationsEnabled ? ' active' : '');

    const spamActive = localConfig.spam_enabled === 'true';
    const spamSwitch = document.getElementById('spamSwitch');
    if (spamSwitch) spamSwitch.className = 'toggle-switch' + (spamActive ? ' active' : '');

    const spamInfActive = localConfig.spam_infinity === 'true';
    const spamInfSwitch = document.getElementById('spamInfinitySwitch');
    if (spamInfSwitch) spamInfSwitch.className = 'toggle-switch' + (spamInfActive ? ' active' : '');

    const catchActive = localConfig.catch_enabled !== 'false';
    const catchSwitch = document.getElementById('catchSwitch');
    if (catchSwitch) catchSwitch.className = 'toggle-switch' + (catchActive ? ' active' : '');

    const imgCatchActive = localConfig.image_catch_enabled !== 'false';
    const imgCatchSwitch = document.getElementById('imageCatchSwitch');
    if (imgCatchSwitch) imgCatchSwitch.className = 'toggle-switch' + (imgCatchActive ? ' active' : '');

    const hfModelStat = document.getElementById('stat-hf-model');
    if (hfModelStat) {
        hfModelStat.textContent = 'Model: ' + (localConfig.huggingface_model ? localConfig.huggingface_model.split('/').pop() : 'Pokemon-classifier-gen9-1025');
    }
}

function toggleSpammer() {
    const isSpam = localConfig.spam_enabled === 'true';
    localConfig.spam_enabled = isSpam ? 'false' : 'true';
    const switchEl = document.getElementById('spamSwitch');
    if (switchEl) switchEl.className = 'toggle-switch' + (localConfig.spam_enabled === 'true' ? ' active' : '');
    playSound(localConfig.spam_enabled === 'true' ? 'toggle-on' : 'toggle-off');
    pushConfig();
}

function toggleSpamInfinity() {
    const isInf = localConfig.spam_infinity === 'true';
    localConfig.spam_infinity = isInf ? 'false' : 'true';
    const switchEl = document.getElementById('spamInfinitySwitch');
    if (switchEl) switchEl.className = 'toggle-switch' + (localConfig.spam_infinity === 'true' ? ' active' : '');
    playSound(localConfig.spam_infinity === 'true' ? 'toggle-on' : 'toggle-off');
    pushConfig();
}

function toggleCatcher() {
    const isCatch = localConfig.catch_enabled !== 'false';
    localConfig.catch_enabled = isCatch ? 'false' : 'true';
    const switchEl = document.getElementById('catchSwitch');
    if (switchEl) switchEl.className = 'toggle-switch' + (localConfig.catch_enabled === 'true' ? ' active' : '');
    playSound(localConfig.catch_enabled === 'true' ? 'toggle-on' : 'toggle-off');
    pushConfig();
}

function toggleImageCatcher() {
    const isImgCatch = localConfig.image_catch_enabled !== 'false';
    localConfig.image_catch_enabled = isImgCatch ? 'false' : 'true';
    const switchEl = document.getElementById('imageCatchSwitch');
    if (switchEl) switchEl.className = 'toggle-switch' + (localConfig.image_catch_enabled === 'true' ? ' active' : '');
    playSound(localConfig.image_catch_enabled === 'true' ? 'toggle-on' : 'toggle-off');
    pushConfig();
}

function _classifyLogEntry(msgText) {
    const up = String(msgText || '').toUpperCase();
    if (up.includes('ERROR') || up.includes('FAIL') || up.includes('CRASH') || up.includes('EXCEPTION') || up.includes('TRACEBACK')) {
        return { cat: 'error', label: 'ERR', cls: 'tag-error' };
    }
    if (up.includes('SUPABASE')) {
        return { cat: 'supabase', label: 'DB', cls: 'tag-supabase' };
    }
    if (up.includes('[SPAWNER]')) {
        return { cat: 'spawner', label: 'SPAWN', cls: 'tag-spawner' };
    }
    if (up.includes('CMD:') || up.includes('[ZEUS COMMANDS]')) {
        return { cat: 'cmd', label: 'CMD', cls: 'tag-cmd' };
    }
    if (up.includes('CAUGHT') || up.includes('FLED') || up.includes('METRICS LOG') || up.includes('CATCH SENT') || up.includes('POKECOINS')) {
        return { cat: 'catch', label: 'CATCH', cls: 'tag-catch' };
    }
    if (up.includes('[AI]') || up.includes('HINT') || up.includes('PYTORCH') || up.includes('ONNX') || up.includes('MEMORY') || up.includes('AUTO-LEARN') || up.includes('SPAWN DETECTED')) {
        return { cat: 'ai', label: 'AI', cls: 'tag-ai' };
    }
    return { cat: 'sys', label: 'SYS', cls: '' };
}

function _escapeHtml(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

function _logMatchesFilter(log) {
    const msgText = String(log.msg || '');
    const meta = _classifyLogEntry(msgText);
    if (logActiveFilter !== 'all' && meta.cat !== logActiveFilter) return false;
    const searchEl = document.getElementById('log-search');
    const q = searchEl ? searchEl.value.trim().toLowerCase() : '';
    if (q && !msgText.toLowerCase().includes(q) && !String(log.time || '').toLowerCase().includes(q)) {
        return false;
    }
    return true;
}

function _createLogRowEl(log) {
    const meta = _classifyLogEntry(log.msg);
    const row = document.createElement('div');
    row.className = 'feed-row';
    row.innerHTML = `<span class="feed-time">[${_escapeHtml(log.time)}]</span><span class="feed-tag ${meta.cls}">${meta.label}</span><span class="feed-msg">${_escapeHtml(log.msg)}</span>`;
    return row;
}

function renderLogsFeed() {
    const feed = document.getElementById('log-feed');
    if (!feed) return;
    const filtered = logEntriesCache.filter(_logMatchesFilter);
    feed.innerHTML = '';
    filtered.forEach(item => feed.appendChild(_createLogRowEl(item)));
    const cntEl = document.getElementById('log-count');
    if (cntEl) cntEl.textContent = `${filtered.length} LINES`;
    if (logAutoScroll) feed.scrollTop = feed.scrollHeight;
}

function setLogFilter(filterName, btnEl) {
    logActiveFilter = filterName || 'all';
    document.querySelectorAll('.log-filter-bar .log-filter-btn').forEach(b => b.classList.remove('active'));
    if (btnEl) btnEl.classList.add('active');
    renderLogsFeed();
}

function filterLogsView() {
    renderLogsFeed();
}

function toggleLogAutoScroll() {
    logAutoScroll = !logAutoScroll;
    const btn = document.getElementById('log-autoscroll-btn');
    if (btn) {
        btn.textContent = logAutoScroll ? 'AUTO-SCROLL: ON' : 'AUTO-SCROLL: OFF';
        btn.classList.toggle('active', logAutoScroll);
    }
    if (logAutoScroll) renderLogsFeed();
}

async function clearLogsView() {
    logEntriesCache = [];
    renderLogsFeed();
    try {
        await fetch('/api/logs/clear', { method: 'POST' });
    } catch (e) {}
}

function appendSystemLog(log, skipStepper = false) {
    if (!log) return;
    if (!skipStepper) {
        logEntriesCache.push(log);
        if (logEntriesCache.length > 1000) logEntriesCache.shift();
    }
    const feed = document.getElementById('log-feed');
    if (feed && _logMatchesFilter(log)) {
        feed.appendChild(_createLogRowEl(log));
        const cntEl = document.getElementById('log-count');
        if (cntEl) cntEl.textContent = `${feed.children.length} LINES`;
        if (logAutoScroll) feed.scrollTop = feed.scrollHeight;
    }

    if (skipStepper) return;

    const msgText = String(log.msg || '');
    if (msgText.includes("Spawn detected")) {
        if (heroResetTimer) {
            clearTimeout(heroResetTimer);
            heroResetTimer = null;
        }
        setStepperStage('detected', 'Attempting Catch...');
    } else if (msgText.includes("Identified candidates:") || msgText.includes("Identified:")) {
        let label = 'POKÉMON';
        if (msgText.includes("Identified candidates:")) {
            const raw = msgText.split("Identified candidates:")[1].split(".")[0].replace(/[\[\]'"]/g, '').trim();
            if (raw) label = raw.split(",")[0].trim().toUpperCase();
        } else {
            label = msgText.split("Identified:")[1].split("(")[0].trim().toUpperCase();
        }
        setStepperStage('identified', `${label} — DISPATCHING CATCH`);
    } else if (msgText.includes("CATCH sent") || msgText.includes("[HINT SENT]")) {
        setStepperStage('catch_sent', 'Command Transmitted — Awaiting Confirmation...');
    } else if (msgText.includes("[HINT RECEIVED]") || msgText.includes("Hint received:")) {
        setStepperStage('detected', 'Processing Pokétwo Hint...');
    } else if (msgText.includes("[HINT SOLVER] Selected candidate:") || msgText.includes("Solved hint as:")) {
        const raw = msgText.includes("Selected candidate:")
            ? msgText.split("Selected candidate:")[1].split(".")[0].trim()
            : msgText.split("Solved hint as:")[1].split(".")[0].trim();
        setStepperStage('identified', `${raw.toUpperCase()} (HINT) — DISPATCHING CATCH`);
    }
}

function handleNewCaptureLog(log) {
    if (!log) return;
    const exists = structuredCatches.some(
        s => s.time === log.time && s.name === log.name && s.status === log.status && s.details === log.details
    );
    if (!exists) {
        structuredCatches.unshift(log);
        if (structuredCatches.length > 1000) structuredCatches.pop();
        localStorage.setItem('structuredCatches', JSON.stringify(structuredCatches));
    }
    if (document.getElementById('catchesGallery')) {
        renderCatchesGallery();
    }
    updateAcquisitionsMetrics();

    const detailLabel = `${(log.name || 'Pokemon').toUpperCase()} (${(log.rarity || 'COMMON').toUpperCase()}) — ${log.status === 'success' ? 'SUCCESSFULLY SECURED' : 'MISSED / LEARNED'}`;
    if (log.status === 'success') {
        handleEngineState('caught', log.name);
        setStepperStage('caught', detailLabel);
    } else {
        handleEngineState('missed', log.name);
        setStepperStage('missed', detailLabel);
    }

    playSound(log.status === 'success' ? 'success' : 'fail');
    showToast(log.status === 'success' ? 'SECURED' : 'FAILED', `${log.name} (${log.rarity})`, log.time || '');

    if (notificationsEnabled && log.status === 'success' && typeof Notification !== 'undefined' && Notification.permission === 'granted') {
        try {
            const r = (log.rarity || '').toLowerCase();
            if (r === 'rare' || r === 'legendary' || r === 'shiny') {
                new Notification('DARK ZEUS', {
                    body: `Successfully caught ${log.name} (${log.rarity})`,
                    icon: log.image_url || '/logo.png'
                });
            }
        } catch (e) {}
    }
}

function renderCatchesGallery() {
    const container = document.getElementById('catchesGallery');
    if (!container) return;

    const searchInput = document.getElementById('searchPokemon');
    const filterSelect = document.getElementById('filterPokemon');

    const search = searchInput ? searchInput.value.toLowerCase() : '';
    const filter = filterSelect ? filterSelect.value : 'all';

    container.innerHTML = '';

    // structuredCatches is maintained newest-first (matching web_server.py STRUCTURED_LOGS)
    let list = [...structuredCatches];
    if (filter === 'success') {
        list = list.filter(c => c.status === 'success');
    } else if (filter === 'failed') {
        list = list.filter(c => c.status === 'failed');
    }

    if (search) {
        list = list.filter(c => (c.name || '').toLowerCase().includes(search));
    }

    list.forEach(c => {
        const card = document.createElement('div');
        card.className = 'history-card';
        const rarityText = c.rarity || 'COMMON';
        const rarityColor = rarityText.toLowerCase() === 'common' ? 'rgba(255,255,255,0.4)' : 'var(--c1)';

        const { displayName, sources } = getPokemonSpriteCandidates(c.name, c.image_url);
        const initials = (displayName || 'PK').split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase();

        card.innerHTML = `
            <div class="date-badge">${_escapeHtml((c.time || '').split(' ')[0])}</div>
            <div class="rarity-badge" style="color: ${rarityColor}; border: 1px solid ${rarityColor};">${_escapeHtml(rarityText)}</div>
            <div class="card-img-wrap">
                ${sources.length > 0 ? `<img alt="${_escapeHtml(displayName)}">` : `<div class="no-sprite-badge">${_escapeHtml(initials)}</div>`}
            </div>
            <h3>${_escapeHtml(displayName)}</h3>
            <p>Level ${_escapeHtml(c.details || '?')}</p>
        `;
        const wrap = card.querySelector('.card-img-wrap');
        const img = card.querySelector('.card-img-wrap img');
        if (img && sources.length > 0) {
            _applyImgWithFallback(img, sources, () => {
                if (wrap) {
                    wrap.innerHTML = `<div class="no-sprite-badge">${_escapeHtml(initials)}</div>`;
                }
            });
        }
        container.appendChild(card);
    });

    if (list.length === 0) {
        container.innerHTML = `<div style="grid-column: 1/-1; color:rgba(255,255,255,0.4); font-style:italic; padding:2rem; text-align:center;">No records found in Pokédex database</div>`;
    }

    bindCursorListeners();
}

function updateAcquisitionsMetrics() {
    const sEl = document.getElementById('metric-success');
    const fEl = document.getElementById('metric-failed');
    const rEl = document.getElementById('metric-ratio');
    const rareEl = document.getElementById('metric-rare');
    const heroRareCount = document.getElementById('hero-rare-count');
    const heroRareContainer = document.getElementById('hero-rare-caught-container');

    const successes = structuredCatches.filter(c => c.status === 'success').length;
    const fails = structuredCatches.filter(c => c.status === 'failed').length;
    const total = successes + fails;
    const ratio = total > 0 ? Math.round((successes / total) * 100) : 0;

    const rareCount = structuredCatches.filter(c => c.status === 'success' && c.rarity && (
        c.rarity.toLowerCase().includes('rare') ||
        c.rarity.toLowerCase().includes('shiny') ||
        c.rarity.toLowerCase().includes('legendary') ||
        c.rarity.toLowerCase().includes('mythical')
    )).length;

    if (sEl) sEl.textContent = successes;
    if (fEl) fEl.textContent = fails;
    if (rEl) rEl.textContent = ratio + '%';
    if (rareEl) rareEl.textContent = rareCount;
    if (heroRareCount) heroRareCount.textContent = rareCount;
    if (heroRareContainer) heroRareContainer.style.display = rareCount > 0 ? 'block' : 'none';
}

async function clickDiscordButton() {
    playSound('click');
    const channel_id = (document.getElementById('react-channel') || {}).value?.trim() || '';
    const message_id = (document.getElementById('react-msgid') || {}).value?.trim() || '';
    const button_label = (document.getElementById('react-label') || {}).value?.trim() || '';
    if (!channel_id || !message_id) {
        showToast('ERROR', 'Channel ID and Message ID are required.');
        return;
    }
    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: 'click_button', channel_id, message_id, button_label }));
        return;
    }
    try {
        const r = await fetch('/api/interact/click', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ channel_id, message_id, button_label })
        });
        const d = await r.json();
        showToast(d.success ? 'ACTION OK' : 'ACTION FAILED', d.success ? 'Button clicked' : (d.error || 'Failed'));
    } catch (e) {
        showToast('ERROR', String(e));
    }
}

async function reactDiscordMessage() {
    playSound('click');
    const channel_id = (document.getElementById('react-chan') || {}).value?.trim() || '';
    const message_id = (document.getElementById('react-message') || {}).value?.trim() || '';
    const emoji = (document.getElementById('react-emoji') || {}).value?.trim() || '';
    if (!channel_id || !message_id || !emoji) {
        showToast('ERROR', 'Channel ID, Message ID, and Emoji are required.');
        return;
    }
    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: 'react', channel_id, message_id, emoji }));
        return;
    }
    try {
        const r = await fetch('/api/interact/react', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ channel_id, message_id, emoji })
        });
        const d = await r.json();
        showToast(d.success ? 'ACTION OK' : 'ACTION FAILED', d.success ? 'Reaction added' : (d.error || 'Failed'));
    } catch (e) {
        showToast('ERROR', String(e));
    }
}

function testAddStructuredLog() {
    const ws = socket;
    if (ws && ws.readyState === WebSocket.OPEN) {
        // Just for local testing if needed
    }
}

function clearHistory() {
    if (confirm("Are you sure you want to clear the entire catch history?")) {
        const ws = socket;
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: 'clear_history' }));
        }
    }
}

async function pushConfig(deltaOverride = null) {
    // Use WebSocket if available, otherwise fall back to HTTP.
    // Send explicit deltas whenever possible so client edits never overwrite server-managed counters.
    const SERVER_MANAGED_KEYS = new Set([
        'pokecoins_balance',
        'spam_sent_count',
        'last_balance_check',
        'spam_paused_until',
        'render_ai_wait_sec',
        'render_ai_last_sec'
    ]);
    let payload;
    if (deltaOverride && typeof deltaOverride === 'object') {
        payload = { ...deltaOverride };
    } else {
        payload = {};
        Object.keys(localConfig || {}).forEach(k => {
            if (!SERVER_MANAGED_KEYS.has(k)) {
                payload[k] = localConfig[k];
            }
        });
    }
    if (Object.keys(payload).length === 0) return;

    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: 'update_config', data: payload }));
        return;
    }
    try {
        await fetch('/api/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
    } catch (e) {
        console.error("HTTP pushConfig error:", e);
    }
}

async function saveCredentialsSettings() {
    playSound('click');
    const getVal = (id) => {
        const el = document.getElementById(id);
        return el ? el.value.trim() : null;
    };

    const delta = {};
    const hfToken = getVal('huggingface_token');
    const hfModel = getVal('huggingface_model');
    const prefix = getVal('prefix');

    if (hfToken !== null) {
        localConfig.huggingface_token = hfToken;
        delta.huggingface_token = hfToken;
    }
    if (hfModel !== null) {
        localConfig.huggingface_model = hfModel;
        delta.huggingface_model = hfModel;
    }
    if (prefix !== null) {
        localConfig.prefix = prefix || '.';
        delta.prefix = localConfig.prefix;
    }

    const spamChannel = getVal('spam_channel_id');
    const spamCustom = getVal('spam_custom_message');
    const spamCount = getVal('spam_count');
    const spamDelay = getVal('spam_delay');

    if (spamChannel !== null) {
        localConfig.spam_channel_id = spamChannel;
        delta.spam_channel_id = spamChannel;
    }
    if (spamCustom !== null) {
        localConfig.spam_custom_message = spamCustom;
        delta.spam_custom_message = spamCustom;
    }
    if (spamCount !== null) {
        localConfig.spam_count = spamCount;
        delta.spam_count = spamCount;
    }
    if (spamDelay !== null) {
        localConfig.spam_delay = spamDelay;
        delta.spam_delay = spamDelay;
    }

    await pushConfig(delta);
    showToast('CREDENTIALS', 'Settings synchronized successfully.');
}

function toggleNotifications() {
    if (Notification.permission === 'granted') {
        notificationsEnabled = !notificationsEnabled;
        updateNotifyToggle();
    } else {
        requestNotif().then(() => {
            updateNotifyToggle();
        });
    }
}

function updateNotifyToggle() {
    localConfig.notifications_enabled = notificationsEnabled ? 'true' : 'false';
    const switchEl = document.getElementById('notifySwitch');
    if (switchEl) switchEl.className = 'toggle-switch' + (notificationsEnabled ? ' active' : '');
    playSound(notificationsEnabled ? 'toggle-on' : 'toggle-off');
    pushConfig({ notifications_enabled: localConfig.notifications_enabled });
}

let selfListenEnabled = false;

function toggleRestrictSelf() {
    selfListenEnabled = !selfListenEnabled;
    const switchEl = document.getElementById('restrictSwitch');
    if (switchEl) switchEl.className = 'toggle-switch' + (selfListenEnabled ? ' active' : '');
    playSound(selfListenEnabled ? 'toggle-on' : 'toggle-off');
    
    const input = document.getElementById('listener_id');
    let ids = input ? input.value.trim().split(',').map(s => s.trim()).filter(s => s && s !== 'self') : [];
    
    let configIds = [...ids];
    if (selfListenEnabled) configIds.unshift('self');
    
    localConfig.listener_id = configIds.join(',');
    pushConfig({ listener_id: localConfig.listener_id });
}

async function loadUserProfiles(saveToConfig = false) {
    const input = document.getElementById('listener_id');
    const container = document.getElementById('user-profiles-container');
    if (!input || !container) return;
    
    let rawStr = input.value.trim();
    let ids = rawStr.split(',').map(s => s.trim()).filter(s => s && s !== 'self');
    
    // Only save config when user explicitly edited the field (not on render)
    if (saveToConfig) {
        let configIds = [...ids];
        if (selfListenEnabled) configIds.unshift('self');
        localConfig.listener_id = configIds.join(',');
        pushConfig({ listener_id: localConfig.listener_id });
    }
    
    if (ids.length === 0) {
        container.innerHTML = '';
        return;
    }
    
    container.innerHTML = '<div style="font-size:12px; color:var(--c1);">Loading...</div>';
    
    let html = '';
    for (let uid of ids) {
        try {
            const r = await fetch(`/api/discord/user?id=${uid}`);
            if (r.ok) {
                const data = await r.json();
                if (data.id) {
                    const avatarUrl = getDiscordAvatarUrl(data);
                    html += `<div style="display:flex; align-items:center; gap:5px; background:rgba(255,255,255,0.1); padding:5px 10px; border-radius:4px;"><img src="${avatarUrl}" onerror="this.src='/logo.png'" style="width:24px; height:24px; border-radius:50%;"> <span style="font-size:12px;">${data.global_name || data.username}</span></div>`;
                } else {
                    html += `<div style="display:flex; align-items:center; gap:5px; background:rgba(255,255,255,0.1); padding:5px 10px; border-radius:4px;"><span style="font-size:12px; color:#ff3333;">Invalid ID: ${uid}</span></div>`;
                }
            }
        } catch (e) {
            html += `<div style="font-size:12px;">Error: ${uid}</div>`;
        }
    }
    container.innerHTML = html;
}

let loadedGuilds = [];
let checkedGuilds = [];
let checkedChannels = [];
let activeTargetInput = '';
let activeTargetContainer = '';
let activeTargetToken = '';
let guildChannelNamesCache = {};

function getDiscordGuildIconHtml(g) {
    if (g && g.icon) {
        const ext = String(g.icon).startsWith('a_') ? 'gif' : 'png';
        const iconUrl = `https://cdn.discordapp.com/icons/${g.id}/${g.icon}.${ext}?size=128`;
        const initials = _guildInitials(g.name);
        return `<img class="guild-pfp-img" src="${iconUrl}" alt="${_escapeHtml(g.name)}" onerror="this.outerHTML='<span class=&quot;guild-pfp-monogram&quot;>${initials}</span>'">`;
    }
    return `<span class="guild-pfp-monogram">${_guildInitials(g ? g.name : '?')}</span>`;
}

function _guildInitials(name) {
    const words = String(name || 'SV').trim().split(/\s+/).filter(Boolean);
    if (words.length >= 2) {
        return _escapeHtml((words[0][0] + words[1][0]).toUpperCase());
    }
    return _escapeHtml((words[0] || 'SV').slice(0, 2).toUpperCase());
}

async function loadDiscordServers(inputId, containerId, token = '') {
    activeTargetInput = inputId;
    activeTargetContainer = containerId;
    activeTargetToken = token;
    
    const container = document.getElementById(containerId);
    if (!container) return;
    
    container.style.display = 'flex';
    container.innerHTML = '<div style="font-size:12px; color:var(--c2); padding:8px;">Syncing live servers from Discord...</div>';
    
    try {
        let url = '/api/discord/guilds';
        if (token) url += '?token=' + encodeURIComponent(token);
        
        const r = await fetch(url);
        if (r.ok) {
            const data = await r.json();
            if (Array.isArray(data)) {
                loadedGuilds = data;
                renderServersUI();
            } else {
                container.innerHTML = '<div style="font-size:12px; color:#ff4d5a; padding:8px;">Failed to load servers. Check Discord Token.</div>';
            }
        }
    } catch (e) {
        container.innerHTML = '<div style="font-size:12px; color:#ff4d5a; padding:8px;">Error fetching servers.</div>';
    }
}

function renderServersUI() {
    const container = document.getElementById(activeTargetContainer);
    if (!container) return;
    
    const inputEl = document.getElementById(activeTargetInput);
    const currentVal = (inputEl ? inputEl.value : '') || localConfig[activeTargetInput] || '';
    const currentList = currentVal.split(',').map(s => s.trim()).filter(s => s);
    checkedGuilds = [];
    checkedChannels = [];
    currentList.forEach(id => {
        if (loadedGuilds.find(g => g.id === id)) {
            checkedGuilds.push(id);
        } else {
            checkedChannels.push(id);
        }
    });

    if (loadedGuilds.length === 0) {
        container.innerHTML = '<div style="font-size:12px; color:rgba(255,255,255,0.65); padding:8px;">No servers returned for this account.</div>';
        return;
    }

    let html = `<div style="display:flex; justify-content:space-between; align-items:center; font-size:11px; color:rgba(255,255,255,0.62); padding:0 4px 4px;">
        <span>${loadedGuilds.length} Discord server(s) synced live</span>
        <span style="color:var(--c2); font-weight:700;">LIVE</span>
    </div>`;

    loadedGuilds.forEach(g => {
        const iconHtml = getDiscordGuildIconHtml(g);
        const isChecked = checkedGuilds.includes(g.id) ? 'checked' : '';
        
        html += `
            <div class="server-card">
                <div class="server-card-head">
                    <div class="server-identity">
                        ${iconHtml}
                        <span style="font-size:13px; font-weight:700; color:#f4f4f8; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${_escapeHtml(g.name)}</span>
                    </div>
                    <div class="server-controls">
                        <label for="guild_${g.id}" class="guild-toggle-pill">
                            <input type="checkbox" class="zeus-checkbox" id="guild_${g.id}" ${isChecked} onchange="toggleGuild('${g.id}')">
                            <span>All Channels</span>
                        </label>
                        <button type="button" class="btn btn-ghost-dark" style="padding:5px 11px; font-size:11px;" onclick="loadGuildChannels('${g.id}')">Channels ↴</button>
                    </div>
                </div>
                <div id="channels_${g.id}" class="channels-pill-grid"></div>
            </div>
        `;
    });
    
    container.innerHTML = html;
}

async function loadGuildChannels(guildId) {
    const cContainer = document.getElementById(`channels_${guildId}`);
    if (!cContainer) return;
    
    if (cContainer.style.display === 'flex') {
        cContainer.style.display = 'none';
        return;
    }
    
    cContainer.style.display = 'flex';
    if (cContainer.innerHTML !== '') return;
    
    cContainer.innerHTML = '<span style="font-size:12px; color:var(--c2);">Loading text channels...</span>';
    
    try {
        let url = `/api/discord/channels?guild_id=${guildId}`;
        if (activeTargetToken) url += '&token=' + encodeURIComponent(activeTargetToken);
        
        const r = await fetch(url);
        if (r.ok) {
            const data = await r.json();
            if (Array.isArray(data)) {
                let html = '';
                const textChans = data.filter(c => c.type === 0);
                if (textChans.length === 0) {
                    cContainer.innerHTML = '<span style="font-size:12px; color:rgba(255,255,255,0.5);">No text channels found.</span>';
                    return;
                }
                textChans.forEach(c => {
                    guildChannelNamesCache[c.id] = c.name;
                    const isChecked = checkedChannels.includes(c.id);
                    html += `
                        <label for="chan_${c.id}" class="channel-chip ${isChecked ? 'is-selected' : ''}" id="chip_${c.id}">
                            <input type="checkbox" class="zeus-checkbox" id="chan_${c.id}" ${isChecked ? 'checked' : ''} onchange="toggleChannel('${c.id}')">
                            <span>#${_escapeHtml(c.name)}</span>
                        </label>
                    `;
                });
                cContainer.innerHTML = html;
            }
        }
    } catch (e) {
        cContainer.innerHTML = '<span style="font-size:12px; color:#ff4d5a;">Failed loading channels</span>';
    }
}

function toggleGuild(guildId) {
    const cb = document.getElementById(`guild_${guildId}`);
    if (cb.checked) {
        if (!checkedGuilds.includes(guildId)) checkedGuilds.push(guildId);
    } else {
        checkedGuilds = checkedGuilds.filter(id => id !== guildId);
    }
    saveChannelsToConfig();
}

function toggleChannel(channelId) {
    const cb = document.getElementById(`chan_${channelId}`);
    const chip = document.getElementById(`chip_${channelId}`);
    if (cb.checked) {
        if (!checkedChannels.includes(channelId)) checkedChannels.push(channelId);
        if (chip) chip.classList.add('is-selected');
    } else {
        checkedChannels = checkedChannels.filter(id => id !== channelId);
        if (chip) chip.classList.remove('is-selected');
    }
    saveChannelsToConfig();
}

function saveChannelsToConfig() {
    const combined = [...checkedGuilds, ...checkedChannels].join(',');
    const inputEl = document.getElementById(activeTargetInput);
    if (inputEl) inputEl.value = combined;
}


/* ══ DYNAMIC PROFILES LOGIC (UNLIMITED ACCOUNTS & CHANNELS) ══ */
function getAccountKeys(idx) {
    const n = parseInt(idx, 10) || 1;
    const suf = n === 1 ? '' : String(n);
    return {
        idx: n,
        tKey: 'token' + suf,
        cKey: 'pokemon_channel' + suf,
        aKey: 'afk_msg' + n,
        sKey: 'token_status' + suf,
    };
}

function getConfiguredAccountIndices(cfg) {
    const seen = new Set();
    const indices = [];
    Object.keys(cfg || {}).forEach(k => {
        if (!k.startsWith('token') || k.startsWith('token_status')) return;
        const val = String(cfg[k] || '').trim();
        if (!val) return;
        const suf = k.slice('token'.length);
        let n = 1;
        if (suf === '') {
            n = 1;
        } else if (/^\d+$/.test(suf)) {
            n = parseInt(suf, 10);
        } else {
            return;
        }
        if (!seen.has(n)) {
            seen.add(n);
            indices.push(n);
        }
    });
    indices.sort((a, b) => a - b);
    return indices;
}

async function renderDynamicProfiles(forceRender = false) {
    const container = document.getElementById('profiles-container');
    if (!container) return;

    if (container.querySelector('[id^="edit_token_"]')) {
        return;
    }

    const indices = getConfiguredAccountIndices(localConfig);
    const accounts = indices.map(idx => {
        const { tKey, cKey, aKey, sKey } = getAccountKeys(idx);
        return {
            idx,
            token: localConfig[tKey] || '',
            status: localConfig[sKey] || 'enabled',
            channels: localConfig[cKey] || '',
            afk: localConfig[aKey] || '',
        };
    });

    const profSig = JSON.stringify(accounts);
    if (!forceRender && container.dataset.renderedSig === profSig && container.querySelector('.profile-card')) {
        return;
    }
    container.dataset.renderedSig = profSig;

    let html = '';
    for (const acc of accounts) {
        const isActive = acc.status === 'enabled';
        let channelsHtml = '<span style="color:rgba(255,255,255,0.45); font-style:italic;">No channels selected</span>';
        if (acc.channels && acc.channels.trim() !== '') {
            const list = acc.channels.split(',').map(s => s.trim()).filter(s => s);
            channelsHtml = list.map(c => {
                const label = guildChannelNamesCache[c] ? `#${guildChannelNamesCache[c]} (${c})` : `#${c}`;
                return `<span class="profile-channel-chip">${_escapeHtml(label)}</span>`;
            }).join(' ');
        }

        html += `
        <div class="card profile-card" id="profile-card-${acc.idx}">
            <div class="card-num">ACC_${acc.idx}</div>
            <div class="card-icon">${acc.idx === 1 ? '◈' : '◎'}</div>
            <h3 style="color:var(--c2); font-family:'Bebas Neue', sans-serif; margin-bottom:14px;">Account ${acc.idx}</h3>
            
            <div id="prof-display-${acc.idx}" style="margin-bottom:16px; min-height:82px;">
                <div style="font-size:12px; color:rgba(255,255,255,0.62); font-family:'Space Grotesk', sans-serif;">Loading Discord Profile...</div>
            </div>

            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px; padding:12px 14px; background:rgba(255,255,255,0.04); border-radius:8px; border:1px solid rgba(255,255,255,0.1); font-family:'Space Grotesk', sans-serif;">
                <div>
                    <span style="font-size:11px; color:rgba(255,255,255,0.72); display:block; margin-bottom:2px; text-transform:uppercase; letter-spacing:1px;">Engine Status</span>
                    <span style="font-size:14px; font-weight:700; color:${isActive ? '#ffffff' : '#ff4d5a'};">${isActive ? 'RUNNING' : 'HOLD'}</span>
                </div>
                <div class="toggle-switch ${isActive ? 'active' : ''}" onclick="toggleAccountStatus(${acc.idx})">
                    <div class="toggle-thumb"></div>
                </div>
            </div>

            <div style="margin-bottom:16px;">
                <span style="font-size:11px; font-family:'Space Grotesk', sans-serif; color:rgba(255,255,255,0.75); display:block; margin-bottom:6px; text-transform:uppercase; letter-spacing:1px;">Target Channels (Catch &amp; Spam)</span>
                <div style="font-size:12px; background:rgba(5,5,9,0.85); padding:10px; border-radius:8px; border:1px solid rgba(255,255,255,0.1); min-height:44px; display:flex; flex-wrap:wrap; align-items:center;">
                    ${channelsHtml}
                </div>
            </div>

            <div style="display:flex; gap:12px; margin-top:auto;">
                <button type="button" class="btn btn-primary" style="flex:1; padding:10px 14px; font-size:12px;" onclick="showEditAccountForm(${acc.idx})">Edit Account</button>
                <button type="button" class="btn btn-ghost-dark" style="flex:1; padding:10px 14px; font-size:12px; border-color:rgba(229,9,20,0.45); color:#ff6b78;" onclick="deleteAccount(${acc.idx})">Delete</button>
            </div>
        </div>`;
    }

    let nextIdx = 1;
    while (indices.includes(nextIdx)) {
        nextIdx += 1;
    }
    html += `
    <div class="add-account-card" onclick="showEditAccountForm(${nextIdx}, true)">
        <div style="font-size:44px; color:var(--c2); margin-bottom:8px; line-height:1;">+</div>
        <h3 style="color:#fff; font-family:'Bebas Neue', sans-serif; font-size:24px; letter-spacing:0.08em;">Add Account ${nextIdx}</h3>
        <p style="font-size:12px; color:rgba(255,255,255,0.6); text-align:center; margin-top:6px;">Connect unlimited Discord accounts &amp; target servers</p>
    </div>`;

    container.innerHTML = html;

    for (const acc of accounts) {
        if (acc.token && acc.token.trim() !== '') {
            fetchAndInjectProfileData(acc.token, `prof-display-${acc.idx}`);
        }
    }
}

async function fetchAndInjectProfileData(token, containerId) {
    const container = document.getElementById(containerId);
    if (!container) return;
    try {
        const r = await fetch(`/api/discord/me?token=${encodeURIComponent(token)}`);
        if (r.ok) {
            const data = await r.json();
            if (data.id) {
                const avatarUrl = getDiscordAvatarUrl(data);
                const displayName = data.global_name || data.username;
                const handleLine = data.global_name && data.global_name !== data.username ? `@${data.username} • ` : '';
                if (containerId === 'prof-display-1') {
                    const navAvatar = document.getElementById('nav-user-avatar');
                    const navName = document.getElementById('nav-user-name');
                    if (navAvatar) navAvatar.src = avatarUrl;
                    if (navName) navName.textContent = displayName;
                    navbarProfileTokenLoaded = token;
                }
                container.innerHTML = `
                <div style="display:flex; align-items:center; gap:14px; background:rgba(20,20,28,0.92); padding:12px 14px; border-radius:10px; border:1px solid rgba(255,255,255,0.12);">
                    <div style="position:relative; flex-shrink:0;">
                        <img src="${avatarUrl}" style="width:56px; height:56px; border-radius:50%; border:2px solid var(--c1); box-shadow:0 0 14px rgba(229,9,20,0.45); object-fit:cover; display:block;" onerror="this.src='/logo.png'">
                        <div style="position:absolute; bottom:1px; right:1px; width:13px; height:13px; background:var(--c1); border-radius:50%; border:2px solid #0a0a0f; box-shadow:0 0 8px var(--c1);"></div>
                    </div>
                    <div style="min-width:0;">
                        <div style="font-family:'Bebas Neue', sans-serif; font-size:22px; letter-spacing:1px; color:#fff; line-height:1.1; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${_escapeHtml(displayName)}</div>
                        <div style="font-family:'Space Grotesk', sans-serif; font-size:12px; color:rgba(255,255,255,0.72); margin-top:4px;">${_escapeHtml(handleLine)}ID: <span style="color:var(--c2); font-family:monospace;">${_escapeHtml(data.id)}</span></div>
                    </div>
                </div>`;
            } else {
                container.innerHTML = '<div style="font-size:12px; color:#ff4d5a; font-family:\'Space Grotesk\', sans-serif;">Invalid Token</div>';
            }
        } else {
            container.innerHTML = '<div style="font-size:12px; color:#ff4d5a; font-family:\'Space Grotesk\', sans-serif;">Failed to load profile.</div>';
        }
    } catch (e) {
        container.innerHTML = `<div style="font-size:12px; color:#ff4d5a; font-family:'Space Grotesk', sans-serif;">Error loading profile</div>`;
    }
}

function showEditAccountForm(idx, isNew = false) {
    playSound('click');
    const container = document.getElementById('profiles-container');
    if (container) delete container.dataset.renderedSig;
    const { tKey, cKey, aKey } = getAccountKeys(idx);
    
    const currentToken = isNew ? '' : (localConfig[tKey] || '');
    const currentChannels = isNew ? '' : (localConfig[cKey] || '');
    const currentAfk = isNew ? '' : (localConfig[aKey] || '');

    const html = `
    <div class="edit-account-card">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:20px; border-bottom:1px solid rgba(255,255,255,0.08); padding-bottom:12px;">
            <div>
                <div style="font-size:11px; font-weight:700; letter-spacing:0.15em; color:rgba(255,255,255,0.45);">EDIT_${idx}</div>
                <h3 style="color:var(--c2); font-family:'Bebas Neue', sans-serif; font-size:28px; margin-top:2px;">${isNew ? 'Add' : 'Edit'} Account ${idx}</h3>
            </div>
            <button type="button" class="btn btn-ghost-dark" style="padding:7px 14px; font-size:11px;" onclick="renderDynamicProfiles(true)">← Back to Profiles</button>
        </div>

        <div class="edit-account-layout">
            <div class="edit-col-left">
                <div class="form-group">
                    <label style="display:block; font-family:'Space Grotesk'; font-size:12px; font-weight:700; margin-bottom:6px; color:rgba(255,255,255,0.88);">Discord Token</label>
                    <input type="text" id="edit_token_${idx}" value="${_escapeHtml(currentToken)}" placeholder="Paste Discord token here">
                </div>

                <div id="token_preview_${idx}" style="margin:12px 0 18px; min-height:0; transition:all 0.3s ease;"></div>

                <div class="form-group">
                    <label style="display:block; font-family:'Space Grotesk'; font-size:12px; font-weight:700; margin-bottom:6px; color:rgba(255,255,255,0.88);">AFK Auto-Reply Message</label>
                    <textarea id="edit_afk_${idx}" rows="3" style="width:100%; background:rgba(5,5,9,0.9); border:1px solid rgba(255,255,255,0.16); border-radius:8px; color:#fff; padding:12px 14px; font-family:'Space Grotesk'; font-size:13px; resize:none; outline:none; caret-color:var(--c1);" placeholder="Leave blank to rotate phrases from phrases.txt (or separate custom lines with |)">${_escapeHtml(currentAfk)}</textarea>
                </div>

                <div style="display:flex; gap:12px; margin-top:20px;">
                    <button type="button" class="btn btn-primary" style="flex:1;" onclick="saveAccountForm(${idx})">Save Account</button>
                    <button type="button" class="btn btn-ghost-dark" style="flex:1;" onclick="renderDynamicProfiles(true)">Cancel</button>
                </div>
            </div>

            <div class="edit-col-right">
                <div class="form-group">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
                        <label style="font-family:'Space Grotesk'; font-size:12px; font-weight:700; color:rgba(255,255,255,0.88);">Target Servers &amp; Channels</label>
                        <button type="button" class="btn btn-ghost-dark" style="padding:4px 10px; font-size:10px; border-color:rgba(229,9,20,0.45);" onclick="loadDiscordServersForEdit(${idx})">↻ Refresh Servers</button>
                    </div>
                    <input type="text" id="edit_channels_${idx}" value="${_escapeHtml(currentChannels)}" placeholder="Selected Channel IDs (comma separated)" style="margin-bottom:6px;">
                    <div style="font-family:'Space Grotesk'; font-size:11px; color:rgba(255,255,255,0.62); margin-bottom:8px;">Applies to catching, hints, status checks, and auto-spamming.</div>
                    <div id="edit_servers_container_${idx}" class="servers-picker-box"></div>
                </div>
            </div>
        </div>
    </div>`;

    container.innerHTML = html;

    const tokenInput = document.getElementById(`edit_token_${idx}`);
    let previewTimer = null;
    const doPreview = () => {
        clearTimeout(previewTimer);
        previewTimer = setTimeout(() => {
            const val = tokenInput.value.trim();
            if (val.length > 20) {
                fetchAndInjectProfileData(val, `token_preview_${idx}`);
                loadDiscordServersForEdit(idx);
                const { tKey: autoTKey } = getAccountKeys(idx);
                if (localConfig[autoTKey] !== val) {
                    localConfig[autoTKey] = val;
                    pushConfig({ [autoTKey]: val });
                }
            } else {
                const prev = document.getElementById(`token_preview_${idx}`);
                if (prev) prev.innerHTML = '';
            }
        }, 400);
    };
    tokenInput.addEventListener('input', doPreview);
    tokenInput.addEventListener('paste', () => setTimeout(doPreview, 50));

    if (currentToken && currentToken.trim().length > 20) {
        fetchAndInjectProfileData(currentToken, `token_preview_${idx}`);
        loadDiscordServersForEdit(idx);
    }
}


function loadDiscordServersForEdit(idx) {
    const tokenInput = document.getElementById(`edit_token_${idx}`);
    if (!tokenInput || !tokenInput.value.trim()) {
        showToast('ERROR', 'Please enter a token first.');
        return;
    }
    loadDiscordServers(`edit_channels_${idx}`, `edit_servers_container_${idx}`, tokenInput.value.trim());
}

async function saveAccountForm(idx) {
    playSound('click');
    const { tKey, cKey, aKey, sKey } = getAccountKeys(idx);

    const tokenVal = document.getElementById(`edit_token_${idx}`).value.trim();
    const channelsVal = document.getElementById(`edit_channels_${idx}`).value.trim();
    const afkVal = document.getElementById(`edit_afk_${idx}`).value;

    if (!tokenVal) {
        showToast('ERROR', 'Token cannot be empty.');
        return;
    }

    const dupKey = Object.keys(localConfig).find(
        k => k.startsWith('token') && !k.startsWith('token_status') && k !== tKey && String(localConfig[k] || '').trim() === tokenVal
    );
    if (dupKey) {
        showToast('ERROR', 'This token is already added to another account.');
        return;
    }

    localConfig[tKey] = tokenVal;
    localConfig[cKey] = channelsVal;
    localConfig[aKey] = afkVal;
    if (idx === 1) localConfig.spam_channel_id = channelsVal;

    if (!localConfig[sKey]) localConfig[sKey] = 'enabled';

    const delta = {
        [tKey]: tokenVal,
        [cKey]: channelsVal,
        [aKey]: afkVal,
        [sKey]: localConfig[sKey],
    };
    if (idx === 1) delta.spam_channel_id = channelsVal;

    await pushConfig(delta);
    showToast('SAVED', `Account ${idx} configuration saved.`);

    const container = document.getElementById('profiles-container');
    if (container) {
        delete container.dataset.renderedSig;
        container.innerHTML = '';
    }
    renderDynamicProfiles(true);
}

async function toggleAccountStatus(idx) {
    const { sKey } = getAccountKeys(idx);
    const current = localConfig[sKey] || 'enabled';
    localConfig[sKey] = current === 'enabled' ? 'disabled' : 'enabled';
    
    playSound(localConfig[sKey] === 'enabled' ? 'toggle-on' : 'toggle-off');
    await pushConfig({ [sKey]: localConfig[sKey] });
    renderDynamicProfiles(true);
}

async function deleteAccount(idx) {
    if (confirm(`Are you sure you want to delete Account ${idx}?`)) {
        playSound('fail');
        const { tKey, cKey, aKey, sKey } = getAccountKeys(idx);

        delete localConfig[tKey];
        delete localConfig[cKey];
        delete localConfig[aKey];
        delete localConfig[sKey];

        const payload = { _delete_keys: [tKey, cKey, aKey, sKey] };
        if (idx === 1) {
            localConfig.spam_channel_id = '';
            payload.spam_channel_id = '';
        }

        await pushConfig(payload);
        showToast('DELETED', `Account ${idx} removed.`);
        setTimeout(() => renderDynamicProfiles(true), 100);
    }
}


/* ══ UI LOGIC PORTED FROM ref.html ══ */

const BG_IMAGES = [
    'https://images.unsplash.com/photo-1518709268805-4e9042af9f23?w=1600',
    'https://images.unsplash.com/photo-1579547944212-c4f4961a8dd8?w=1600',
    'https://images.unsplash.com/photo-1558618666-fcd25c85cd64?w=1600',
    'https://images.unsplash.com/photo-1506905925346-21bda4d32df4?w=1600',
    'https://images.unsplash.com/photo-1531366936337-7c912a4589a7?w=1600'
];

const WM_FONTS = [
    "'Bebas Neue',sans-serif",
    "'Orbitron',sans-serif",
    "'Playfair Display',serif"
];
const WM_SIZES = ['12vw', '14vw', '18vw', '22vw', '10vw'];

// Dark Crimson Theme Colors ONLY
const COLORS = [
    ['#e50914', '#ff3b4e'],
    ['#cc0018', '#ff2a3c'],
    ['#b80012', '#ff4d5a']
];

const SEED = Math.floor(Math.random() * BG_IMAGES.length);
let bgIdx = SEED;
let colorIdx = Math.floor(Math.random() * COLORS.length);

function applyColors(i) {
    const [c1, c2] = COLORS[i % COLORS.length];
    document.documentElement.style.setProperty('--c1', c1);
    document.documentElement.style.setProperty('--c2', c2);
    const colorBleed = document.getElementById('colorBleed');
    if(colorBleed) {
        colorBleed.style.background = `radial-gradient(ellipse at 30% 70%, ${c1}44, transparent 60%), radial-gradient(ellipse at 70% 30%, ${c2}33, transparent 60%)`;
    }
}

function setWatermark() {
    const wm = document.getElementById('wm');
    if(!wm) return;
    const fi = Math.floor(Math.random() * WM_FONTS.length);
    const si = Math.floor(Math.random() * WM_SIZES.length);
    wm.style.fontFamily = WM_FONTS[fi];
    wm.style.fontSize = WM_SIZES[si];
}

function loadBg(idx) {
    const bgImg = document.getElementById('bg-img');
    if(!bgImg) return;
    const url = BG_IMAGES[idx % BG_IMAGES.length];
    const tmp = new Image();
    tmp.onload = () => {
        bgImg.classList.remove('fade-in');
        bgImg.classList.add('fade-out');
        setTimeout(() => {
            bgImg.src = url;
            bgImg.classList.remove('fade-out');
            bgImg.classList.add('fade-in');
        }, 600);
    };
    tmp.src = url;
}

// Global initialization
window.addEventListener('load', () => {
    
    // Wait for DOM to be fully populated by other scripts (like navigationbar.js)
    setTimeout(() => {
        // UI Init
        setWatermark();
        applyColors(0); // force pokemon colors first
        loadBg(bgIdx);
        
        setInterval(() => {
            bgIdx++; colorIdx++;
            applyColors(colorIdx);
            loadBg(bgIdx);
        }, 12000);
        setInterval(setWatermark, 8000);
        
        // Remove Loader
        const loader = document.getElementById('loader');
        if (loader) {
            setTimeout(() => {
                loader.classList.add('done');
            }, 1800);
        }

        // Custom Cursor (desktop hover/fine-pointer only; completely disabled on touch/mobile devices)
        const cur = document.getElementById('cursor');
        const ring = document.getElementById('cursor-ring');
        const isTouchDevice = () => (
            window.matchMedia('(hover: none), (pointer: coarse)').matches ||
            (('ontouchstart' in window || navigator.maxTouchPoints > 0) && window.innerWidth <= 1024)
        );
        const disableCustomCursor = () => {
            document.documentElement.classList.add('touch-device');
            if (cur) cur.style.display = 'none';
            if (ring) ring.style.display = 'none';
        };
        if (isTouchDevice()) {
            disableCustomCursor();
        } else if (cur && ring) {
            let mx = 0, my = 0, rx = 0, ry = 0;
            window.addEventListener('touchstart', disableCustomCursor, { passive: true, once: true });
            document.addEventListener('pointermove', e => {
                if (e.pointerType && e.pointerType !== 'mouse') {
                    disableCustomCursor();
                    return;
                }
                mx = e.clientX; my = e.clientY;
                cur.style.left = mx - 6 + 'px'; cur.style.top = my - 6 + 'px';
            });
            function animRing() {
                if (document.documentElement.classList.contains('touch-device')) return;
                rx += (mx - rx) * .12; ry += (my - ry) * .12;
                ring.style.left = rx - 18 + 'px'; ring.style.top = ry - 18 + 'px';
                requestAnimationFrame(animRing);
            }
            animRing();
            bindCursorListeners();
        }

        // Scroll Logic for Nav & Dots
        window.addEventListener('scroll', () => {
            const nav = document.getElementById('navbar');
            if(nav) nav.classList.toggle('scrolled', window.scrollY > 60);
            
            const pctEl = document.getElementById('scrollPct');
            if(pctEl) {
                const h = document.body.scrollHeight - window.innerHeight;
                const pct = Math.round(window.scrollY / Math.max(1, h) * 100);
                pctEl.textContent = String(pct).padStart(2, '0');
            }

            const dots = document.querySelectorAll('.slide-dot');
            if(dots.length > 0) {
                const sections = ['hero', 'work', 'services', 'contact'];
                sections.forEach((id, i) => {
                    const el = document.getElementById(id);
                    if (!el) return;
                    const r = el.getBoundingClientRect();
                    if(dots[i]) dots[i].classList.toggle('active', r.top <= window.innerHeight / 2 && r.bottom > window.innerHeight / 2);
                });
            }
        });

        // Marquee
        const mq = document.getElementById('mq');
        if (mq) {
            const MQ_ITEMS = ['DARK ZEUS', 'v4.0.0', 'RAYZIEN', 'AUTOCATCHER', '◈', 'SYSTEM SECURE', 'LIFETIME', '◈'];
            const fill = [...MQ_ITEMS, ...MQ_ITEMS, ...MQ_ITEMS, ...MQ_ITEMS];
            fill.forEach(txt => {
                const d = document.createElement('div');
                d.className = 'marquee-item';
                d.innerHTML = `<span class="dot"></span>${txt}`;
                mq.appendChild(d);
            });
        }

        // Frame by Frame Animation
        const frames = document.querySelectorAll('.fbf-frame');
        const fbfCtr = document.getElementById('fbfCounter');
        if(frames.length > 0 && fbfCtr) {
            let fi = 0;
            const FBF_FPS = 8;
            setInterval(() => {
                frames[fi].classList.remove('visible');
                fi = (fi + 1) % frames.length;
                frames[fi].classList.add('visible');
                fbfCtr.textContent = String(fi + 1).padStart(2, '0') + ' / ' + String(frames.length).padStart(2, '0');
            }, 1000 / FBF_FPS);
        }

        // Scroll Intersection Observer
        const obs = new IntersectionObserver(entries => {
            entries.forEach(e => {
                if (e.isIntersecting) {
                    e.target.style.animation = 'fadeSlideUp .7s ease both';
                    obs.unobserve(e.target);
                }
            });
        }, { threshold: .15 });
        document.querySelectorAll('.card,.section-h2,.section-label').forEach(el => obs.observe(el));

    }, 200); // slight delay to allow document structure to build

    try {
        const saved = localStorage.getItem('structuredCatches');
        if (saved) {
            structuredCatches = JSON.parse(saved);
            renderCatchesGallery();
            updateAcquisitionsMetrics();
            syncNotificationsFromCatches(structuredCatches);
        }
    } catch (e) {}

    // Initial HTTP sync + visibility/fallback refresh so Home metrics, Notifications, and History stay synced
    syncDashboardFromServer();
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) syncDashboardFromServer();
    });
    setInterval(() => {
        if (!socket || socket.readyState !== WebSocket.OPEN) {
            syncDashboardFromServer();
        }
    }, 30000);

    document.addEventListener('click', (e) => {
        const panel = document.getElementById('notif-history-panel');
        if (panel && panel.classList.contains('open') && !e.target.closest('.notif-wrap')) {
            toggleNotifHistory(false);
        }
    });
    setTimeout(renderNotifHistory, 250);

    connectWebSocket();

    // Attach dynamic form listeners if present
    document.querySelectorAll('input[type="text"], input[type="password"], select').forEach(input => {
        input.addEventListener('change', () => {
            const id = input.id;
            if (id && !id.startsWith('react') && id !== 'searchPokemon' && id !== 'filterPokemon' && !id.startsWith('edit_') && !input.closest('#profiles-container')) {
                localConfig[id] = input.value;
                pushConfig();
            }
        });
    });

    const searchInput = document.getElementById('searchPokemon');
    if (searchInput) searchInput.addEventListener('input', renderCatchesGallery);
    const filterSelect = document.getElementById('filterPokemon');
    if (filterSelect) filterSelect.addEventListener('change', renderCatchesGallery);
});

function bindCursorListeners() {
    const cur = document.getElementById('cursor');
    const ring = document.getElementById('cursor-ring');
    if (!cur || !ring) return;
    document.querySelectorAll('a,button,.card,input,select,.ham').forEach(el => {
        el.removeEventListener('mouseenter', _cursorEnter);
        el.removeEventListener('mouseleave', _cursorLeave);
        el.addEventListener('mouseenter', _cursorEnter);
        el.addEventListener('mouseleave', _cursorLeave);
    });
}
function _cursorEnter() {
    const cur = document.getElementById('cursor');
    const ring = document.getElementById('cursor-ring');
    if(cur) cur.style.transform = 'scale(3)'; 
    if(ring) ring.style.borderColor = 'var(--c1)';
}
function _cursorLeave() {
    const cur = document.getElementById('cursor');
    const ring = document.getElementById('cursor-ring');
    if(cur) cur.style.transform = 'scale(1)'; 
    if(ring) ring.style.borderColor = 'rgba(255,255,255,0.5)';
}

async function requestNotif() {
    if (!('Notification' in window)) {
        toggleNotifHistory();
        return;
    }
    if (Notification.permission === 'granted') {
        notificationsEnabled = true;
        toggleNotifHistory();
        return;
    }
    if (Notification.permission === 'denied') {
        toggleNotifHistory();
        showToast('SYSTEM', 'Browser notifications blocked; showing live history.');
        return;
    }
    const perm = await Notification.requestPermission();
    if (perm === 'granted') {
        notificationsEnabled = true;
        showToast('SYSTEM', 'Notifications enabled.');
        toggleNotifHistory(true);
    } else {
        toggleNotifHistory();
    }
}

// Make toggleMenu global since it is used in HTML onclick
window.toggleMenu = function() {
    const ham = document.getElementById('ham');
    const menuOverlay = document.getElementById('menu-overlay');
    if (!ham || !menuOverlay) return;
    
    const isOpen = ham.classList.contains('open');
    ham.classList.toggle('open', !isOpen);
    menuOverlay.classList.toggle('open', !isOpen);
    document.body.style.overflow = !isOpen ? 'hidden' : '';
}
window.closeMenu = function() {
    const ham = document.getElementById('ham');
    if(ham && ham.classList.contains('open')) {
        window.toggleMenu();
    }
}

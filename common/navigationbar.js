/**
 * DARK ZEUS v4.0.0
 * Developed by rayzien
 * Pokémon 3-Color Theme Header Navigation Component
 */

function renderNavigationBar() {
    const placeholder = document.getElementById('header-placeholder');
    if (!placeholder) return;

    placeholder.innerHTML = `
        <nav id="navbar">
            <a href="/pages/index.html" class="logo">DARK ZEUS</a>
            <ul class="nav-links">
                <li><a href="/pages/index.html" data-symbol="◈">Home</a></li>
                <li><a href="/pages/history.html" data-symbol="◉">Caught</a></li>
                <li><a href="/pages/settings.html" data-symbol="◫">Settings</a></li>
                <li><a href="/pages/profiles.html" data-symbol="◇">Profiles</a></li>
                <li><a href="/pages/about.html" data-symbol="◎">About</a></li>
            </ul>
            <div class="nav-right">
                <a href="/pages/profiles.html" id="nav-user-pill" class="nav-user-pill" title="Active Discord Account">
                    <img id="nav-user-avatar" src="/logo.png" alt="Avatar" onerror="this.src='/logo.png'">
                    <span id="nav-user-name">CONNECTING</span>
                </a>
                <div class="notif-wrap">
                    <button class="notif-btn" id="notif-bell-btn" onclick="requestNotif()" title="Notifications">
                        <img src="/assets/notif_pokeball.png" alt="Notifications" class="notif-pokeball-img" onerror="this.src='/logo.png'">
                        <div class="notif-dot" id="notif-dot"></div>
                    </button>
                    <div id="notif-history-panel" class="notif-history-panel" aria-hidden="true">
                        <div class="notif-history-header">
                            <span>LIVE NOTIFICATIONS</span>
                            <div class="notif-history-actions">
                                <button type="button" class="notif-clear-btn" onclick="clearNotifHistory()">CLEAR</button>
                                <button type="button" class="notif-panel-close" onclick="toggleNotifHistory(false)">✕</button>
                            </div>
                        </div>
                        <div id="notif-history-list" class="notif-history-list">
                            <div class="notif-empty">No notifications yet.</div>
                        </div>
                    </div>
                </div>
                <button class="ham" id="ham" onclick="toggleMenu()">
                    <span></span><span></span><span></span>
                </button>
            </div>
        </nav>
    `;

    if (typeof loadNavbarUserProfile === 'function') {
        loadNavbarUserProfile(true);
    }
}

document.addEventListener('DOMContentLoaded', renderNavigationBar);

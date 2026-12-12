/**
 * DARK ZEUS v4.0.0
 * Developed by rayzien
 * Pokémon 3-Color Theme Sidebar Menu Component
 */

function renderSidebarMenu() {
    let placeholder = document.getElementById('sidebar-placeholder');
    if (!placeholder) {
        placeholder = document.createElement('div');
        placeholder.id = 'sidebar-placeholder';
        document.body.appendChild(placeholder);
    }

    placeholder.innerHTML = `
        <div id="menu-overlay" onclick="if (event.target === this) closeMenu()">
            <div class="menu-inner" style="position:relative;">
                <button onclick="toggleMenu()" aria-label="Close menu" style="position:absolute; top:14px; right:14px; background:rgba(229,9,20,0.12); border:1px solid rgba(229,9,20,0.45); color:#fff; font-size:16px; width:34px; height:34px; border-radius:50%; cursor:pointer; display:flex; align-items:center; justify-content:center; z-index:100; transition:all 0.25s;" onmouseover="this.style.borderColor='var(--c1)'; this.style.background='var(--c1)';" onmouseout="this.style.borderColor='rgba(229,9,20,0.45)'; this.style.background='rgba(229,9,20,0.12)';">✕</button>
                <p class="menu-tag">◈ DARK ZEUS ◈</p>
                <ul class="menu-nav">
                    <li><a href="/pages/index.html" onclick="closeMenu()"><span class="sym">◈</span>Home</a></li>
                    <li><a href="/pages/history.html" onclick="closeMenu()"><span class="sym">◉</span>Caught</a></li>
                    <li><a href="/pages/profiles.html" onclick="closeMenu()"><span class="sym">◇</span>Profiles</a></li>
                    <li><a href="/pages/settings.html" onclick="closeMenu()"><span class="sym">◫</span>Settings</a></li>
                    <li><a href="/pages/interact.html" onclick="closeMenu()"><span class="sym">◎</span>Interact</a></li>
                    <li><a href="/pages/logs.html" onclick="closeMenu()"><span class="sym">⬡</span>Logs</a></li>
                    <li><a href="/pages/about.html" onclick="closeMenu()"><span class="sym">◈</span>About</a></li>
                </ul>
                <div class="menu-social">
                    <a href="/pages/about.html" onclick="closeMenu()">dev by rayzien • 100% Open Source</a>
                </div>
            </div>
        </div>
    `;
}

document.addEventListener('DOMContentLoaded', renderSidebarMenu);

<div align="center">

<img src="assets/favicon.png" alt="Dark Zeus Logo" width="88">

# DARK ZEUS (`darkZeus`)

**100% Open-Source Pokétwo Stealth Autocatcher, Multi-Account Controller, and Real-Time Web UI**

[![Python Version](https://img.shields.io/badge/Python-3.10%2B-blue.svg?style=for-the-badge&logo=python)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?style=for-the-badge)](https://opensource.org/licenses/MIT)
[![ONNX Runtime](https://img.shields.io/badge/AI-PyTorch_%2B_ONNX-orange.svg?style=for-the-badge&logo=onnx)](https://onnxruntime.ai/)
[![Docker Support](https://img.shields.io/badge/Docker-Supported-2496ED.svg?style=for-the-badge&logo=docker)](https://www.docker.com/)
[![Render Deploy](https://img.shields.io/badge/Deploy-Render-46E3B7.svg?style=for-the-badge&logo=render)](https://render.com/)

*Dark obsidian crimson UI, always-on supervisor, local PyTorch (Gen 1–9) + deployment ONNX Runtime vision, persistent visual memory for missed spawns, unlimited accounts/channels, optional Supabase `zeus_*` crash recovery, and zero emojis.*

> *"Thanks to 14-year-old me for the idea."* — **rayzien**

</div>

---

## 100% Open Source (MIT License)

> [!NOTE]
> **DARK ZEUS (`sudoZEUS`) is 100% free and open source under the MIT License — zero paywalls, zero channel caps, zero account limits.**
> Every module — local PyTorch Gen 1–9, deployment ONNX Runtime, Visual Memory auto-learning, Hint Solver, Auto-Spammer, Fixed 6-hour Pokécoin balance check, Captcha Auto-Halt, Live WebSocket UI, Discord text commands, and Supabase `zeus_*` crash recovery — is completely open in this repository.

<p><img src="assets/bullets/pokeball_1.png" width="16" align="absmiddle" alt="*"> <strong>Unlimited Accounts &amp; Tokens:</strong> Add as many Discord accounts (<code>token</code>, <code>token2</code>, <code>token3</code>, ...) as you need inside Profiles.</p>
<p><img src="assets/bullets/pokeball_2.png" width="16" align="absmiddle" alt="*"> <strong>Unified Server &amp; Channel Selection:</strong> Pick servers or individual channels once in Profiles — shared seamlessly across catching, hints, status checks, and auto-spamming.</p>
<p><img src="assets/bullets/pokeball_3.png" width="16" align="absmiddle" alt="*"> <strong>Always-On Auto-Catcher &amp; Visual Memory:</strong> Any Pokémon missed, fled, or caught by someone else is automatically added to `pokemon.txt` and `learned_pokemon.json` so Dark Zeus catches it on the next spawn.</p>
<p><img src="assets/bullets/pokeball_1.png" width="16" align="absmiddle" alt="*"> <strong>Dual AI Vision &amp; Render INT8 Queue (&lt;400 MB RAM):</strong> Runs PyTorch + Transformers locally on desktop PCs (<code>skshmjn/Pokemon-classifier-gen9-1025</code>). When Render is detected (<code>RENDER=true</code>), Dark Zeus automatically uses the <code>83.77 MB</code> INT8-quantized Gen 1–9 ONNX model (peak <code>~188 MB</code> resident RAM, <code>~250 ms</code> per spawn) behind a 1-at-a-time FIFO queue (<code>2.0s</code> cooldown) so AI catches fire in <code>~2.25s</code> instead of stalling behind fallback hints.</p>
<p><img src="assets/bullets/pokeball_2.png" width="16" align="absmiddle" alt="*"> <strong>Live WebSocket, Hot Account Sync &amp; Terminal:</strong> Real-time <code>Detected -&gt; Sent Catch -&gt; Caught</code> HP stepper, live Discord PFP badge, notification history dropdown, dark console streaming Python stdout/stderr, and instant zero-restart hot-reloading when adding, editing, toggling, or removing Discord tokens/settings.</p>
<p><img src="assets/bullets/pokeball_3.png" width="16" align="absmiddle" alt="*"> <strong>Real-Time Supabase Cloud Persistence (<code>zeus_*</code>):</strong> Synchronously persists configuration, balances, HF token/model, multi-account tokens, and visual memory across isolated <code>zeus_*</code> tables so cloud restarts resume immediately — while caught Pokémon history stays fast and lightweight in local <code>history.json</code>.</p>

---

## Updates & Live Demo Gallery

### Upgraded DARK ZEUS Web UI (Latest)

<div align="center">

| Home Control Dashboard | Live Terminal & Logs Sync |
| :---: | :---: |
| <img src="assets/dashboard_home.png" alt="Dark Zeus Home Dashboard" width="100%"> | <img src="assets/terminal_logs.png" alt="Dark Zeus Live Terminal Logs" width="100%"> |
| **Account Profiles & Unified Channels** | **System Settings & AI Vision** |
| <img src="assets/account_profiles.png" alt="Dark Zeus Account Profiles" width="100%"> | <img src="assets/system_settings.png" alt="Dark Zeus System Settings" width="100%"> |
| **Caught History Gallery** | **Interactive Discord Controls** |
| <img src="assets/catch_history.png" alt="Dark Zeus Catch History" width="100%"> | <img src="assets/interact_console.png" alt="Dark Zeus Interact Console" width="100%"> |

</div>

### Live Discord Catching, Hint Fallback & Demo Captures

<div align="center">

| Live Catch: Swadloon (Hint Auto-Solve) | Live Catch: Mankey (Hint Auto-Solve) |
| :---: | :---: |
| <img src="assets/demo/demo_discord_catch_swadloon.png" alt="Live Catch Swadloon" width="100%"> | <img src="assets/demo/demo_discord_catch_mankey.png" alt="Live Catch Mankey" width="100%"> |
| **Live Catch: Nymble (Gen 9)** | **Live HUD Sync (+105 Pokécoins)** |
| <img src="assets/demo/demo_discord_catch_nymble.png" alt="Live Catch Nymble" width="100%"> | <img src="assets/demo/demo_live_hud_nymble.png" alt="Live HUD Nymble" width="100%"> |
| **Live Catch: Flittle** | **Live HUD Sync (+210 Pokécoins)** |
| <img src="assets/demo/demo_discord_catch_flittle.png" alt="Live Catch Flittle" width="100%"> | <img src="assets/demo/demo_live_hud_flittle.png" alt="Live HUD Flittle" width="100%"> |
| **Spawner & Level-Up Progress** | **Watchdog + Local PyTorch Console** |
| <img src="assets/demo/demo_discord_levelup.png" alt="Discord Spawner Level Up" width="100%"> | <img src="assets/demo/demo_terminal_watchdog_pytorch.png" alt="Watchdog and PyTorch Terminal" width="100%"> |
| **Engine Overview (64 Caught)** | **Live Browser Catch Notification (Luxray)** |
| <img src="assets/demo/demo_home_engine.png" alt="Engine Demo Overview" width="100%"> | <img src="assets/demo/demo_live_notification_luxray.png" alt="Live Catch Notification Luxray" width="100%"> |
| **Discord Channel Commands & Server Picker** | **Web UI Navigation & Control** |
| <img src="assets/demo/demo_profiles_redacted.png" alt="Profiles Server Picker Demo" width="100%"> | <img src="assets/dashboard_home.png" alt="Dark Zeus Dashboard Control" width="100%"> |

</div>

---

## Discord Commands & Usage Examples

All commands work inside any Discord server channel or DM when sent by an authorized UID (`listener_id` in `config.txt` or added via `.addl`). Replace `.` with your custom prefix if changed.

### Core & Configuration Commands

| Command | Syntax | Real Example | What It Does |
| :--- | :--- | :--- | :--- |
| **Help** | `.help [category \| command]` | `.help` or `.help core` | Sends the blockquote command overview or submenu for a specific category/command. |
| **Prefix** | `.prefix [new_char]` | `.prefix !` | Views or changes the active command prefix (`.prefixx` alias also supported). |
| **Say / Echo** | `.say <message>` | `.say Dark Zeus is live` | Echoes your exact text into the current channel (`.echo` alias supported). |
| **Custom Spammer** | `.custom <msg> [count \| inf \| off]` | `.custom sup 50` or `.custom off` | Starts auto-spamming `<msg>` for `<count>` messages or infinitely, or stops spamming. |
| **Set Config** | `.set <cid \| hftoken \| prefix \| dashboard \| listener> <val>` | `.set cid 1580095358518829067` | Updates channel targets (`all` clears filter), HF token, prefix, dashboard link, or listeners. |
| **Add Listener** | `.addl <uid \| @mention>` | `.addl 1579902970408214704` | Authorizes an extra Discord user ID to control the bot (saves to `config.txt` + Supabase). |
| **Dashboard URL** | `.dashboard [url \| reset]` | `.dashboard` | Replies with the live Render public URL (`RENDER_EXTERNAL_URL` / Render API / host) or local link (`.dasbaord` alias supported). |
| **HF Token** | `.hftoken [hf_token]` | `.hftoken` or `.hftoken hf_xxx` | Shows masked token (`hf_AbC...xYz9`) or updates Hugging Face router token. |
| **Channel ID** | `.cid` | `.cid` | Displays the numeric Discord ID of the current channel. |
| **User ID** | `.uid [@mention]` | `.uid` or `.uid @user` | Displays your Discord UID or a mentioned user's UID. |
| **Ping** | `.ping` | `.ping` | Confirms gateway status and active Vision Engine (`PyTorch Local` or `ONNX`). |
| **Status** | `.status` | `.status` | Shows engine state, vision mode, HF token status, catch/fail/rare counts, and balance. |
| **Status History** | `.status history last <count>` | `.status history last 5` | Lists Caught, Couldn't Catch, and Added New Name for the last N encounters (`.status history las 5` also works). |
| **History** | `.history [page]` | `.history 1` | Shows paginated catch history records with `< Prev` / `Next >` controls. |
| **Allow Channel** | `.allow [channel_id]` | `.allow 1580095358518829067` | Adds current or given channel ID to active listening targets. |
| **Block Channel** | `.block [channel_id]` | `.block 1580095358518829067` | Removes a channel ID from active listening targets. |
| **Purge** | `.purge [count \| all]` | `.purge 10` | Deletes recent self messages in current channel (or across target channels with `all`). |

### Autocatcher & Prompt Commands

| Command | Syntax | Real Example | What It Does |
| :--- | :--- | :--- | :--- |
| **Toggle Catcher** | `.dark` | `.dark` | Toggles Pokémon autocatching ON (`ENGAGED`) or OFF (`HALTED`). |
| **Cooldown Check** | `.cooldown` | `.cooldown` | Displays instant spawn mode and failsafe protection details. |
| **Emergency Stop** | `.stop` | `.stop` | Immediately halts autocatching across the node. |
| **Confirm Prompt** | `.yes` / `.accept` | `.yes` | Clicks Pokétwo's active confirmation button in the current channel. |
| **Cancel Prompt** | `.no` / `.disagree` | `.no` | Cancels Pokétwo's active confirmation button in the current channel. |

### Command Usage Walkthrough

```text
1. Check connectivity and vision engine:
   .ping
   -> PONG! Node is ONLINE | Vision Engine: PyTorch Local (Gen 1-9) + ONNX Fallback

2. Authorize a friend's Discord UID to run bot commands:
   .addl 1579902970408214704
   -> Listener Added & Synced (Total Authorized: 2)

3. Set the current channel for catching & spamming:
   .set cid
   -> Target Channel Updated!

4. Start a bounded 25-message spawn trigger loop:
   .custom sup 25
   -> Custom Spammer Armed! Message: sup | Count: 25 message(s)

5. Review recent catch/miss outcomes & auto-learned names:
   .status history last 5
   -> Caught (4): ... | Couldn't Catch (1): ... | Added New Name (1): ...

6. Retrieve your active Render / local web dashboard URL:
   .dashboard
   -> URL: https://<your-live-service>.onrender.com  (or http://localhost:8080 locally)
```

---

## Quick Start (CMD Auto-Installer, Local PC & Termux)

<p><img src="assets/bullets/pokeball_1.png" width="16" align="absmiddle" alt="*"> Clone the repository:</p>

```bash
git clone https://github.com/rayzien/darkZeus.git
cd darkZeus
```

<p><img src="assets/bullets/pokeball_2.png" width="16" align="absmiddle" alt="*"> <strong>Zero-Setup Windows CMD Runner (Even Without Python Installed):</strong> Double-click <code>setup_and_run.bat</code> or run it from Command Prompt — it automatically installs Python 3.12 if missing, asks your storage choice (Supabase <code>.env</code> or local <code>config.txt</code>) plus all Discord/channel/token settings, creates <code>.venv</code>, installs dependencies, and launches DARK ZEUS:</p>

```cmd
setup_and_run.bat
```

<p><img src="assets/bullets/pokeball_3.png" width="16" align="absmiddle" alt="*"> <strong>Already have Python 3.10+?</strong> Run <code>python main.py --setup</code> for the interactive credential wizard, or start directly with <code>python main.py</code>:</p>

```bash
python main.py
```

<p><img src="assets/bullets/pokeball_1.png" width="16" align="absmiddle" alt="*"> <strong>Storage Modes:</strong></p>
<p><img src="assets/bullets/pokeball_2.png" width="16" align="absmiddle" alt="*"> <strong>Supabase Cloud Mode (Recommended):</strong> Keep ONLY Supabase credentials in <code>.env</code> — Supabase stores all configuration in <code>zeus_config</code>, so <code>config.txt</code> is not required at all.</p>
<p><img src="assets/bullets/pokeball_3.png" width="16" align="absmiddle" alt="*"> <strong>Local Offline Mode (No Supabase):</strong> If <code>.env</code> has no Supabase credentials, settings are read from local gitignored <code>config.txt</code>:</p>

```ini
# --- DARK ZEUS CONFIGURATION (only needed when Supabase is not used) ---
token=YOUR_DISCORD_USER_TOKEN
listener_id=self
prefix=.
catch_enabled=true
image_catch_enabled=true
pokemon_channel=YOUR_DISCORD_CHANNEL_ID
huggingface_token=
huggingface_model=skshmjn/Pokemon-classifier-gen9-1025
spam_enabled=false
spam_delay=45.0
notifications_enabled=true
```

> [!WARNING]
> Never commit your personal `config.txt` tokens into a public GitHub repository. On Render/Docker, pass secrets through Environment Variables or Supabase `zeus_*` persistence instead.

---

## Deployment: Docker & Render.com

<p><img src="assets/bullets/pokeball_1.png" width="16" align="absmiddle" alt="*"> <strong>Dockerfile &amp; INT8 Memory Guard Ready:</strong> Installs <code>libgomp1</code>, <code>ca-certificates</code>, binary Python wheels (<code>onnxruntime</code>, <code>Pillow</code>, <code>numpy</code>, <code>aiohttp</code>, <code>discum</code>), caches the compact <code>83.77 MB</code> Gen 1–9 INT8 ONNX model (<code>pokemon_classifier_gen9_int8.onnx</code>) with <code>MALLOC_ARENA_MAX=2</code> and <code>OMP_NUM_THREADS=1</code>, and runs unbuffered <code>python -u main.py</code> while blocking oversized &gt;110 MB FP32 graphs cleanly.</p>

<p><img src="assets/bullets/pokeball_2.png" width="16" align="absmiddle" alt="*"> <strong>Render AI-First FIFO Queue (&lt;400 MB RAM):</strong> Serializes spawn classification 1-at-a-time with a <code>2.0s</code> queue gap, <code>0.5s</code> image settle, and <code>1.5s</code> catch delay (~<code>2.25s</code> AI catch cadence) before fallback hints trigger (<code>9.0s</code> post-catch timeout / <code>8.0s</code> unidentified fallback).</p>

<p><img src="assets/bullets/pokeball_3.png" width="16" align="absmiddle" alt="*"> <strong>Render Environment Hydration &amp; Real-Time Dashboard URL:</strong> Set <code>SUPABASE_URL</code>, <code>SUPABASE_KEY</code>, <code>SUPABASE_ACCESS_TOKEN</code>, <code>SUPABASE_ENABLED=true</code>, <code>SUPABASE_SYNC_HISTORY=false</code>, plus optional fallback secrets (<code>DISCORD_TOKEN</code>, <code>POKEMON_CHANNEL</code>, <code>LISTENER_ID</code>, <code>HF_TOKEN</code>) in Render's Environment tab. <code>RENDER_EXTERNAL_URL</code> is resolved dynamically by <code>.dashboard</code>.</p>

> [!NOTE]
> Free-tier cloud hosts may sleep after ~15 minutes of inactivity unless kept awake with a monitor such as [UptimeRobot](https://uptimerobot.com/) pointing at `/api/health`. Running locally via `python main.py` keeps the Always-On supervisor active 24/7.

---

## Supabase Persistence & Crash Recovery (`supabase.py`)

DARK ZEUS includes built-in optional persistence in `supabase.py` using an isolated `zeus_*` table prefix (Row Level Security enabled) so shared Supabase projects stay untouched and cloud restarts resume right where you left off. **Supabase credentials belong strictly in `.env` (locally) or Render Environment Variables — never in `config.txt`:**

```env
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
SUPABASE_KEY=YOUR_SECRET_OR_SERVICE_ROLE_KEY
SUPABASE_ACCESS_TOKEN=YOUR_PERSONAL_ACCESS_TOKEN
SUPABASE_ENABLED=true
SUPABASE_SYNC_HISTORY=false
```

### Adding `.env` / Supabase Variables on Render

1. Open your **Render Dashboard** and click your `dark-zeus-nexus` Web Service.
2. Go to **Environment** in the left sidebar.
3. Add the environment variables from `.env` (`SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_ACCESS_TOKEN`, `SUPABASE_ENABLED=true`, `SUPABASE_SYNC_HISTORY=false`, `RENDER=true`, `DARK_WORKER=1`, `PORT=10000`, and optional bootstrap fallbacks `DISCORD_TOKEN`, `POKEMON_CHANNEL`, `LISTENER_ID`, `HF_TOKEN`) — or click **Add Secret File**, set Filename `.env`, and paste your `.env` contents.
4. Click **Save Changes**. Any runtime edits afterward (new/edited/toggled/deleted `token*`, `huggingface_token`, `pokecoins_balance`, channels, listeners, learned Pokémon) write directly to Supabase `zeus_config` / `zeus_visual_memory` and hot-apply without needing a redeploy.

| Table Name | What It Persists |
| :--- | :--- |
| `zeus_config` | Live settings (`token`, `token2`, ..., `token_status*`, `pokemon_channel*`, `huggingface_token`, `huggingface_model`, `prefix`, `listener_id`, `spam_*`, `pokecoins_balance`, fixed 6h `last_balance_check`; Supabase credentials excluded) |
| `zeus_history` | Opt-in only (`SUPABASE_SYNC_HISTORY=true`); by default (`false`), caught Pokémon history stays local in `history.json` |
| `zeus_visual_memory` | 64-bit spawn image dHashes (`learned_pokemon.json`) so missed spawns auto-catch next time even after restarts |
| `zeus_logs` | Mirrored terminal and runtime console logs loaded into `pages/logs.html` |
| `zeus_runtime_state` | Latest engine stage (`detected`, `catch_sent`, `caught`, `missed`) and crash checkpoint JSON |

---

## Custom Pokéball Bullet Icons

Three transparent PNG Pokéball bullet assets are included under `assets/bullets/` for documentation and UI lists:

| Dark Zeus Obsidian Ball (`pokeball_1.png`) | Crimson Anime Ball (`pokeball_2.png`) | Classic 3D Matte Ball (`pokeball_3.png`) |
| :---: | :---: | :---: |
| <img src="assets/bullets/pokeball_1.png" width="48" alt="Pokeball 1"> | <img src="assets/bullets/pokeball_2.png" width="48" alt="Pokeball 2"> | <img src="assets/bullets/pokeball_3.png" width="48" alt="Pokeball 3"> |

---

## Disclaimer

> [!CAUTION]
> **Educational & Research Only:** Created as a technical reference for asynchronous sockets, WebSocket UI telemetry, PyTorch/ONNX computer vision, and automation architecture. Using selfbots violates Discord Terms of Service; use strictly at your own discretion.

---

<div align="center">
  <b>Developed by rayzien — darkZeus</b><br>
  <i>"Thanks to 14-year-old me for the idea."</i><br><br>
  Check out <a href="https://github.com/rayzien">rayzien</a> on GitHub.
</div>

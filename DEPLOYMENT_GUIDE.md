# DARK ZEUS: The Ultimate Setup & Deployment Guide

Welcome to **Dark Zeus v4** (`sudozeus`)! This guide walks through setting up the **100% Open-Source (MIT)** autocatcher on your local PC, Android Termux, or cloud deployments like Render.com.

> [!NOTE]
> ## 100% OPEN SOURCE (MIT LICENSE)
> **Dark Zeus (`sudozeus`) is 100% open source.** Star or fork the repository on GitHub if it helps you, and never commit your personal `config.txt` tokens to any public repository.

---

## CONFIG.TXT TEMPLATE

Your `config.txt` file (located in the root folder) controls all the settings for the bot. Below is a template you can copy and use. Replace the placeholder values with your actual Discord token and Channel IDs.

```ini
# --- DARK ZEUS CONFIGURATION ---

# 1. Credentials
token=YOUR_DISCORD_USER_TOKEN
listener_id=self
prefix=.

# 2. Autocatcher Settings
catch_enabled=true
pokemon_channel=YOUR_DISCORD_CHANNEL_ID

# 3. AI Vision Settings
huggingface_token=
huggingface_model=skshmjn/Pokemon-classifier-gen9-1025

# 4. Spammer / Trigger Settings (Optional — target channels are unified in Profiles)
spam_enabled=false
spam_delay=45.0

# 5. Alerts
notifications_enabled=true
```

> [!WARNING]
> **NEVER share your Discord token or commit `config.txt` to any public GitHub repo!**
> `sudozeus` / DARK ZEUS is 100% open source under the MIT License — keep your personal tokens only in local `config.txt` (gitignored) or cloud environment variables.

---

## DEPLOYMENT METHOD 1: LOCAL MACHINE (Windows / macOS / Linux)

Running locally is best if you want to use the web dashboard on your own PC and see the AI catch in real-time.

### Prerequisites
- Install **Python 3.10** or higher.
- Install **Git**.

### Instructions
1. **Clone your Fork**
   Open your terminal/command prompt and clone the copy you just forked:
   ```bash
   git clone https://github.com/rayzien/darkZeus.git
   cd darkZeus
   ```

2. **Configure your Token**
   Open the `config.txt` file and replace `YOUR_DISCORD_USER_TOKEN` with your actual Discord token. Make sure `pokemon_channel` is also set to the channel ID where Pokétwo spawns.

3. **Install Dependencies**
   Install the required AI vision libraries and web server dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. **Launch the Core Engine**
   Start the application:
   ```bash
   python main.py
   ```
   *The system will automatically download the required ONNX AI models on first boot.*

5. **Open the Dashboard**
   Open your web browser and navigate to: **`http://localhost:8080`**
   You can now monitor everything from the beautiful glassmorphic UI!

---

## DEPLOYMENT METHOD 2: RENDER.COM Cloud

Running on Render.com is perfect if you want the autocatcher to run in the cloud without keeping your computer on. 

> [!NOTE]
> Free cloud tiers may sleep after ~15 minutes of inactivity unless kept awake with a pinging service such as [UptimeRobot](https://uptimerobot.com/). Local PC / Termux runs via `python main.py` stay active 24/7.

> [!WARNING]
> You **MUST** put your tokens in `config.txt` inside your GitHub repository *before* you deploy to Render. Otherwise, the cloud instance will crash on startup. Make sure your forked repository is set to **PRIVATE** before putting your token in it!

### Instructions
1. **Prepare your GitHub Repo**
   - Go to your forked repository on GitHub.
   - Go to **Settings**, scroll to the bottom, and click **Change visibility** to make the repository **PRIVATE**.
   - Edit the `config.txt` file directly on GitHub and insert your `token` and `pokemon_channel`. Save the commit.

2. **Connect to Render**
   - Go to [Render.com](https://render.com) and sign up for a free account using your GitHub login.
   - Click **New +** at the top right and select **Web Service**.
   - Connect your GitHub account and select your `darkZeus` repository.

3. **Configure the Service**
   - **Name**: `dark-node` (or whatever you like)
   - **Region**: Any (Choose the one closest to you)
   - **Branch**: `main`
   - **Runtime**: `Docker` (Render will automatically detect the `Dockerfile` and `render.yaml` in the repository).
   - **Instance Type**: `Free`

4. **Deploy & Forget**
   - Click **Create Web Service**.
   - Render will begin building the Docker container. This takes a few minutes because it has to install the ONNX AI engine.
   - Once it says **Live**, your bot is running! *(Remember to set up UptimeRobot if you are on the free tier to keep it 24/7).*

> [!NOTE]
> On the free tier of Render, incoming web ports are heavily firewalled, meaning you might not be able to access the web dashboard UI remotely. However, the background Discord bot and ONNX vision engine will run perfectly and catch Pokémon silently!

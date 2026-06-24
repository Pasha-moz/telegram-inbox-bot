# 📬 Telegram Inbox Bot

A production-ready Telegram bot that forwards user messages to admin(s) and allows admins to reply — a complete private inbox system. User-facing messages are in **Persian (Farsi)**.

---

## ✨ Features

| Feature | Details |
|---|---|
| 📨 Message forwarding | Text, photo, video, audio, voice, document, sticker, video note |
| 👤 Sender info | Name, username, user ID shown to admin |
| ↩️ Admin reply | Reply to forwarded message → user receives your reply |
| 🗄️ SQLite database | Users, messages, read/unread tracking |
| 📊 `/panel` command | Total users, messages, unread count |
| 🔒 Privacy | Users cannot see each other's messages |
| 🌐 Proxy support | `PROXY_URL` env var for restricted regions |
| ♾️ Auto-restart | Recovers from network errors automatically |

---

## 📁 File Structure

```
telegram_bot/
├── bot.py              # Main bot code
├── requirements.txt    # Python dependencies
├── runtime.txt         # Python version for Render
├── .env.example        # Environment variable template
└── README.md           # This file
```

---

## 🚀 Deployment on Render.com (Free Tier — 24/7)

### Step 1 — Get your Bot Token from BotFather

1. Open Telegram, search for **@BotFather**
2. Send `/newbot`
3. Choose a name (e.g. `My Support Bot`)
4. Choose a username ending in `bot` (e.g. `mysupport_bot`)
5. BotFather sends you a token like:
   ```
   1234567890:ABCdefGHIjklMNOpqrsTUVwxyz
   ```
6. Save this — it's your `BOT_TOKEN`

---

### Step 2 — Get your Admin Telegram ID

**Method A (easiest):** Message **@userinfobot** on Telegram. It replies with your numeric ID.

**Method B:** Message **@RawDataBot** — look for `"id": 123456789` in the JSON response.

Your admin ID is a number like `123456789`. Multiple admins: `123456789,987654321`

---

### Step 3 — Push code to GitHub

```bash
# Create a new GitHub repo (e.g. "my-telegram-bot") then:
git init
git add .
git commit -m "Initial bot deployment"
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

> ⚠️ Make sure `.env` is in `.gitignore` — never push real tokens to GitHub.

Add a `.gitignore`:
```
.env
*.db
bot.log
__pycache__/
*.pyc
```

---

### Step 4 — Deploy on Render.com

1. Go to [render.com](https://render.com) and sign up (free)
2. Click **"New +"** → **"Background Worker"**
3. Connect your GitHub account and select your repo
4. Configure the service:

| Setting | Value |
|---|---|
| **Name** | `my-telegram-bot` (or anything) |
| **Runtime** | `Python 3` |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `python bot.py` |
| **Instance Type** | `Free` |

5. Click **"Advanced"** → **"Add Environment Variable"** and add:

| Key | Value |
|---|---|
| `BOT_TOKEN` | `1234567890:ABCdefGHIjklMNOpqrsTUVwxyz` |
| `ADMIN_IDS` | `123456789` |
| `PROXY_URL` | *(leave blank unless using proxy)* |

6. Click **"Create Background Worker"**
7. Wait ~2 minutes for the build to finish
8. Check the **Logs** tab — you should see:
   ```
   Bot started. Admin IDs: [123456789]
   Starting polling...
   ```
9. Your bot is live! Message it on Telegram to test.

---

### Step 5 — Keep it alive 24/7 with UptimeRobot

Render's free tier **does not** spin down Background Workers (unlike Web Services), so your bot stays running. However, UptimeRobot provides an extra safety net.

**Option A: Monitor Render dashboard URL (recommended)**

1. Go to [uptimerobot.com](https://uptimerobot.com) → Sign up free
2. Click **"+ Add New Monitor"**
3. Settings:
   - **Monitor Type:** `HTTP(s)`
   - **Friendly Name:** `Telegram Bot`
   - **URL:** Your Render service URL (found in Render dashboard under your service)
   - **Monitoring Interval:** `5 minutes`
4. Click **"Create Monitor"**

**Option B: Add a tiny health-check web server**

Add this to `bot.py` before `main()`:

```python
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")
    def log_message(self, *args):
        pass  # suppress logs

def run_health_server():
    port = int(os.getenv("PORT", 8080))
    HTTPServer(("0.0.0.0", port), HealthHandler).serve_forever()

threading.Thread(target=run_health_server, daemon=True).start()
```

Then change the Render service type to **"Web Service"** and UptimeRobot can ping it every 5 minutes.

---

## 🤖 Bot Commands

### For Users
| Command | Action |
|---|---|
| `/start` | Welcome message |
| *(any message)* | Forwarded to admin, user gets confirmation |

### For Admins
| Command | Action |
|---|---|
| `/start` | Admin welcome |
| `/panel` | Statistics panel |
| `/stats` | Same as `/panel` |
| *(reply to forwarded msg)* | Sends your reply to the user |

---

## 🔧 Local Development

```bash
# Clone your repo
git clone https://github.com/YOUR_USERNAME/YOUR_REPO.git
cd YOUR_REPO

# Create virtual environment
python -m venv venv
source venv/bin/activate      # Linux/Mac
# venv\Scripts\activate       # Windows

# Install dependencies
pip install -r requirements.txt

# Set up environment
cp .env.example .env
# Edit .env with your real BOT_TOKEN and ADMIN_IDS

# Run the bot
python bot.py
```

---

## 🗄️ Database

SQLite file `bot_database.db` is created automatically on first run.

**Schema:**

```sql
-- Registered users
users (
    user_id       INTEGER PRIMARY KEY,
    username      TEXT,
    first_name    TEXT,
    last_name     TEXT,
    join_date     TEXT,
    total_messages INTEGER
)

-- All received messages
messages (
    msg_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER,
    message_type  TEXT,       -- text/photo/video/audio/voice/document/sticker
    content       TEXT,       -- text content or caption
    file_id       TEXT,       -- Telegram file ID
    file_name     TEXT,
    date          TEXT,
    is_read       INTEGER     -- 0=unread, 1=read
)

-- Maps forwarded admin messages back to users for reply routing
forward_map (
    forwarded_msg_id  INTEGER,
    admin_id          INTEGER,
    user_id           INTEGER
)
```

---

## 🌐 Proxy Configuration

For users in Iran or other restricted regions, set `PROXY_URL` in your environment:

```
PROXY_URL=socks5://your-proxy-host:port
PROXY_URL=http://your-proxy-host:port
```

The bot connects through this proxy for all Telegram API calls.

---

## ❓ Troubleshooting

| Problem | Solution |
|---|---|
| Bot not responding | Check Render logs for errors |
| "BOT_TOKEN not set" | Add environment variable in Render dashboard |
| Admin not receiving messages | Verify ADMIN_IDS is your numeric ID, not username |
| Reply not working | You must reply to the forwarded message (not send a new message) |
| Build fails | Check `requirements.txt` has correct versions |

---

## 📄 License

MIT — free to use and modify.

"""
Telegram Inbox Bot
Forwards user messages to admin(s) and allows admin to reply back.
User-facing messages are in Persian (Farsi).
"""

import os
import logging
import sqlite3
import threading
from datetime import datetime
from dotenv import load_dotenv
import telebot
from telebot import types

# ─────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────
load_dotenv()

BOT_TOKEN = os.getenv("8940416729:AAF7S2Wak1qc7u-__7oFbWQmGbB-OI-Zz7w", "")
ADMIN_IDS_RAW = os.getenv("5291812280", "")

# Parse admin IDs (comma-separated)
ADMIN_IDS = []
for aid in ADMIN_IDS_RAW.split(","):
    aid = aid.strip()
    if aid.isdigit():
        ADMIN_IDS.append(int(aid))

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN environment variable is not set.")
if not ADMIN_IDS:
    raise ValueError("ADMIN_IDS environment variable is not set or invalid.")

# ─────────────────────────────────────────────
# Logging
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# Database
# ─────────────────────────────────────────────
DB_PATH = "bot_database.db"
db_lock = threading.Lock()


def get_db():
    """Return a thread-safe database connection."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize database tables."""
    with db_lock:
        conn = get_db()
        cursor = conn.cursor()
        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id      INTEGER PRIMARY KEY,
                username     TEXT,
                first_name   TEXT,
                last_name    TEXT,
                join_date    TEXT NOT NULL,
                total_messages INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS messages (
                msg_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id      INTEGER NOT NULL,
                message_type TEXT NOT NULL,
                content      TEXT,
                file_id      TEXT,
                file_name    TEXT,
                date         TEXT NOT NULL,
                is_read      INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            -- Maps forwarded admin message_id → original user_id
            -- so admin can reply by replying to forwarded message
            CREATE TABLE IF NOT EXISTS forward_map (
                forwarded_msg_id  INTEGER NOT NULL,
                admin_id          INTEGER NOT NULL,
                user_id           INTEGER NOT NULL,
                PRIMARY KEY (forwarded_msg_id, admin_id)
            );
        """)
        conn.commit()
        conn.close()
    logger.info("Database initialized.")


def upsert_user(user: types.User):
    """Insert or update a user record."""
    with db_lock:
        conn = get_db()
        conn.execute("""
            INSERT INTO users (user_id, username, first_name, last_name, join_date, total_messages)
            VALUES (?, ?, ?, ?, ?, 0)
            ON CONFLICT(user_id) DO UPDATE SET
                username   = excluded.username,
                first_name = excluded.first_name,
                last_name  = excluded.last_name
        """, (
            user.id,
            user.username or "",
            user.first_name or "",
            user.last_name or "",
            datetime.utcnow().isoformat(),
        ))
        conn.commit()
        conn.close()


def increment_user_messages(user_id: int):
    with db_lock:
        conn = get_db()
        conn.execute("UPDATE users SET total_messages = total_messages + 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()


def save_message(user_id: int, msg_type: str, content: str = None,
                 file_id: str = None, file_name: str = None) -> int:
    """Save a message and return its DB ID."""
    with db_lock:
        conn = get_db()
        cursor = conn.execute("""
            INSERT INTO messages (user_id, message_type, content, file_id, file_name, date, is_read)
            VALUES (?, ?, ?, ?, ?, ?, 0)
        """, (user_id, msg_type, content, file_id, file_name, datetime.utcnow().isoformat()))
        msg_id = cursor.lastrowid
        conn.commit()
        conn.close()
    return msg_id


def save_forward_map(forwarded_msg_id: int, admin_id: int, user_id: int):
    with db_lock:
        conn = get_db()
        conn.execute("""
            INSERT OR REPLACE INTO forward_map (forwarded_msg_id, admin_id, user_id)
            VALUES (?, ?, ?)
        """, (forwarded_msg_id, admin_id, user_id))
        conn.commit()
        conn.close()


def get_user_id_from_forward(forwarded_msg_id: int, admin_id: int):
    """Look up which user a forwarded admin message belongs to."""
    with db_lock:
        conn = get_db()
        row = conn.execute("""
            SELECT user_id FROM forward_map
            WHERE forwarded_msg_id = ? AND admin_id = ?
        """, (forwarded_msg_id, admin_id)).fetchone()
        conn.close()
    return row["user_id"] if row else None


def mark_messages_read(user_id: int):
    with db_lock:
        conn = get_db()
        conn.execute("UPDATE messages SET is_read = 1 WHERE user_id = ? AND is_read = 0", (user_id,))
        conn.commit()
        conn.close()


def get_stats():
    """Return global statistics dict."""
    with db_lock:
        conn = get_db()
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_msgs = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        unread = conn.execute("SELECT COUNT(*) FROM messages WHERE is_read = 0").fetchone()[0]
        conn.close()
    return {"total_users": total_users, "total_messages": total_msgs, "unread": unread}


def get_user_info(user_id: int):
    with db_lock:
        conn = get_db()
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        conn.close()
    return dict(row) if row else None


# ─────────────────────────────────────────────
# Bot initialization (with proxy support)
# ─────────────────────────────────────────────
PROXY_URL = os.getenv("PROXY_URL", "")  # e.g. "socks5://127.0.0.1:9050"

if PROXY_URL:
    import requests
    session = requests.Session()
    session.proxies = {"http": PROXY_URL, "https": PROXY_URL}
    bot = telebot.TeleBot(BOT_TOKEN, threaded=False)
    # Patch the session used by requests inside telebot
    telebot.apihelper.proxy = {"http": PROXY_URL, "https": PROXY_URL}
    logger.info(f"Using proxy: {PROXY_URL}")
else:
    bot = telebot.TeleBot(BOT_TOKEN, threaded=False)

# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def format_sender_header(user: types.User) -> str:
    """Build a formatted header string about the sender for admin view."""
    name = f"{user.first_name or ''} {user.last_name or ''}".strip()
    username = f"@{user.username}" if user.username else "ندارد"
    return (
        f"📨 پیام جدید\n"
        f"━━━━━━━━━━━━━━━\n"
        f"👤 نام: {name}\n"
        f"🔖 یوزرنیم: {username}\n"
        f"🆔 شناسه: <code>{user.id}</code>\n"
        f"━━━━━━━━━━━━━━━\n"
    )


def safe_send(func, *args, **kwargs):
    """Wrapper to safely call bot send methods with error handling."""
    try:
        return func(*args, **kwargs)
    except telebot.apihelper.ApiTelegramException as e:
        if "bot was blocked by the user" in str(e):
            logger.warning(f"User blocked the bot: {e}")
        elif "user is deactivated" in str(e):
            logger.warning(f"User account deactivated: {e}")
        else:
            logger.error(f"Telegram API error: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected send error: {e}")
        return None


def forward_to_admins(message: types.Message, extra_caption: str = "") -> dict:
    """
    Forward a user message to all admins.
    Returns {admin_id: forwarded_message} mapping.
    """
    sent = {}
    header = format_sender_header(message.from_user)

    for admin_id in ADMIN_IDS:
        try:
            # Send header text first
            bot.send_message(admin_id, header + extra_caption, parse_mode="HTML")

            # Forward the actual message
            fwd = bot.forward_message(admin_id, message.chat.id, message.message_id)
            if fwd:
                sent[admin_id] = fwd
                save_forward_map(fwd.message_id, admin_id, message.from_user.id)
        except telebot.apihelper.ApiTelegramException as e:
            logger.error(f"Failed to forward to admin {admin_id}: {e}")
        except Exception as e:
            logger.error(f"Unexpected error forwarding to admin {admin_id}: {e}")

    return sent


# ─────────────────────────────────────────────
# User handlers
# ─────────────────────────────────────────────

@bot.message_handler(commands=["start"])
def handle_start(message: types.Message):
    if is_admin(message.from_user.id):
        bot.send_message(
            message.chat.id,
            "👑 <b>پنل ادمین</b>\n\n"
            "دستورات موجود:\n"
            "/panel - پنل مدیریت\n"
            "/stats - آمار سریع",
            parse_mode="HTML",
        )
        return

    upsert_user(message.from_user)
    bot.send_message(
        message.chat.id,
        "سلام! 👋\n\n"
        "به ربات پشتیبانی خوش آمدید.\n"
        "پیام، عکس، ویدیو یا هر فایلی که می‌خواهید ارسال کنید؛\n"
        "در اسرع وقت پاسخ دریافت خواهید کرد. 🙏",
        parse_mode="HTML",
    )


@bot.message_handler(commands=["panel", "stats"])
def handle_admin_commands(message: types.Message):
    if not is_admin(message.from_user.id):
        bot.send_message(message.chat.id, "❌ شما دسترسی به این دستور را ندارید.")
        return

    stats = get_stats()
    text = (
        "📊 <b>پنل مدیریت</b>\n"
        "━━━━━━━━━━━━━━━\n"
        f"👥 کاربران: <b>{stats['total_users']}</b>\n"
        f"💬 کل پیام‌ها: <b>{stats['total_messages']}</b>\n"
        f"📬 خوانده‌نشده: <b>{stats['unread']}</b>\n"
        "━━━━━━━━━━━━━━━\n"
        f"🕐 {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC"
    )
    bot.send_message(message.chat.id, text, parse_mode="HTML")


# ─────────────────────────────────────────────
# Admin reply handler
# ─────────────────────────────────────────────

@bot.message_handler(
    func=lambda m: (
        is_admin(m.from_user.id)
        and m.reply_to_message is not None
        and not m.text.startswith("/") if m.text else True
    )
)
def handle_admin_reply(message: types.Message):
    """Admin replies to a forwarded message → send reply back to the original user."""
    replied_to = message.reply_to_message
    user_id = get_user_id_from_forward(replied_to.message_id, message.from_user.id)

    if not user_id:
        bot.send_message(message.chat.id, "⚠️ نمی‌توان کاربر اصلی این پیام را پیدا کرد.")
        return

    mark_messages_read(user_id)

    reply_prefix = "📩 <b>پاسخ پشتیبانی:</b>\n\n"

    try:
        if message.text:
            safe_send(bot.send_message, user_id, reply_prefix + message.text, parse_mode="HTML")
        elif message.photo:
            safe_send(
                bot.send_photo, user_id, message.photo[-1].file_id,
                caption=(reply_prefix + (message.caption or "")),
                parse_mode="HTML",
            )
        elif message.video:
            safe_send(
                bot.send_video, user_id, message.video.file_id,
                caption=(reply_prefix + (message.caption or "")),
                parse_mode="HTML",
            )
        elif message.audio:
            safe_send(
                bot.send_audio, user_id, message.audio.file_id,
                caption=(reply_prefix + (message.caption or "")),
                parse_mode="HTML",
            )
        elif message.voice:
            safe_send(bot.send_voice, user_id, message.voice.file_id)
        elif message.document:
            safe_send(
                bot.send_document, user_id, message.document.file_id,
                caption=(reply_prefix + (message.caption or "")),
                parse_mode="HTML",
            )
        elif message.sticker:
            safe_send(bot.send_sticker, user_id, message.sticker.file_id)
        else:
            bot.send_message(message.chat.id, "⚠️ نوع پیام پشتیبانی نمی‌شود.")
            return

        bot.send_message(message.chat.id, "✅ پاسخ با موفقیت ارسال شد.")
        logger.info(f"Admin {message.from_user.id} replied to user {user_id}")

    except Exception as e:
        logger.error(f"Error sending admin reply to user {user_id}: {e}")
        bot.send_message(message.chat.id, f"❌ خطا در ارسال پاسخ: {e}")


# ─────────────────────────────────────────────
# User message handlers (all media types)
# ─────────────────────────────────────────────

def ack_user(chat_id: int):
    """Send confirmation to user."""
    safe_send(
        bot.send_message,
        chat_id,
        "✅ پیام شما دریافت شد.\nبه زودی پاسخ خواهید گرفت. 🙏",
    )


@bot.message_handler(content_types=["text"],
                     func=lambda m: not is_admin(m.from_user.id) and not m.text.startswith("/"))
def handle_user_text(message: types.Message):
    upsert_user(message.from_user)
    save_message(message.from_user.id, "text", content=message.text)
    increment_user_messages(message.from_user.id)
    forward_to_admins(message)
    ack_user(message.chat.id)


@bot.message_handler(content_types=["photo"],
                     func=lambda m: not is_admin(m.from_user.id))
def handle_user_photo(message: types.Message):
    upsert_user(message.from_user)
    file_id = message.photo[-1].file_id
    save_message(message.from_user.id, "photo", content=message.caption, file_id=file_id)
    increment_user_messages(message.from_user.id)
    forward_to_admins(message)
    ack_user(message.chat.id)


@bot.message_handler(content_types=["video"],
                     func=lambda m: not is_admin(m.from_user.id))
def handle_user_video(message: types.Message):
    upsert_user(message.from_user)
    save_message(message.from_user.id, "video", content=message.caption,
                 file_id=message.video.file_id)
    increment_user_messages(message.from_user.id)
    forward_to_admins(message)
    ack_user(message.chat.id)


@bot.message_handler(content_types=["audio"],
                     func=lambda m: not is_admin(m.from_user.id))
def handle_user_audio(message: types.Message):
    upsert_user(message.from_user)
    save_message(message.from_user.id, "audio", content=message.caption,
                 file_id=message.audio.file_id,
                 file_name=message.audio.file_name)
    increment_user_messages(message.from_user.id)
    forward_to_admins(message)
    ack_user(message.chat.id)


@bot.message_handler(content_types=["voice"],
                     func=lambda m: not is_admin(m.from_user.id))
def handle_user_voice(message: types.Message):
    upsert_user(message.from_user)
    save_message(message.from_user.id, "voice", file_id=message.voice.file_id)
    increment_user_messages(message.from_user.id)
    forward_to_admins(message)
    ack_user(message.chat.id)


@bot.message_handler(content_types=["document"],
                     func=lambda m: not is_admin(m.from_user.id))
def handle_user_document(message: types.Message):
    upsert_user(message.from_user)
    save_message(message.from_user.id, "document", content=message.caption,
                 file_id=message.document.file_id,
                 file_name=message.document.file_name)
    increment_user_messages(message.from_user.id)
    forward_to_admins(message)
    ack_user(message.chat.id)


@bot.message_handler(content_types=["sticker"],
                     func=lambda m: not is_admin(m.from_user.id))
def handle_user_sticker(message: types.Message):
    upsert_user(message.from_user)
    save_message(message.from_user.id, "sticker", file_id=message.sticker.file_id)
    increment_user_messages(message.from_user.id)
    forward_to_admins(message, extra_caption="🎭 استیکر")
    ack_user(message.chat.id)


@bot.message_handler(content_types=["video_note"],
                     func=lambda m: not is_admin(m.from_user.id))
def handle_user_video_note(message: types.Message):
    upsert_user(message.from_user)
    save_message(message.from_user.id, "video_note", file_id=message.video_note.file_id)
    increment_user_messages(message.from_user.id)
    forward_to_admins(message, extra_caption="📹 ویدیو نوت")
    ack_user(message.chat.id)


# ─────────────────────────────────────────────
# Polling with error handling
# ─────────────────────────────────────────────

def main():
    init_db()
    logger.info(f"Bot started. Admin IDs: {ADMIN_IDS}")

    # Notify admins on startup
    for admin_id in ADMIN_IDS:
        safe_send(bot.send_message, admin_id, "🤖 ربات با موفقیت راه‌اندازی شد.")

    # Long-polling with automatic restart on network errors
    while True:
        try:
            logger.info("Starting polling...")
            bot.infinity_polling(
                timeout=60,
                long_polling_timeout=60,
                allowed_updates=["message"],
                logger_level=logging.WARNING,
            )
        except Exception as e:
            logger.error(f"Polling crashed: {e}. Restarting in 5 seconds...")
            import time
            time.sleep(5)


if __name__ == "__main__":
    main()

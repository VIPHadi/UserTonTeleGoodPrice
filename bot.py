import os
import random
import string
import asyncio
import aiohttp
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import Conflict, RetryAfter, TelegramError
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

# ================= الإعدادات الأساسية =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "ضع_توكن_البوت_هنا")
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))

# ملفات الحفظ الدائمة
CHECKED_FILE = "checked_users.txt"
FOUND_FILE = "found_users.txt"
CHAT_ID_FILE = "active_chat.txt"

# إعدادات الفحص والتثبيت لتقليل الحظر والفلود
SCAN_DELAY = 1.6          # فاصل زمني أهدأ بين كل فحص وآخر
BATCH_REST_EVERY = 25     # استراحة قصيرة كل 25 يوزر
BATCH_REST_SECONDS = 5.0  # مدة الاستراحة القصيرة بالثواني
LIVE_EDIT_INTERVAL = 12.0
PIN_MAX_PRICE_TON = 100.0  # تثبيت اليوزرات المتاحة الأقل من 100 TON فقط

# حالة الفحص والعدادات
is_running = True
checked_count = 0
found_count = 0
active_chat_id = None
live_msg_id = None
hunter_task = None
last_edit_time = 0.0
flood_until_time = 0.0
checked_usernames = set()
# ======================================================


def log(msg: str):
    """طباعة فورية للوغ في GitHub Actions"""
    print(msg, flush=True)


def load_active_chat_id():
    """تحميل آخر chat_id مسجل حتى يستمر البوت بعد إعادة التشغيل في GitHub Actions"""
    global active_chat_id
    if os.path.exists(CHAT_ID_FILE):
        try:
            with open(CHAT_ID_FILE, "r", encoding="utf-8") as f:
                val = f.read().strip()
                if val:
                    active_chat_id = int(val)
        except Exception:
            pass
    if active_chat_id is None and ADMIN_ID:
        active_chat_id = ADMIN_ID


def save_active_chat_id(chat_id: int):
    """حفظ chat_id في ملف"""
    try:
        with open(CHAT_ID_FILE, "w", encoding="utf-8") as f:
            f.write(str(chat_id))
    except Exception:
        pass


def load_checked_usernames():
    """تحميل اليوزرات المفحوصة سابقاً من الملف إن وجد"""
    global checked_usernames, checked_count, found_count
    if os.path.exists(CHECKED_FILE):
        try:
            with open(CHECKED_FILE, "r", encoding="utf-8") as f:
                loaded = {line.strip() for line in f if line.strip()}
                checked_usernames.update(loaded)
                checked_count = len(checked_usernames)
        except Exception:
            pass

    if os.path.exists(FOUND_FILE):
        try:
            with open(FOUND_FILE, "r", encoding="utf-8") as f:
                found_count = sum(1 for line in f if line.strip())
        except Exception:
            pass


def save_checked_username(username: str):
    """إضافة اليوزر المفحوص إلى الملف فوراً"""
    try:
        with open(CHECKED_FILE, "a", encoding="utf-8") as f:
            f.write(f"{username}\n")
    except Exception:
        pass


def save_found_username(username: str, status: str, price: float, url: str):
    """حفظ اليوزر المتاح محلياً لضمان عدم ضياعه"""
    try:
        with open(FOUND_FILE, "a", encoding="utf-8") as f:
            f.write(f"@{username} | {status} | {price} TON | {url}\n")
    except Exception:
        pass


def generate_username():
    """
    توليد يوزرات خماسية وسداسية وسباعية تبدأ دائماً بحرف (بدون أي رقم بالبداية):
    1. حرفين متكررين
    2. حروف + أرقام بالوسط أو النهاية فقط
    """
    letters = string.ascii_lowercase
    digits = string.digits
    length = random.choice([5, 6, 7])
    mode = random.choice(["letters_only", "letters_digits", "letters_digits"])

    if mode == "letters_only":
        c1, c2 = random.sample(letters, 2)
        if length == 5:
            patterns = [
                f"{c1}{c2}{c1}{c1}{c2}",
                f"{c1}{c1}{c2}{c1}{c2}",
                f"{c2}{c1}{c1}{c2}{c1}",
                f"{c1}{c1}{c1}{c2}{c2}",
                f"{c1}{c2}{c2}{c2}{c1}",
            ]
        elif length == 6:
            patterns = [
                f"{c1}{c1}{c2}{c1}{c2}{c1}",
                f"{c1}{c1}{c1}{c2}{c1}{c1}",
                f"{c1}{c1}{c1}{c2}{c2}{c2}",
                f"{c1}{c2}{c1}{c2}{c1}{c2}",
            ]
        else:
            patterns = [
                f"{c1}{c1}{c2}{c1}{c2}{c1}{c2}",
                f"{c1}{c1}{c1}{c1}{c1}{c1}{c2}",
                f"{c1}{c1}{c1}{c2}{c1}{c1}{c1}",
                f"{c1}{c1}{c1}{c1}{c2}{c2}{c2}",
            ]
        return random.choice(patterns)

    else:
        c = random.choice(letters)
        d = random.choice(digits)

        if length == 5:
            patterns = [
                f"{c}{c}{d}{d}{d}",
                f"{c}{d}{c}{d}{c}",
                f"{c}{c}{c}{d}{c}",
                f"{c}{c}{c}{c}{d}",
                f"{c}{d}{d}{d}{d}",
            ]
        elif length == 6:
            patterns = [
                f"{c}{c}{d}{c}{c}{d}",
                f"{c}{c}{c}{d}{d}{d}",
                f"{c}{d}{c}{d}{c}{d}",
                f"{c}{c}{d}{d}{c}{c}",
                f"{c}{c}{c}{c}{c}{d}",
            ]
        else:
            patterns = [
                f"{c}{c}{d}{d}{c}{c}{d}",
                f"{c}{c}{c}{d}{c}{c}{c}",
                f"{c}{c}{c}{c}{c}{c}{d}",
                f"{c}{c}{c}{c}{d}{d}{d}",
                f"{c}{d}{c}{d}{c}{d}{c}",
            ]
        return random.choice(patterns)


async def check_fragment_status(session, username):
    """
    يفحص اليوزر على Fragment ويرجّع حالته (Status):
    - For Sale (مع السعر)
    - Auction (مع السعر)
    - Sold (مباع)
    - Unknown (غير معروف / غير معروض)
    """
    url = f"https://fragment.com/username/{username}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        async with session.get(url, headers=headers, timeout=12) as response:
            if response.status != 200:
                return {"username": username, "status": "Unknown", "price": None, "url": url}

            html = await response.text()
            soup = BeautifulSoup(html, "html.parser")

            status_el = soup.find("span", class_="tm-section-header-status")
            if not status_el:
                return {"username": username, "status": "Unknown", "price": None, "url": url}

            status_text = status_el.get_text(strip=True).lower()

            price_val = None
            price_el = soup.find("div", class_="table-cell-value tm-value icon-before icon-ton")
            if price_el:
                try:
                    price_val = float(price_el.get_text(strip=True).replace(",", "").strip())
                except ValueError:
                    price_val = None

            if "for sale" in status_text:
                return {"username": username, "status": "For Sale", "price": price_val, "url": url}
            elif "auction" in status_text:
                return {"username": username, "status": "Auction", "price": price_val, "url": url}
            elif "sold" in status_text or "taken" in status_text:
                return {"username": username, "status": "Sold", "price": None, "url": url}
            else:
                return {"username": username, "status": "Unknown", "price": None, "url": url}

    except Exception:
        return {"username": username, "status": "Unknown", "price": None, "url": url}


def get_control_keyboard():
    """أزرار التحكم الشفافة"""
    status_text = "🟢 شغال" if is_running else "🔴 متوقف"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("▶️ تشغيل الفحص", callback_data="start_hunt"),
                InlineKeyboardButton("⏹ إيقاف الفحص", callback_data="stop_hunt"),
            ],
            [
                InlineKeyboardButton(
                    f"الحالة: {status_text} | المفحوص: {checked_count}",
                    callback_data="refresh_stats",
                )
            ],
        ]
    )


def in_flood_cooldown() -> bool:
    """التحقق هل التوكن حالياً تحت فترة Flood Control"""
    return asyncio.get_event_loop().time() < flood_until_time


def handle_flood_error(err: RetryAfter):
    """تحديث وقت الانتظار عند ظهور RetryAfter من تيليجرام"""
    global flood_until_time, live_msg_id
    wait_sec = float(err.retry_after) + 3.0
    flood_until_time = asyncio.get_event_loop().time() + wait_sec
    live_msg_id = None
    log(f"[FloodControl] Waiting {wait_sec:.1f}s due to RetryAfter...")


async def safe_send_message(application: Application, chat_id: int, text: str, reply_markup=None):
    """إرسال رسالة مع معالجة RetryAfter بدون إيقاف الفحص"""
    if in_flood_cooldown():
        return None
    try:
        return await application.bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode="Markdown",
            disable_web_page_preview=True,
            reply_markup=reply_markup,
        )
    except RetryAfter as err:
        handle_flood_error(err)
    except TelegramError as err:
        log(f"[TelegramError on send]: {err}")
    return None


async def safe_pin_message(application: Application, chat_id: int, message_id: int):
    """تثبيت رسالة بأمان مع معالجة Flood Control وأخطاء الصلاحيات"""
    if in_flood_cooldown():
        return
    try:
        await application.bot.pin_chat_message(
            chat_id=chat_id,
            message_id=message_id,
            disable_notification=True,
        )
    except RetryAfter as err:
        handle_flood_error(err)
    except TelegramError as err:
        log(f"[TelegramError on pin]: {err}")


async def update_live_feed(application: Application, info: dict):
    """تحديث رسالة الفحص المباشر بفاصل زمني مريح لتجنب Flood Control"""
    global live_msg_id, last_edit_time, active_chat_id

    if not active_chat_id or in_flood_cooldown():
        return

    now = asyncio.get_event_loop().time()
    if now - last_edit_time < LIVE_EDIT_INTERVAL:
        return

    status = info["status"]
    price_line = f"💎 **Price:** `{info['price']} TON`\n" if info["price"] is not None else ""
    text = (
        "⚡ **LIVE SCANNER**\n\n"
        f"👤 **User:** `@{info['username']}`\n"
        f"📌 **Status:** `{status}`\n"
        f"{price_line}"
        f"🔍 **Checked:** `{checked_count}`\n"
        f"🔗 **Link:** [Open on Fragment]({info['url']})"
    )

    try:
        if live_msg_id is None:
            msg = await safe_send_message(application, active_chat_id, text)
            if msg:
                live_msg_id = msg.message_id
                last_edit_time = now
        else:
            await application.bot.edit_message_text(
                chat_id=active_chat_id,
                message_id=live_msg_id,
                text=text,
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
            last_edit_time = now
    except RetryAfter as err:
        handle_flood_error(err)
    except TelegramError:
        live_msg_id = None


async def hunter_loop(application: Application):
    """حلقة الفحص في الخلفية بدون تكرار، وتثبيت اليوزرات المتاحة الأقل من 100 TON فقط"""
    global is_running, checked_count, found_count, active_chat_id, checked_usernames

    session_scans = 0
    async with aiohttp.ClientSession() as session:
        while True:
            if is_running and active_chat_id:
                username = generate_username()

                if username in checked_usernames:
                    await asyncio.sleep(0.05)
                    continue

                checked_usernames.add(username)
                save_checked_username(username)
                checked_count += 1
                session_scans += 1

                info = await check_fragment_status(session, username)
                await update_live_feed(application, info)

                if info["status"] in ("For Sale", "Auction") and info["price"] is not None:
                    found_count += 1
                    price = info["price"]
                    save_found_username(username, info["status"], price, info["url"])

                    is_under_100 = price < PIN_MAX_PRICE_TON
                    pin_note = "📌 **Pinned (< 100 TON)**\n" if is_under_100 else ""

                    caption = (
                        "💎 **AVAILABLE**\n\n"
                        f"{pin_note}"
                        f"👤 **User:** `@{info['username']}`\n"
                        f"💎 **Price:** `{price} TON` ({info['status']})\n"
                        f"🔍 **Checked:** `{checked_count}`\n"
                        f"🔗 **Link:** [Open on Fragment]({info['url']})"
                    )

                    sent_msg = await safe_send_message(application, active_chat_id, caption)
                    if sent_msg and is_under_100:
                        await safe_pin_message(application, active_chat_id, sent_msg.message_id)

                if session_scans % BATCH_REST_EVERY == 0:
                    await asyncio.sleep(BATCH_REST_SECONDS)
                else:
                    await asyncio.sleep(SCAN_DELAY)
            else:
                await asyncio.sleep(1)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id if update.effective_user else None
    log(f"Received /start from user_id={user_id}, ADMIN_ID={ADMIN_ID}")
    if user_id != ADMIN_ID:
        return

    global active_chat_id, live_msg_id
    active_chat_id = update.effective_chat.id
    save_active_chat_id(active_chat_id)
    live_msg_id = None

    await safe_send_message(
        context.application,
        active_chat_id,
        "🤖 **Fragment Live Hunter**\n"
        "• وضع الفحص: **بدون تكرار**\n"
        "• التثبيت التلقائي: **لليوزرات المتاحة الأقل من 100 TON فقط**\n"
        "• تحكم من الأزرار أدناه:",
        reply_markup=get_control_keyboard(),
    )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global is_running, active_chat_id
    query = update.callback_query

    if query.from_user.id != ADMIN_ID:
        await query.answer("⛔ غير مصرح لك.", show_alert=True)
        return

    active_chat_id = query.message.chat_id
    save_active_chat_id(active_chat_id)

    try:
        if query.data == "start_hunt":
            is_running = True
            await query.answer("✅ تم تشغيل الفحص")
            await query.edit_message_reply_markup(reply_markup=get_control_keyboard())

        elif query.data == "stop_hunt":
            is_running = False
            await query.answer("⏹ تم إيقاف الفحص")
            await query.edit_message_reply_markup(reply_markup=get_control_keyboard())

        elif query.data == "refresh_stats":
            await query.answer(
                f"المفحوص: {checked_count} | المتاح: {found_count}",
                show_alert=True,
            )
            await query.edit_message_reply_markup(reply_markup=get_control_keyboard())
    except RetryAfter as err:
        handle_flood_error(err)
    except TelegramError:
        pass


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    """معالجة الأخطاء العامة بدون إسقاط البوت فوراً عند Conflict"""
    err = context.error
    if isinstance(err, Conflict):
        log("[Conflict] Another getUpdates instance is active; retrying...")
        return
    if isinstance(err, RetryAfter):
        handle_flood_error(err)
        return
    log(f"[Error] {err}")


async def post_init(application: Application):
    global hunter_task
    load_active_chat_id()
    load_checked_usernames()
    log(f"Loaded {checked_count} checked usernames. active_chat_id={active_chat_id}")
    if hunter_task is None or hunter_task.done():
        hunter_task = asyncio.create_task(hunter_loop(application))


def main():
    load_active_chat_id()
    load_checked_usernames()
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_error_handler(error_handler)

    log("Bot is running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

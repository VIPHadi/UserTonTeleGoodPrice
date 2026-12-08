import os
import random
import string
import asyncio
import aiohttp
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

# ================= الإعدادات الأساسية =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "ضع_توكن_البوت_هنا")
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))

# أي يوزر (For Sale أو Auction) سعره <= هذا الرقم بالتون يتم تثبيته فوراً بالمحادثة
MAX_CHEAP_PRICE = float(os.getenv("MAX_CHEAP_PRICE", "100.0"))

# حالة الفحص والعدادات
is_running = False
checked_count = 0
found_count = 0
active_chat_id = None
live_msg_id = None
hunter_task = None
last_edit_time = 0.0
# ======================================================


def generate_username():
    """
    توليد يوزرات خماسية وسداسية وسباعية تبدأ دائماً بحرف (بدون أي رقم بالبداية):
    1. حرفين متكررين (مثل: hwhhw, hhwhw, whhwh, hhwhwh, hhwhwhw)
    2. حروف + أرقام بالوسط أو النهاية فقط (مثل: yy7yy7, yy777, yy77yy7, yyyyyy7)
    """
    letters = string.ascii_lowercase
    digits = string.digits
    length = random.choice([5, 6, 7])
    mode = random.choice(["letters_only", "letters_digits", "letters_digits"])

    if mode == "letters_only":
        c1, c2 = random.sample(letters, 2)
        if length == 5:
            patterns = [
                f"{c1}{c2}{c1}{c1}{c2}",  # hwhhw
                f"{c1}{c1}{c2}{c1}{c2}",  # hhwhw
                f"{c2}{c1}{c1}{c2}{c1}",  # whhwh
                f"{c1}{c1}{c1}{c2}{c2}",  # hhhww
                f"{c1}{c2}{c2}{c2}{c1}",  # hwwwh
            ]
        elif length == 6:
            patterns = [
                f"{c1}{c1}{c2}{c1}{c2}{c1}",  # hhwhwh
                f"{c1}{c1}{c1}{c2}{c1}{c1}",  # kkkmkk
                f"{c1}{c1}{c1}{c2}{c2}{c2}",  # hhhwww
                f"{c1}{c2}{c1}{c2}{c1}{c2}",  # hwhwhw
            ]
        else:  # length == 7
            patterns = [
                f"{c1}{c1}{c2}{c1}{c2}{c1}{c2}",  # hhwhwhw
                f"{c1}{c1}{c1}{c1}{c1}{c1}{c2}",  # xxxxxxy
                f"{c1}{c1}{c1}{c2}{c1}{c1}{c1}",  # xxxwxxx
                f"{c1}{c1}{c1}{c1}{c2}{c2}{c2}",  # xxxxwww
            ]
        return random.choice(patterns)

    else:
        # يبدأ بحرف دائماً (c) والأرقام (d) بالوسط أو النهاية فقط
        c = random.choice(letters)
        d = random.choice(digits)

        if length == 5:
            patterns = [
                f"{c}{c}{d}{d}{d}",      # yy777
                f"{c}{d}{c}{d}{c}",      # y7y7y
                f"{c}{c}{c}{d}{c}",      # yyy7y
                f"{c}{c}{c}{c}{d}",      # yyyy7
                f"{c}{d}{d}{d}{d}",      # y7777
            ]
        elif length == 6:
            patterns = [
                f"{c}{c}{d}{c}{c}{d}",    # yy7yy7
                f"{c}{c}{c}{d}{d}{d}",    # yyy777
                f"{c}{d}{c}{d}{c}{d}",    # y7y7y7
                f"{c}{c}{d}{d}{c}{c}",    # yy77yy
                f"{c}{c}{c}{c}{c}{d}",    # yyyyy7
            ]
        else:  # length == 7
            patterns = [
                f"{c}{c}{d}{d}{c}{c}{d}",  # yy77yy7
                f"{c}{c}{c}{d}{c}{c}{c}",  # yyy7yyy
                f"{c}{c}{c}{c}{c}{c}{d}",  # yyyyyy7
                f"{c}{c}{c}{c}{d}{d}{d}",  # yyyy777
                f"{c}{d}{c}{d}{c}{d}{c}",  # y7y7y7y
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
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    try:
        async with session.get(url, headers=headers, timeout=8) as response:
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
                return {"username": username, "status": "Sold", "price": price_val, "url": url}
            else:
                return {"username": username, "status": "Unknown", "price": price_val, "url": url}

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


async def update_live_feed(application: Application, info: dict):
    """تحديث رسالة الفحص المباشر لعرض آخر يوزر وحالته"""
    global live_msg_id, last_edit_time, active_chat_id

    if not active_chat_id:
        return

    now = asyncio.get_event_loop().time()
    if now - last_edit_time < 1.2:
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
            msg = await application.bot.send_message(
                chat_id=active_chat_id,
                text=text,
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
            live_msg_id = msg.message_id
        else:
            await application.bot.edit_message_text(
                chat_id=active_chat_id,
                message_id=live_msg_id,
                text=text,
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
        last_edit_time = now
    except Exception:
        pass


async def hunter_loop(application: Application):
    """حلقة الفحص في الخلفية"""
    global is_running, checked_count, found_count, active_chat_id

    seen_usernames = set()

    async with aiohttp.ClientSession() as session:
        while True:
            if is_running and active_chat_id:
                username = generate_username()
                if username in seen_usernames:
                    await asyncio.sleep(0.05)
                    continue

                seen_usernames.add(username)
                if len(seen_usernames) > 10000:
                    seen_usernames.clear()

                checked_count += 1
                info = await check_fragment_status(session, username)

                await update_live_feed(application, info)

                if info["status"] in ("For Sale", "Auction") and info["price"] is not None:
                    found_count += 1
                    price = info["price"]
                    is_cheap = price <= MAX_CHEAP_PRICE

                    header = "🔥 CHEAP DEAL!" if is_cheap else "💎 AVAILABLE"
                    caption = (
                        f"{header}\n\n"
                        f"👤 **User:** `@{info['username']}`\n"
                        f"💎 **Price:** `{price} TON` ({info['status']})\n"
                        f"🔍 **Checked:** `{checked_count}`\n"
                        f"🔗 **Link:** [Open on Fragment]({info['url']})"
                    )

                    try:
                        sent_msg = await application.bot.send_message(
                            chat_id=active_chat_id,
                            text=caption,
                            parse_mode="Markdown",
                            disable_web_page_preview=True,
                        )

                        if is_cheap:
                            try:
                                await application.bot.pin_chat_message(
                                    chat_id=active_chat_id,
                                    message_id=sent_msg.message_id,
                                    disable_notification=False,
                                )
                            except Exception:
                                pass
                    except Exception:
                        pass

                await asyncio.sleep(0.3)
            else:
                await asyncio.sleep(1)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    global active_chat_id, live_msg_id
    active_chat_id = update.effective_chat.id
    live_msg_id = None

    await update.message.reply_text(
        "🤖 **Fragment Live Hunter**\n"
        f"• حد التثبيت التلقائي: **`{MAX_CHEAP_PRICE} TON`** أو أقل\n"
        "• تحكم من الأزرار أدناه:",
        reply_markup=get_control_keyboard(),
        parse_mode="Markdown",
    )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global is_running, active_chat_id
    query = update.callback_query

    if query.from_user.id != ADMIN_ID:
        await query.answer("⛔ غير مصرح لك.", show_alert=True)
        return

    active_chat_id = query.message.chat_id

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


async def post_init(application: Application):
    global hunter_task
    if hunter_task is None or hunter_task.done():
        hunter_task = asyncio.create_task(hunter_loop(application))


def main():
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CallbackQueryHandler(button_handler))

    print("Bot is running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

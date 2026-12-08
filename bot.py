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
hunter_task = None
# ======================================================


def generate_username():
    """
    توليد يوزرات من حرفين فقط (c1 و c2) بدون أي حرف ثالث عشوائي:
    - خماسي بأنماط متناظرة/متكررة مثل: hwhhw, hhwhw, whhwh, hhhww, wwhhh
    - سداسي بحرفين مثل: hhwhwh, whhwhw, kkkmkk, hhhwww
    - سباعي بحرفين مثل: hhwhwhw, whhwhwh, xxxxxxy
    """
    c1, c2 = random.sample(string.ascii_lowercase, 2)
    length = random.choice([5, 6, 7])

    if length == 5:
        patterns_5 = [
            f"{c1}{c2}{c1}{c1}{c2}",  # hwhhw
            f"{c1}{c1}{c2}{c1}{c2}",  # hhwhw
            f"{c2}{c1}{c1}{c2}{c1}",  # whhwh
            f"{c1}{c1}{c1}{c2}{c2}",  # hhhww
            f"{c2}{c2}{c1}{c1}{c1}",  # wwhhh
            f"{c1}{c2}{c2}{c2}{c1}",  # hwwwh
            f"{c2}{c1}{c1}{c1}{c2}",  # whhhw
        ]
        return random.choice(patterns_5)

    elif length == 6:
        patterns_6 = [
            f"{c1}{c1}{c2}{c1}{c2}{c1}",  # hhwhwh
            f"{c2}{c1}{c1}{c2}{c1}{c2}",  # whhwhw
            f"{c1}{c1}{c1}{c2}{c1}{c1}",  # kkkmkk
            f"{c1}{c1}{c1}{c2}{c2}{c2}",  # hhhwww
            f"{c1}{c2}{c1}{c2}{c1}{c2}",  # hwhwhw
        ]
        return random.choice(patterns_6)

    else:  # length == 7
        patterns_7 = [
            f"{c1}{c1}{c2}{c1}{c2}{c1}{c2}",  # hhwhwhw
            f"{c2}{c1}{c1}{c2}{c1}{c2}{c1}",  # whhwhwh
            f"{c1}{c1}{c1}{c1}{c1}{c1}{c2}",  # xxxxxxy
            f"{c2}{c1}{c1}{c1}{c1}{c1}{c1}",  # yxxxxxx
            f"{c1}{c1}{c1}{c2}{c1}{c1}{c1}",  # xxxwxxx
        ]
        return random.choice(patterns_7)


async def check_fragment_listing(session, username):
    """يفحص اليوزر على Fragment ويرجّع بياناته إذا كان For Sale أو Auction"""
    url = f"https://fragment.com/username/{username}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    try:
        async with session.get(url, headers=headers, timeout=8) as response:
            if response.status != 200:
                return None

            html = await response.text()
            soup = BeautifulSoup(html, "html.parser")

            status_el = soup.find("span", class_="tm-section-header-status")
            if not status_el:
                return None

            status_text = status_el.get_text(strip=True).lower()

            if "for sale" in status_text:
                status_label = "For Sale"
            elif "auction" in status_text:
                status_label = "Auction"
            else:
                return None

            price_el = soup.find("div", class_="table-cell-value tm-value icon-before icon-ton")
            if not price_el:
                return None

            price_str = price_el.get_text(strip=True).replace(",", "").strip()
            price = float(price_str)

            return {
                "username": username,
                "price": price,
                "status": status_label,
                "url": url,
            }
    except Exception:
        return None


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
                result = await check_fragment_listing(session, username)

                if result:
                    found_count += 1
                    price = result["price"]
                    is_cheap = price <= MAX_CHEAP_PRICE

                    header = "🔥 CHEAP DEAL!" if is_cheap else "💎 AVAILABLE"
                    caption = (
                        f"{header}\n\n"
                        f"👤 **User:** `@{result['username']}`\n"
                        f"💎 **Price:** `{price} TON` ({result['status']})\n"
                        f"🔍 **Checked:** `{checked_count}`\n"
                        f"🔗 **Link:** [Open on Fragment]({result['url']})"
                    )

                    try:
                        sent_msg = await application.bot.send_message(
                            chat_id=active_chat_id,
                            text=caption,
                            parse_mode="Markdown",
                            disable_web_page_preview=True,
                        )

                        # تثبيت فوري إذا كان السعر <= MAX_CHEAP_PRICE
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

                await asyncio.sleep(0.25)
            else:
                await asyncio.sleep(1)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    global active_chat_id
    active_chat_id = update.effective_chat.id

    await update.message.reply_text(
        "🤖 **Fragment Hunter (For Sale & Auction)**\n"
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

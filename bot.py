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
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))  # ضع ايدي حسابك هنا

# الحد الأقصى للسعر بالتون حتى يعتبر اليوزر "رخيص" ويتم تثبيته تلقائياً
MAX_CHEAP_PRICE = 100.0  # يمكنك تغييره (مثلاً 10 أو 20 TON)

# متغيرات حالة الفحص
is_running = False
checked_count = 0
found_count = 0
active_chat_id = None
# ======================================================


def generate_username():
    """
    توليد يوزرات مطابقة للأنماط المطلوبة:
    1. خماسي باختلاف حرف واحد أو حرفين (مثل yyyyky أو msmmm)
    2. سداسي باختلاف حرف واحد (مثل kkkmkk)
    3. سباعي باختلاف حرف واحد (مثل aaaaaab)
    """
    letters = string.ascii_lowercase
    pattern_type = random.choice(["5_diff1", "5_diff2", "6_diff1", "7_diff1"])

    if pattern_type == "5_diff1":
        # خماسي اختلاف حرف واحد (مثال: msmmm)
        c1, c2 = random.sample(letters, 2)
        arr = [c1] * 5
        arr[random.randint(0, 4)] = c2
        return "".join(arr)

    elif pattern_type == "5_diff2":
        # خماسي اختلاف حرفين (مثال: abaaa أو abcbb)
        c1, c2, c3 = random.sample(letters, 3)
        arr = [c1] * 5
        pos1, pos2 = random.sample(range(5), 2)
        arr[pos1] = c2
        arr[pos2] = c3
        return "".join(arr)

    elif pattern_type == "6_diff1":
        # سداسي اختلاف حرف واحد (مثال: kkkmkk)
        c1, c2 = random.sample(letters, 2)
        arr = [c1] * 6
        arr[random.randint(0, 5)] = c2
        return "".join(arr)

    elif pattern_type == "7_diff1":
        # سباعي اختلاف حرف واحد (مثال: xxxxxxy)
        c1, c2 = random.sample(letters, 2)
        arr = [c1] * 7
        arr[random.randint(0, 6)] = c2
        return "".join(arr)


async def check_fragment(session, username):
    """فحص اليوزر على منصة Fragment وجلب السعر والحالة"""
    url = f"https://fragment.com/username/{username}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        async with session.get(url, headers=headers, timeout=10) as response:
            if response.status != 200:
                return None

            html = await response.text()
            soup = BeautifulSoup(html, "html.parser")

            # البحث عن حالة اليوزر (متاح للبيع / مزاد / مباع)
            status_el = soup.find("span", class_="tm-section-header-status")
            if not status_el:
                return None

            status_text = status_el.get_text(strip=True).lower()

            # نهتم فقط باليوزرات المعروضة للبيع المباشر أو في المزاد المفتوح
            if "for sale" in status_text or "on auction" in status_text:
                price_el = soup.find("div", class_="table-cell-value tm-value icon-before icon-ton")
                if price_el:
                    price_str = price_el.get_text(strip=True).replace(",", "")
                    try:
                        price = float(price_str)
                        return {
                            "username": username,
                            "price": price,
                            "status": "For Sale" if "for sale" in status_text else "Auction",
                            "url": url,
                        }
                    except ValueError:
                        return None
    except Exception:
        return None
    return None


def get_control_keyboard():
    """إنشاء أزرار التحكم الشفافة"""
    status_icon = "🟢 شغال" if is_running else "🔴 متوقف"
    keyboard = [
        [
            InlineKeyboardButton("▶️ تشغيل الفحص", callback_data="start_hunt"),
            InlineKeyboardButton("⏹ إيقاف الفحص", callback_data="stop_hunt"),
        ],
        [
            InlineKeyboardButton(f"الحالة: {status_icon} | المفحوص: {checked_count}", callback_data="stats")
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


async def hunter_loop(application: Application):
    """حلقة الفحص المستمرة في الخلفية"""
    global is_running, checked_count, found_count, active_chat_id

    async with aiohttp.ClientSession() as session:
        while True:
            if is_running and active_chat_id:
                username = generate_username()
                checked_count += 1
                result = await check_fragment(session, username)

                if result:
                    found_count += 1
                    price = result["price"]
                    is_cheap = price <= MAX_CHEAP_PRICE
                    tag = "🔥 CHEAP DEAL!" if is_cheap else "💎 AVAILABLE"

                    # الكليشة الإنكليزية المختصرة حسب طلبك
                    caption = (
                        f"{tag}\n\n"
                        f"👤 **User:** `@{result['username']}`\n"
                        f"💎 **Price:** `{price} TON` ({result['status']})\n"
                        f"🔍 **Checked:** `{checked_count}`\n"
                        f"🔗 **Link:** [Open on Fragment]({result['url']})"
                    )

                    sent_msg = await application.bot.send_message(
                        chat_id=active_chat_id,
                        text=caption,
                        parse_mode="Markdown",
                        disable_web_page_preview=True,
                    )

                    # تثبيت الرسالة تلقائياً إذا كان السعر رخيصاً ويسوى الشراء
                    if is_cheap:
                        try:
                            await application.bot.pin_chat_message(
                                chat_id=active_chat_id,
                                message_id=sent_msg.message_id,
                                disable_notification=False,
                            )
                        except Exception:
                            pass

                # تأخير بسيط (0.8 ثانية) لتجنب حظر الـ IP من Fragment
                await asyncio.sleep(0.8)
            else:
                await asyncio.sleep(1)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """أمر /start لإظهار لوحة التحكم"""
    if update.effective_user.id != ADMIN_ID:
        return

    global active_chat_id
    active_chat_id = update.effective_chat.id

    await update.message.reply_text(
        "🤖 **Fragment Username Hunter**\n"
        f"• الحد الأقصى للسعر الرخيص للتثبيت: `{MAX_CHEAP_PRICE} TON`\n"
        "• تحكم بالبوت من الأزرار أدناه:",
        reply_markup=get_control_keyboard(),
        parse_mode="Markdown",
    )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """التعامل مع ضغطات الأزرار الشفافة"""
    global is_running, active_chat_id
    query = update.callback_query

    if query.from_user.id != ADMIN_ID:
        await query.answer("⛔ غير مصرح لك باستخدام البوت.", show_alert=True)
        return

    active_chat_id = query.message.chat_id

    if query.data == "start_hunt":
        if is_running:
            await query.answer("البوت يعمل بالفعل!", show_alert=False)
        else:
            is_running = True
            await query.answer("✅ تم تشغيل الفحص!")
            await query.edit_message_reply_markup(reply_markup=get_control_keyboard())

    elif query.data == "stop_hunt":
        if not is_running:
            await query.answer("البوت متوقف بالفعل!", show_alert=False)
        else:
            is_running = False
            await query.answer("⏹ تم إيقاف الفحص!")
            await query.edit_message_reply_markup(reply_markup=get_control_keyboard())

    elif query.data == "stats":
        await query.answer(f"تم فحص {checked_count} يوزر | المتاح: {found_count}", show_alert=True)
        await query.edit_message_reply_markup(reply_markup=get_control_keyboard())


async def post_init(application: Application):
    """تشغيل حلقة الفحص عند إقلاع البوت"""
    asyncio.create_task(hunter_loop(application))


def main():
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CallbackQueryHandler(button_handler))

    print("Bot is running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

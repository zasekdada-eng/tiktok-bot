import logging
import json
import os
import asyncio
from datetime import datetime, date
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)

# ─── НАСТРОЙКИ ────────────────────────────────────────────────────────────────
BOT_TOKEN = "8918679365:AAFMcPlx42VQ_wxd_8WcbOzfnkOOfQtnhKQ"
ADMIN_ID = 8197197463
PHOTOS_CHANNEL_ID = -1003907521717          # «Фото клиентов»
REVIEWS_CHANNEL_USERNAME = "@sunrisse4u"
REVIEWS_CHANNEL_LINK = "https://t.me/sunrisse4u"
DB_FILE = "users.json"
PHOTOS_REQUIRED = 100                       # сколько фото нужно набрать
ALBUM_COLLECT_SECONDS = 1.5                 # задержка сбора пачки фото
# ──────────────────────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ─── БД ───────────────────────────────────────────────────────────────────────

def load_db() -> dict:
    if os.path.exists(DB_FILE):
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"users": {}, "msg_to_user": {}, "promo_photos": [], "promo_video": None}

def save_db(db: dict):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

def get_user(user_id: int) -> dict:
    db = load_db()
    uid = str(user_id)
    if uid not in db["users"]:
        db["users"][uid] = {
            "approved_photos": 0,
            "banned": False,
            "waiting_photo": False,
            "full_name": "",
            "username": "",
            "joined": str(date.today()),
        }
        save_db(db)
    return db["users"][uid]

def save_user(user_id: int, data: dict):
    db = load_db()
    db["users"][str(user_id)] = data
    save_db(db)

def link_msg_to_user(channel_msg_id: int, user_id: int, photo_count: int = 1):
    db = load_db()
    db["msg_to_user"][str(channel_msg_id)] = {"user_id": user_id, "photo_count": photo_count}
    save_db(db)

def get_user_by_msg(channel_msg_id: int):
    db = load_db()
    return db["msg_to_user"].get(str(channel_msg_id))

def get_promo_photos() -> list:
    db = load_db()
    return db.get("promo_photos", [])

def add_promo_photo(file_id: str):
    db = load_db()
    if "promo_photos" not in db:
        db["promo_photos"] = []
    db["promo_photos"].append(file_id)
    save_db(db)

def clear_promo_photos():
    db = load_db()
    db["promo_photos"] = []
    save_db(db)

def get_promo_video() -> str | None:
    db = load_db()
    return db.get("promo_video")

def set_promo_video(file_id: str):
    db = load_db()
    db["promo_video"] = file_id
    save_db(db)

def clear_promo_video():
    db = load_db()
    db["promo_video"] = None
    save_db(db)

# ─── БУФЕР АЛЬБОМОВ ───────────────────────────────────────────────────────────
album_buffer: dict[int, dict] = {}

# ─── ТЕКСТЫ ───────────────────────────────────────────────────────────────────

WELCOME_TEXT = (
    "👋 Привет! Твой айфон заблокирован или же под угрозой блокировки? Не беда.\n\n"
    "Это задание для TikTok. Здесь ты найдёшь всё необходимое чтобы спасти свой айфон от превращения в кирпич.\n"
    "Следуй инструкции и получи данные для выхода из iCloud\n\n"
    "Выбери, что тебя интересует 👇"
)

FAQ_TEXT = (
    "❓ <b>Часто задаваемые вопросы</b>\n\n"
    "<b>Что нужно сделать?</b>\n"
    "Выполнить простое задание в TikTok — найти нужный контент и оставить комментарий.\n\n"
    "<b>Сколько времени займёт?</b>\n"
    "Зависит от вашего желания и упорства. Примерное время на выполнение - 30 минут.\n\n"
    "<b>Что я получу?</b>\n"
    "После отправки 100 скриншотов бот отправит вам данные (почту+пароль) от iCloud, на котором находится ваш Айфон.\n\n"
    "<b>Сложно ли это?</b>\n"
    "Нет, всё очень просто. Полная инструкция — в разделе «Инструкция».\n\n"
    "💡 Нажми кнопку ниже, чтобы увидеть шаги 👇"
)

SUBSCRIBE_TEXT = (
    "Перед получением инструкции — один шаг:\n\n"
    "👇 Подпишись на наш канал. После подписки нажми кнопку <b>«✅ Готово»</b> — "
    "и мы сразу отправим тебе полную инструкцию."
)

MANUAL_TEXT = (
    "📋 <b>Инструкция по рассылке:</b>\n\n"
    "<b>1. Поиск и комментирование</b>\n"
    '— Найдите в TikTok через поиск запрос "скачать нулс на айфон"\n'
    "— Откройте самое свежее (актуальное) видео из результатов\n"
    "— Оставьте комментарий с 3-4 картинками на каждое видео\n"
    "— Важно: картинки рассылаем только в ответы другим людям в комментариях\n\n"
    "<b>2. Взаимодействие с контентом</b>\n"
    "— Поставьте лайк своему собственному комментарию с картинками\n"
    "— Найдите другие аккаунты, у которых похожие картинки\n"
    "— Поставьте лайки их комментариям и картинкам тоже\n\n"
    "<b>3. Проверка видимости</b>\n"
    "— Используйте другое устройство или аккаунт\n"
    "— Проверьте, видны ли ваши комментарии для других пользователей\n"
    "— Сделайте скриншот как доказательство\n\n"
    "<b>4. Отправка скриншотов (100)</b>\n"
    "— Загрузите 100 скриншотов через кнопку ниже 📸\n\n"
    "<b>4. Отправка скриншотов (100)\n"
    "— Получите разблокировку айфона за свой заслуженный труд. Бот автоматически отправит вам данные для выхода из Айклауда.</b>"
)

NOT_SUBSCRIBED_TEXT = (
    "⚠️ Похоже, ты ещё не подписался на канал.\n\n"
    "Подпишись по кнопке ниже и нажми <b>«✅ Готово»</b> снова."
)

BANNED_TEXT = "🚫 Ты заблокирован и не можешь использовать бота."

PROMO_AFTER_TEXT = (
    "⬆️ <b>Установите все эти фото для рассылки.</b>\n\n"
    "Отправляйте каждое фото по порядку в комментарии TikTok, "
    "пока не наберёте <b>100 скринов</b> в сумме.\n\n"
    "Когда будете готовы — нажмите «📸 Отправить фото» и загружайте скриншоты."
)

REJECT_REASONS = [
    "Вы не ставите лайки на свои комментарии",
    "Вы не ставите лайки другим пользователям с похожими фото",
    "Фото не видно в комметариях. Ваш аккаунт в теневом бане - для этого смените аккаунт в TikTok и попробуйте еще раз",
    "Слишком много повторяющихся фото. Отправляйте каждый раз разные фото",
    "Фото уже было засчитано ранее",
]

# ─── КЛАВИАТУРЫ ───────────────────────────────────────────────────────────────

def main_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❓ Частые вопросы", callback_data="faq")],
        [InlineKeyboardButton("📋 Инструкция", callback_data="subscribe_step")],
    ])

def subscribe_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Подписаться на канал", url=REVIEWS_CHANNEL_LINK)],
        [InlineKeyboardButton("✅ Готово", callback_data="check_sub")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="start")],
    ])

def manual_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎬 Показать видео-инструкцию рассылки", callback_data="send_promo_video")],
        [InlineKeyboardButton("🖼 Фото для рассылки", callback_data="send_promo_photos")],
        [InlineKeyboardButton("📸 Отправить фото", callback_data="enter_photo_mode")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="start")],
    ])

def photo_mode_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("◀️ Назад", callback_data="exit_photo_mode")],
    ])

def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 Инструкция", callback_data="subscribe_step")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="start")],
    ])

def reject_reasons_keyboard(user_id: int):
    buttons = [
        [InlineKeyboardButton(r, callback_data=f"rr:{user_id}:{i}")]
        for i, r in enumerate(REJECT_REASONS)
    ]
    return InlineKeyboardMarkup(buttons)

# ─── ОТПРАВКА ПРОМО-ФОТО ПОЛЬЗОВАТЕЛЮ ────────────────────────────────────────

async def send_promo_photos_to_user(user_id: int, context: ContextTypes.DEFAULT_TYPE):
    """Отправляет сохранённые промо-фото пользователю альбомом(и)."""
    file_ids = get_promo_photos()
    if not file_ids:
        await context.bot.send_message(
            chat_id=user_id,
            text="⚠️ Фото для рассылки ещё не загружены. Попробуй позже.",
        )
        return

    # Разбиваем на чанки по 10
    chunks = [file_ids[i:i+10] for i in range(0, len(file_ids), 10)]
    for chunk in chunks:
        media = [InputMediaPhoto(media=fid) for fid in chunk]
        try:
            await context.bot.send_media_group(chat_id=user_id, media=media)
        except Exception as e:
            logger.error(f"Ошибка отправки промо-фото пользователю {user_id}: {e}")
            await context.bot.send_message(
                chat_id=user_id,
                text="⚠️ Ошибка при отправке фото. Попробуй ещё раз.",
            )
            return

    # Текст после альбома
    await context.bot.send_message(
        chat_id=user_id,
        text=PROMO_AFTER_TEXT,
        parse_mode="HTML",
        reply_markup=manual_keyboard(),
    )

# ─── ОТПРАВКА АЛЬБОМА В КАНАЛ ─────────────────────────────────────────────────

async def flush_album(user_id: int, context: ContextTypes.DEFAULT_TYPE):
    """Собирает накопленные file_id и отправляет альбомом в канал."""
    await asyncio.sleep(ALBUM_COLLECT_SECONDS)

    buf = album_buffer.pop(user_id, None)
    if not buf:
        return

    file_ids = buf["file_ids"]
    u = get_user(user_id)
    approved = u.get("approved_photos", 0)
    username = u.get("username") or "нет"
    full_name = u.get("full_name") or str(user_id)

    total_sent = 0
    chunks = [file_ids[i:i+10] for i in range(0, len(file_ids), 10)]

    for chunk_idx, chunk in enumerate(chunks):
        media = []
        for photo_idx, fid in enumerate(chunk):
            if chunk_idx == 0 and photo_idx == 0:
                caption = (
                    f"👤 {full_name} (@{username})\n"
                    f"🆔 {user_id}\n"
                    f"✅ Принято: {approved} | 📸 В пачке: {len(file_ids)}"
                )
                media.append(InputMediaPhoto(media=fid, caption=caption))
            else:
                media.append(InputMediaPhoto(media=fid))
        try:
            await context.bot.send_media_group(chat_id=PHOTOS_CHANNEL_ID, media=media)
            total_sent += len(chunk)
        except Exception as e:
            logger.error(f"Ошибка отправки альбома (chunk {chunk_idx}) от {user_id}: {e}")

    if total_sent == 0:
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text="❌ Ошибка при отправке фото. Попробуй снова.",
                reply_markup=photo_mode_keyboard(),
            )
        except Exception as e:
            logger.error(f"Ошибка уведомления об ошибке пользователю {user_id}: {e}")
        return

    try:
        info_msg = await context.bot.send_message(
            chat_id=PHOTOS_CHANNEL_ID,
            text=(
                f"📸 <b>Пачка фото ({total_sent} шт.)</b>\n"
                f"👤 {full_name} (@{username})\n"
                f"🆔 <code>{user_id}</code>\n"
                f"✅ Уже принято: {approved}\n\n"
                f"Ответьте на <b>это</b> сообщение:\n"
                f"/a [комментарий] — принять\n"
                f"/r [комментарий] — отклонить\n"
                f"/b [комментарий] — забанить"
            ),
            parse_mode="HTML",
        )
        link_msg_to_user(info_msg.message_id, user_id, total_sent)
    except Exception as e:
        logger.error(f"Ошибка отправки info-сообщения от {user_id}: {e}")
        return

    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"⌛️ Отправлено на рассмотрение ({total_sent} фото).",
            reply_markup=photo_mode_keyboard(),
        )
    except Exception as e:
        logger.error(f"Ошибка ответа пользователю {user_id}: {e}")

# ─── ХЕНДЛЕРЫ ─────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    u = get_user(user.id)
    if u.get("banned"):
        await update.message.reply_text(BANNED_TEXT)
        return

    u["full_name"] = user.full_name
    u["username"] = user.username or ""
    u["waiting_photo"] = False
    save_user(user.id, u)

    await update.message.reply_text(WELCOME_TEXT, reply_markup=main_keyboard())


async def cmd_setvideo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Только для админа. Напиши /setvideo, затем отправь видео — сохранится как видео-инструкция."""
    if update.effective_user.id != ADMIN_ID:
        return
    context.user_data["waiting_promo_video"] = True
    await update.message.reply_text(
        "🎬 Отправь видео следующим сообщением — оно станет видео-инструкцией рассылки."
    )


async def cmd_clearvideo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Только для админа. Удаляет сохранённое промо-видео."""
    if update.effective_user.id != ADMIN_ID:
        return
    clear_promo_video()
    await update.message.reply_text("🗑 Видео-инструкция удалена.")


async def cmd_addphoto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Только для админа. Отправь фото ОТВЕТОМ на команду /addphoto
    или сначала напиши /addphoto, а потом отправь фото — бот попросит.
    """
    if update.effective_user.id != ADMIN_ID:
        return

    if update.message.reply_to_message and update.message.reply_to_message.photo:
        file_id = update.message.reply_to_message.photo[-1].file_id
        add_promo_photo(file_id)
        total = len(get_promo_photos())
        await update.message.reply_text(f"✅ Фото добавлено. Всего промо-фото: {total}")
    else:
        # Устанавливаем флаг — следующее фото от админа будет добавлено как промо
        context.user_data["waiting_promo"] = True
        await update.message.reply_text(
            "📸 Отправь фото следующим сообщением — оно будет добавлено в промо-альбом."
        )


async def cmd_listphotos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Только для админа. Показывает кол-во промо-фото."""
    if update.effective_user.id != ADMIN_ID:
        return
    total = len(get_promo_photos())
    await update.message.reply_text(f"📊 Промо-фото в базе: {total}")


async def cmd_clearphotos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Только для админа. Очищает все промо-фото."""
    if update.effective_user.id != ADMIN_ID:
        return
    clear_promo_photos()
    await update.message.reply_text("🗑 Все промо-фото удалены.")


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data

    u = get_user(user_id)
    if u.get("banned"):
        await query.edit_message_text(BANNED_TEXT)
        return

    if data == "start":
        u["waiting_photo"] = False
        save_user(user_id, u)
        await query.edit_message_text(WELCOME_TEXT, reply_markup=main_keyboard())

    elif data == "faq":
        await query.edit_message_text(FAQ_TEXT, parse_mode="HTML", reply_markup=back_keyboard())

    elif data == "subscribe_step":
        await query.edit_message_text(SUBSCRIBE_TEXT, parse_mode="HTML", reply_markup=subscribe_keyboard())

    elif data == "check_sub":
        subscribed = False
        try:
            member = await context.bot.get_chat_member(REVIEWS_CHANNEL_USERNAME, user_id)
            subscribed = member.status in ("member", "administrator", "creator")
        except Exception as e:
            logger.error(f"Ошибка проверки подписки {user_id}: {e}")

        if subscribed:
            await query.edit_message_text(MANUAL_TEXT, parse_mode="HTML", reply_markup=manual_keyboard())
        else:
            await query.edit_message_text(NOT_SUBSCRIBED_TEXT, parse_mode="HTML", reply_markup=subscribe_keyboard())

    elif data == "send_promo_video":
        await query.edit_message_reply_markup(reply_markup=None)
        file_id = get_promo_video()
        if not file_id:
            await context.bot.send_message(
                chat_id=user_id,
                text="⚠️ Видео-инструкция ещё не загружена. Попробуй позже.",
                reply_markup=manual_keyboard(),
            )
        else:
            try:
                await context.bot.send_video(
                    chat_id=user_id,
                    video=file_id,
                    caption="🎬 <b>Видео-инструкция по рассылке</b>",
                    parse_mode="HTML",
                )
            except Exception as e:
                logger.error(f"Ошибка отправки промо-видео пользователю {user_id}: {e}")
                await context.bot.send_message(
                    chat_id=user_id,
                    text="⚠️ Ошибка при отправке видео. Попробуй позже.",
                )
            await context.bot.send_message(
                chat_id=user_id,
                text=MANUAL_TEXT,
                parse_mode="HTML",
                reply_markup=manual_keyboard(),
            )

    elif data == "send_promo_photos":
        # Нельзя edit_message для альбома — удаляем кнопки и отправляем фото новыми сообщениями
        await query.edit_message_reply_markup(reply_markup=None)
        await send_promo_photos_to_user(user_id, context)

    elif data == "enter_photo_mode":
        u["waiting_photo"] = True
        save_user(user_id, u)
        approved = u.get("approved_photos", 0)
        remaining = max(0, PHOTOS_REQUIRED - approved)
        text = (
            f"📸 <b>Режим отправки фото</b>\n\n"
            f"Отправь нам скриншоты твоих комментариев в TikTok.\n\n"
            f"✅ Уже принято: <b>{approved}</b>\n"
            f"📌 Осталось: <b>{remaining}</b>\n\n"
            f"Можешь отправлять фото по одному или пачками.\n"
            f"Чтобы выйти — нажми «◀️ Назад»."
        )
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=photo_mode_keyboard())

    elif data == "exit_photo_mode":
        u["waiting_photo"] = False
        save_user(user_id, u)
        await query.edit_message_text(MANUAL_TEXT, parse_mode="HTML", reply_markup=manual_keyboard())

    elif data.startswith("rr:"):
        parts = data.split(":")
        target_id = int(parts[1])
        reason_idx = int(parts[2])
        reason_text = REJECT_REASONS[reason_idx]

        try:
            await context.bot.send_message(
                chat_id=target_id,
                text=(
                    f"❌ <b>Фото не принято</b>\n\n"
                    f"Причина: {reason_text}\n\n"
                    f"Исправь и отправь снова."
                ),
                parse_mode="HTML",
                reply_markup=photo_mode_keyboard(),
            )
            tu = get_user(target_id)
            tu["waiting_photo"] = True
            save_user(target_id, tu)
        except Exception as e:
            logger.error(f"Ошибка отправки причины {target_id}: {e}")

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"❌ Отклонено пользователю {target_id}.\nПричина: {reason_text}"
        )


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = update.effective_user
    u = get_user(user_id)

    # Если админ добавляет промо-фото
    if user_id == ADMIN_ID and context.user_data.get("waiting_promo"):
        context.user_data["waiting_promo"] = False
        file_id = update.message.photo[-1].file_id
        add_promo_photo(file_id)
        total = len(get_promo_photos())
        await update.message.reply_text(
            f"✅ Промо-фото добавлено. Всего в базе: {total}\n\n"
            f"Чтобы добавить ещё — отправь /addphoto и следующее фото."
        )
        return

    if u.get("banned"):
        await update.message.reply_text(BANNED_TEXT)
        return

    if not u.get("waiting_photo"):
        await update.message.reply_text(
            "🤔 Сначала нажми кнопку «📸 Отправить фото» в инструкции.",
            reply_markup=main_keyboard(),
        )
        return

    u["full_name"] = user.full_name
    u["username"] = user.username or ""
    save_user(user_id, u)

    file_id = update.message.photo[-1].file_id

    if user_id in album_buffer:
        album_buffer[user_id]["file_ids"].append(file_id)
        album_buffer[user_id]["task"].cancel()
    else:
        album_buffer[user_id] = {"file_ids": [file_id], "task": None}

    task = asyncio.create_task(flush_album(user_id, context))
    album_buffer[user_id]["task"] = task


async def video_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Принимает видео от админа для сохранения как промо-видео."""
    user_id = update.effective_user.id
    if user_id == ADMIN_ID and context.user_data.get("waiting_promo_video"):
        context.user_data["waiting_promo_video"] = False
        video = update.message.video or (
            update.message.document
            if update.message.document and update.message.document.mime_type and "video" in update.message.document.mime_type
            else None
        )
        if not video:
            await update.message.reply_text("⚠️ Не вижу видео. Отправь видеофайл.")
            return
        file_id = video.file_id
        set_promo_video(file_id)
        await update.message.reply_text(
            "✅ Видео-инструкция сохранена!\n\n"
            "Пользователи увидят её по кнопке «🎬 Показать видео-инструкцию рассылки».\n\n"
            "Чтобы заменить — повтори /setvideo. Чтобы удалить — /clearvideo."
        )
        return


async def channel_command_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message or update.channel_post
    if message is None:
        return

    chat_id = message.chat_id
    sender_id = message.from_user.id if message.from_user else None

    if not (chat_id == PHOTOS_CHANNEL_ID or sender_id == ADMIN_ID):
        return

    if not message.reply_to_message:
        await message.reply_text("⚠️ Напиши команду как ответ на info-сообщение о фото.")
        return

    replied_msg_id = message.reply_to_message.message_id
    link = get_user_by_msg(replied_msg_id)

    if not link:
        await message.reply_text("⚠️ Не могу найти пользователя для этого сообщения.")
        return

    target_id = link["user_id"]
    text_parts = message.text.split(None, 1)
    cmd = text_parts[0].lstrip("/").lower()
    comment = text_parts[1].strip() if len(text_parts) > 1 else ""

    tu = get_user(target_id)

    if cmd == "a":
        batch_count = link.get("photo_count", 1)
        tu["approved_photos"] = tu.get("approved_photos", 0) + batch_count
        approved = tu["approved_photos"]
        remaining = max(0, PHOTOS_REQUIRED - approved)
        save_user(target_id, tu)

        if remaining > 0:
            user_text = (
                f"✅ <b>Фото приняты!</b> (+{batch_count})\n\n"
                f"📊 Принято всего: <b>{approved}</b>\n"
                f"📌 Осталось ещё: <b>{remaining}</b> фото."
            )
            if comment:
                user_text += f"\n\n💬 {comment}"
            try:
                await context.bot.send_message(
                    chat_id=target_id,
                    text=user_text,
                    parse_mode="HTML",
                    reply_markup=photo_mode_keyboard(),
                )
            except Exception as e:
                logger.error(f"Ошибка одобрения {target_id}: {e}")
            await message.reply_text(f"✅ Принято +{batch_count}. Итого: {approved}/{PHOTOS_REQUIRED}.")
        else:
            tu["waiting_photo"] = False
            save_user(target_id, tu)
            final_text = (
                f"🎉 <b>Все {PHOTOS_REQUIRED} фото приняты!</b>\n\n"
                f"Спасибо! Твой бонус скоро будет начислен 🚀"
            )
            if comment:
                final_text += f"\n\n💬 {comment}"
            try:
                await context.bot.send_message(
                    chat_id=target_id,
                    text=final_text,
                    parse_mode="HTML",
                    reply_markup=main_keyboard(),
                )
            except Exception as e:
                logger.error(f"Ошибка финального сообщения {target_id}: {e}")
            await message.reply_text(f"✅ Все {PHOTOS_REQUIRED} фото приняты у {target_id}!")

    elif cmd == "r":
        if comment:
            try:
                await context.bot.send_message(
                    chat_id=target_id,
                    text=(
                        f"❌ <b>Фото не принято</b>\n\n"
                        f"Причина: {comment}\n\n"
                        f"Исправь и отправь снова."
                    ),
                    parse_mode="HTML",
                    reply_markup=photo_mode_keyboard(),
                )
                tu["waiting_photo"] = True
                save_user(target_id, tu)
            except Exception as e:
                logger.error(f"Ошибка отклонения {target_id}: {e}")
            await message.reply_text(f"❌ Отклонено, причина отправлена {target_id}.")
        else:
            await message.reply_text(
                f"Выбери причину для {target_id}:",
                reply_markup=reject_reasons_keyboard(target_id),
            )

    elif cmd == "b":
        tu["banned"] = True
        tu["waiting_photo"] = False
        save_user(target_id, tu)
        ban_text = "🚫 Ты заблокирован и не можешь использовать бота."
        if comment:
            ban_text += f"\n\nПричина: {comment}"
        try:
            await context.bot.send_message(chat_id=target_id, text=ban_text)
        except Exception as e:
            logger.error(f"Ошибка бана {target_id}: {e}")
        await message.reply_text(f"🚫 Пользователь {target_id} заблокирован.")


async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    u = get_user(user_id)

    if u.get("banned"):
        await update.message.reply_text(BANNED_TEXT)
        return

    if u.get("waiting_photo"):
        await update.message.reply_text(
            "📸 Я жду фотографию, а не текст.\n\nПрикрепи скриншот или нажми «◀️ Назад».",
            reply_markup=photo_mode_keyboard(),
        )
        return

    await update.message.reply_text(
        "🤔 Не понял тебя.\n\nИспользуй кнопки меню.",
        reply_markup=main_keyboard(),
    )


# ─── ЗАПУСК ───────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("addphoto", cmd_addphoto))
    app.add_handler(CommandHandler("listphotos", cmd_listphotos))
    app.add_handler(CommandHandler("clearphotos", cmd_clearphotos))
    app.add_handler(CommandHandler("setvideo", cmd_setvideo))
    app.add_handler(CommandHandler("clearvideo", cmd_clearvideo))

    # Команды /a /r /b из канала или от админа
    admin_filter = filters.Chat(PHOTOS_CHANNEL_ID) | filters.User(ADMIN_ID)
    app.add_handler(MessageHandler(
        filters.COMMAND & filters.Regex(r"^/(a|r|b)(\s|$)") & admin_filter,
        channel_command_handler,
    ))

    app.add_handler(CallbackQueryHandler(callback_handler))

    # Видео от админа (промо-инструкция)
    app.add_handler(MessageHandler(
        (filters.VIDEO | filters.Document.VIDEO) & filters.User(ADMIN_ID),
        video_handler,
    ))

    # Фото (не из канала)
    app.add_handler(MessageHandler(
        filters.PHOTO & ~filters.Chat(PHOTOS_CHANNEL_ID),
        photo_handler,
    ))

    # Текст пользователей
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND & ~filters.Chat(PHOTOS_CHANNEL_ID),
        message_handler,
    ))

    logger.info("Бот запущен...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
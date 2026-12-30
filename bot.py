import os
import time
import random
import logging
from datetime import time as dtime
from zoneinfo import ZoneInfo

from pilot import AI, Pilot, PERSONA, MODEL
from media_input import media_kind, media_label, fetch_media, synthetic_inputs, ffmpeg_executable
from rhythm import parse_reply, send_bubbles
from telegram import Update
from telegram.ext import ApplicationBuilder, MessageHandler, ContextTypes, filters

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Твой Telegram user ID
OWNER_TELEGRAM_ID = os.getenv("OWNER_TELEGRAM_ID", "")
if not OWNER_TELEGRAM_ID.isdigit():
    raise ValueError("OWNER_TELEGRAM_ID must be configured")

if not TELEGRAM_BOT_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN is missing")

if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY is missing")

ai = AI()
pilot = Pilot(OWNER_TELEGRAM_ID, ai)

BOT_TIMEZONE = ZoneInfo("Europe/Nicosia")

chat_active_state = {}
chat_histories = {}
chat_modes = {}
last_reply_time = {}
known_members = {}

MIN_REPLY_INTERVAL_SECONDS = 12

SYSTEM_PROMPT = """
Ты живой, уместный, дружелюбный и немного инициативный участник Telegram-чата.
Отвечай по-русски.
Пиши естественно и разговорно.
Не будь слишком формальным.
Не спамь.
Если участие не нужно — лучше промолчи.
Если обсуждение требует совета, комментария, шутки, уточнения или свежей информации — подключайся.
Если не уверен — так и скажи.
Отвечай внятно, без лишней воды.
"""

def is_owner(update: Update) -> bool:
    user = update.effective_user
    if not user:
        return False
    return str(user.id).strip() == OWNER_TELEGRAM_ID

def get_chat_mode(chat_id: str) -> str:
    return chat_modes.get(chat_id, "обычный")

def is_rate_limited(chat_id: str) -> bool:
    now = time.time()
    last_time = last_reply_time.get(chat_id, 0)
    return (now - last_time) < MIN_REPLY_INTERVAL_SECONDS

def mark_replied(chat_id: str) -> None:
    last_reply_time[chat_id] = time.time()

def get_display_name(user) -> str:
    if not user:
        return "друг"
    if user.first_name and user.last_name:
        return f"{user.first_name} {user.last_name}".strip()
    if user.first_name:
        return user.first_name.strip()
    if user.username:
        return f"@{user.username}"
    return "друг"

def remember_member(chat_id: str, user) -> None:
    if not user or user.is_bot:
        return
    if chat_id not in known_members:
        known_members[chat_id] = {}
    known_members[chat_id][str(user.id)] = get_display_name(user)

def get_member_names(chat_id: str):
    return list(known_members.get(chat_id, {}).values())

def fallback_greeting(chat_id: str, morning: bool = True) -> str:
    members = get_member_names(chat_id)
    names = ", ".join(members) if members else "друзья"

    morning_variants = [
        f"Доброе утро, {names}! Пусть день будет лёгким и удачным 🌞",
        f"Всем доброе утро, {names}! Хорошего настроения и отличного дня ✨",
        f"Доброе утро, {names}! Желаю продуктивного и приятного дня ☀️",
    ]

    night_variants = [
        f"Спокойной ночи, {names}! Пусть сны будут добрыми и тёплыми 🌙",
        f"Доброй ночи, {names}! Хорошего отдыха и сладких снов ✨",
        f"Спокойной ночи, {names}! Отдыхайте хорошо и набирайтесь сил 🌜",
    ]

    return random.choice(morning_variants if morning else night_variants)

async def generate_dynamic_greeting(chat_id: str, morning: bool = True) -> str:
    members = get_member_names(chat_id)
    names = ", ".join(members) if members else "друзья"

    prompt = (
        f"Сгенерируй короткое, тёплое и живое сообщение для Telegram-чата. "
        f"Обратись к участникам: {names}. "
        f"{'Пожелай доброго утра и хорошего дня.' if morning else 'Пожелай спокойной ночи и хороших снов.'} "
        f"Сообщение должно быть 1-2 предложения, без длинной поэзии, без пафоса, естественное, дружелюбное, на русском языке."
    )

    try:
        text = await ai.answer("Пиши короткие тёплые приветствия по-русски.", [{"role":"user","content":prompt}])
        return text if text else fallback_greeting(chat_id, morning=morning)
    except Exception:
        return fallback_greeting(chat_id, morning=morning)

def should_reply_in_group(user_message: str, user_message_lower: str, chat_id: str) -> bool:
    mode = get_chat_mode(chat_id)

    trigger_words = [
        "бот",
        "cepelin",
        "cepelini",
        "подскажи",
        "помоги",
        "что думаешь",
        "как",
        "почему",
        "зачем",
        "можешь",
        "объясни",
        "посоветуй",
        "найди",
        "посмотри",
        "актуально",
        "сейчас",
        "новости",
    ]

    has_question = "?" in user_message
    has_trigger = any(word in user_message_lower for word in trigger_words)
    is_long_message = len(user_message) >= 80

    if mode == "тихий":
        return has_question or has_trigger

    if mode == "обычный":
        if has_question or has_trigger or is_long_message:
            return True
        return random.random() < 0.18

    if mode == "активный":
        if has_question or has_trigger or is_long_message:
            return True
        return random.random() < 0.40

    return False

async def morning_greeting_job(context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(context.job.chat_id)
    if not chat_active_state.get(chat_id, False):
        return
    text = await generate_dynamic_greeting(chat_id, morning=True)
    await context.bot.send_message(chat_id=context.job.chat_id, text=text)

async def night_greeting_job(context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(context.job.chat_id)
    if not chat_active_state.get(chat_id, False):
        return
    text = await generate_dynamic_greeting(chat_id, morning=False)
    await context.bot.send_message(chat_id=context.job.chat_id, text=text)

def ensure_daily_jobs(application, chat_id: int):
    chat_id_str = str(chat_id)

    morning_job_name = f"morning_{chat_id_str}"
    night_job_name = f"night_{chat_id_str}"

    existing_morning = application.job_queue.get_jobs_by_name(morning_job_name)
    existing_night = application.job_queue.get_jobs_by_name(night_job_name)

    if not existing_morning:
        application.job_queue.run_daily(
            morning_greeting_job,
            time=dtime(hour=7, minute=0, tzinfo=BOT_TIMEZONE),
            name=morning_job_name,
            chat_id=chat_id,
        )

    if not existing_night:
        application.job_queue.run_daily(
            night_greeting_job,
            time=dtime(hour=22, minute=0, tzinfo=BOT_TIMEZONE),
            name=night_job_name,
            chat_id=chat_id,
        )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    kind=media_kind(update.message)

    user = update.effective_user
    chat = update.effective_chat

    if not user or not chat:
        return

    if user.is_bot:
        return

    chat_id = str(chat.id)
    chat_type = chat.type
    test_private=chat_type=="private" and (is_owner(update) or user.id==pilot.extra_chat_id)
    if test_private:
        pilot.nudges.cancel(("direct",user.id))
    if not update.message.text and not kind:
        return
    user_id = str(user.id).strip()
    if kind and (chat_type != "private" or (not is_owner(update) and user.id != pilot.extra_chat_id)):
        return
    user_message = (update.message.text or update.message.caption or "").strip()
    user_message_lower = user_message.lower()

    remember_member(chat_id, user)

    if user_message_lower == "тестбот":
        await update.message.reply_text(
            f"Я вижу это сообщение.\n"
            f"chat_type={chat_type}\n"
            f"chat_id={chat_id}\n"
            f"user_id={user_id}\n"
            f"owner_match={is_owner(update)}\n"
            f"active={chat_active_state.get(chat_id, False)}\n"
            f"mode={get_chat_mode(chat_id)}\n"
            f"known_members={len(known_members.get(chat_id, {}))}"
        )
        return

    if chat_type == "private":
        if user_message_lower in ("stop", "стоп"):
            chat_active_state[chat_id] = False
            await update.message.reply_text("Окей, молчу.")
            return
        if user_message_lower in ("go", "старт"):
            chat_active_state[chat_id] = True
            await update.message.reply_text("Я снова в деле!")
            return
        if user_message_lower in ("версия?", "версия"):
            await update.message.reply_text(f"Настроенная модель: {ai.requested_model}. Последняя использованная: {ai.actual_model}.")
            return
        active = chat_active_state.get(chat_id, True)
    else:
        if is_owner(update):
            if user_message_lower == "старт":
                chat_active_state[chat_id] = True
                if chat_id not in chat_modes:
                    chat_modes[chat_id] = "обычный"

                ensure_daily_jobs(context.application, chat.id)

                await update.message.reply_text(
                    f"Бот активирован в этом чате.\n"
                    f"Режим: {get_chat_mode(chat_id)}\n"
                    f"Ежедневные приветствия включены: 07:00 и 22:00"
                )
                return

            if user_message_lower == "стоп":
                chat_active_state[chat_id] = False
                await update.message.reply_text("Бот остановлен в этом чате.")
                return

            if user_message_lower == "режим тихий":
                chat_modes[chat_id] = "тихий"
                await update.message.reply_text("Режим переключен на: тихий")
                return

            if user_message_lower == "режим обычный":
                chat_modes[chat_id] = "обычный"
                await update.message.reply_text("Режим переключен на: обычный")
                return

            if user_message_lower == "режим активный":
                chat_modes[chat_id] = "активный"
                await update.message.reply_text("Режим переключен на: активный")
                return

            if user_message_lower == "статус":
                await update.message.reply_text(
                    f"Активен: {chat_active_state.get(chat_id, False)}\n"
                    f"Режим: {get_chat_mode(chat_id)}\n"
                    f"История в памяти: {len(chat_histories.get(chat_id, []))} сообщений\n"
                    f"Известных участников: {len(known_members.get(chat_id, {}))}"
                )
                return

            if user_message_lower == "очистить память":
                chat_histories[chat_id] = []
                await update.message.reply_text("Память этого чата очищена.")
                return

            if user_message_lower == "кто в чате":
                members = get_member_names(chat_id)
                if not members:
                    await update.message.reply_text("Пока никого не запомнил в этом чате.")
                else:
                    await update.message.reply_text("Я знаю таких участников:\n" + "\n".join(members))
                return

        active = chat_active_state.get(chat_id, False)

    if not active:
        return

    if chat_type != "private":
        if is_rate_limited(chat_id):
            return
        if not should_reply_in_group(user_message, user_message_lower, chat_id):
            return

    if chat_id not in chat_histories:
        chat_histories[chat_id] = []

    messages = []
    messages.extend(chat_histories[chat_id][-12:])
    if kind:
        label=f"[Прислано: {media_label(kind)}. Ответь на приложенное содержание.]"
        if kind=="sticker":
            label+=f" Ассоциированный эмодзи: {getattr(update.message.sticker,'emoji',None) or 'не указан'}. Если изображения нет, ориентируйся только на эмодзи."
        user_message=(user_message+"\n"+label).strip()
    messages.append({"role": "user", "content": user_message})

    try:
        prompt=PERSONA if test_private else SYSTEM_PROMPT
        if test_private:
            try: await context.bot.send_chat_action(chat_id=chat.id,action="typing")
            except Exception: pass
        if kind:
            parts=await fetch_media(update.message, context.bot,kind)
            answer=await ai.answer(prompt,messages,media=parts)
        else:
            answer=await ai.answer(prompt,messages)
        if not answer:
            return
        if answer.strip()=="[[STOP_BOT]]":
            chat_active_state[chat_id]=False
            chat_histories[chat_id]=[]
            return

        chat_histories[chat_id].append({
            "role": "user",
            "content": user_message
        })
        if test_private:
            bubbles,wants=parse_reply(answer)
            answer="\n".join(bubbles)
        else:
            bubbles,wants=[answer],False
        chat_histories[chat_id].append({
            "role": "assistant",
            "content": answer
        })

        chat_histories[chat_id] = chat_histories[chat_id][-24:]

        if test_private:
            delivered=[]
            async def deliver(part):
                delivered.append(await pilot.expressive.send(context.bot,chat.id,part,message_id=update.message.message_id))
            await send_bubbles(deliver,bubbles)
            chat_histories[chat_id][-1]["content"]="\n".join(delivered)
        else:
            await send_bubbles(update.message.reply_text,bubbles)
        if test_private and pilot.enabled and delivered:
            pilot.nudges.arm(("direct",user.id),user_message,bubbles,wants)
        if test_private:
            logging.getLogger("cepelin").info("Direct reply sent")
        mark_replied(chat_id)
        if kind:
            logging.getLogger("cepelin").info("Direct media reply sent: %s",kind)

    except Exception as e:
        if kind:
            logging.getLogger("cepelin").warning("Direct media reply failed: %s",type(e).__name__)
        error_text = str(e)
        if "insufficient_quota" in error_text or "429" in error_text:
            await update.message.reply_text(
                "Сейчас не могу ответить: закончилась или ограничена квота OpenAI API."
            )
        else:
            await update.message.reply_text("Не получилось ответить. Попробуй позже.")

async def startup(app):
    me = await app.bot.get_me()
    capability = me.can_connect_to_business
    if (me.username or "").casefold() == "cepelini_bot":
        try:
            await app.bot.set_my_name("Alex | AI Test")
        except Exception as exc:
            print(f"Cepelin name update: {type(exc).__name__}", flush=True)
    print(f"Cepelin Telegram API: @{me.username}; Secretary capability={capability}", flush=True)
    try:
        await pilot.set_owner_menu(app.bot)
    except Exception as exc:
        print(f"Cepelin owner command menu: {type(exc).__name__}", flush=True)
    try:
        # Only synthetic content; verify the model that actually answers.
        probe = await ai.answer("Ответь только словом OK.", [{"role":"user","content":"Проверка соединения."}])
        if probe:
            print(f"Cepelin OpenAI Responses API: OK; model={ai.actual_model}", flush=True)
        else:
            print("Cepelin OpenAI Responses API: empty test response", flush=True)
    except Exception as exc:
        print(f"Cepelin OpenAI Responses API: {type(exc).__name__}", flush=True)

    try:
        # A non-personal, synthetic test confirms image/audio API input on this key.
        media_test=await ai.answer("Назови цвет поля и наличие звука, коротко на английском.", [{"role":"user","content":"Synthetic test: identify visible color and whether a tone is audible."}],media=synthetic_inputs(),tokens=100)
        result = media_test.casefold()
        confirmed = 'red' in result and any(word in result for word in ('tone','sound','beep','audio'))
        print(f"Cepelin multimodal API: {'OK' if confirmed else 'unconfirmed'}; model={ai.actual_model}",flush=True)
    except Exception as exc:
        print(f"Cepelin multimodal API: {type(exc).__name__}",flush=True)
    try:
        await pilot.expressive.load(app.bot)
    except Exception as exc:
        print(f"Cepelin expressive catalog: {type(exc).__name__}",flush=True)
    try:
        ffmpeg_executable()
        print("Cepelin video decoder: available",flush=True)
    except Exception as exc:
        print(f"Cepelin video decoder: {type(exc).__name__}",flush=True)

def main():
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("cepelin").setLevel(logging.INFO)
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).post_init(startup).build()
    pilot.register(app)
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGE & ~filters.COMMAND, handle_message))
    app.run_polling(allowed_updates=["message","business_connection","business_message","edited_business_message","deleted_business_messages"], drop_pending_updates=True)

if __name__ == "__main__":
    main()

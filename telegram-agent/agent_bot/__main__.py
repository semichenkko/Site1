"""Telegram-бот: принимает задачи от владельца и отдаёт их агенту.

Запуск: python -m agent_bot
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .agent import AgentSession, describe_tool
from .config import Config
from .state import State

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("agent_bot")

config = Config.load()
state = State(config.data_dir)
sessions: dict[int, AgentSession] = {}
pending: dict[str, tuple[int, asyncio.Future[str]]] = {}  # approval_id -> (chat_id, future)

OWNER = filters.User(user_id=list(config.allowed_user_ids))
MODES = {
    "safe": "чтение — само, команды и правки файлов — с подтверждением",
    "edits": "правки файлов — сами, команды — с подтверждением",
    "auto": "всё без спроса (только если сервер не жалко)",
}
HELP = (
    "Пиши задачу обычным сообщением — агент выполнит её на сервере.\n"
    "Можно прислать файл или фото — они попадут в inbox/.\n\n"
    "/new — новая сессия (очистить контекст)\n"
    "/stop — прервать текущую задачу\n"
    "/mode safe|edits|auto — уровень самостоятельности\n"
    "/status — режим, сессия, расходы за день\n"
)


def get_session(app: Application, chat_id: int) -> AgentSession:
    if chat_id not in sessions:
        sessions[chat_id] = AgentSession(chat_id, app.bot, config, state, make_ask(app))
    return sessions[chat_id]


def make_ask(app: Application):
    async def ask(chat_id: int, tool: str, data: dict[str, Any]) -> str:
        approval_id = secrets.token_hex(4)
        fut: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        pending[approval_id] = (chat_id, fut)
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Да", callback_data=f"ap:{approval_id}:yes"),
            InlineKeyboardButton("❌ Нет", callback_data=f"ap:{approval_id}:no"),
            InlineKeyboardButton(f"♾ Всегда {tool}"[:30], callback_data=f"ap:{approval_id}:always"),
        ]])
        msg = await app.bot.send_message(
            chat_id, "🔐 Разрешить?\n" + describe_tool(tool, data)[:3500], reply_markup=kb
        )
        try:
            answer = await asyncio.wait_for(fut, timeout=config.approval_timeout_s)
        except asyncio.TimeoutError:
            answer = "no"
            await msg.edit_text(msg.text + "\n\n⌛ Нет ответа — отклонено")
        finally:
            pending.pop(approval_id, None)
        return answer

    return ask


def deny_pending(chat_id: int) -> None:
    for _id, (cid, fut) in list(pending.items()):
        if cid == chat_id and not fut.done():
            fut.set_result("no")


# ---------------- хендлеры ----------------
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Агент на связи.\n\n" + HELP)


async def cmd_new(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    deny_pending(chat_id)
    s = get_session(ctx.application, chat_id)
    await s.interrupt()
    s.reset()


async def cmd_stop(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    deny_pending(chat_id)
    stopped = await get_session(ctx.application, chat_id).interrupt()
    await update.message.reply_text("Останавливаю…" if stopped else "Сейчас ничего не выполняется.")


async def cmd_mode(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if ctx.args and ctx.args[0] in MODES:
        state.set_mode(chat_id, ctx.args[0])
    mode = state.get_mode(chat_id, config.default_mode)
    lines = [f"{'▶' if m == mode else '  '} {m} — {d}" for m, d in MODES.items()]
    await update.message.reply_text("Режим:\n" + "\n".join(lines) + "\n\nСменить: /mode safe|edits|auto")


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    s = sessions.get(chat_id)
    await update.message.reply_text(
        f"Модель: {config.model} (effort {config.effort})\n"
        f"Режим: {state.get_mode(chat_id, config.default_mode)}\n"
        f"Сессия: {state.get_session(chat_id) or '—'}\n"
        f"Занят: {'да' if s and s.busy else 'нет'}, в очереди: {s.queue.qsize() if s else 0}\n"
        f"Потрачено сегодня: ${state.spent_today():.2f} из ${config.daily_budget_usd:.2f}\n"
        f"Папка: {config.workspace}"
    )


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    s = get_session(ctx.application, update.effective_chat.id)
    ahead = s.submit(update.message.text)
    if ahead:
        await update.message.reply_text(f"В очереди, передо мной задач: {ahead}")


async def on_file(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    inbox = config.workspace / "inbox"
    inbox.mkdir(exist_ok=True)
    if msg.document:
        tg_file = await msg.document.get_file()
        name = msg.document.file_name or f"file_{msg.document.file_unique_id}"
    else:
        photo = msg.photo[-1]
        tg_file = await photo.get_file()
        name = f"photo_{photo.file_unique_id}.jpg"
    path = inbox / name
    await tg_file.download_to_drive(path)
    prompt = f"Владелец прислал файл: inbox/{name}"
    if msg.caption:
        prompt += f"\nКомментарий: {msg.caption}"
    else:
        prompt += "\nКоротко скажи, что это за файл, и жди задачу."
    get_session(ctx.application, update.effective_chat.id).submit(prompt)


async def on_approval(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if q.from_user.id not in config.allowed_user_ids:
        await q.answer("Нет доступа", show_alert=True)
        return
    _, approval_id, answer = q.data.split(":")
    entry = pending.get(approval_id)
    if not entry or entry[1].done():
        await q.answer("Запрос уже неактуален")
        return
    entry[1].set_result(answer)
    label = {"yes": "✅ Разрешено", "no": "❌ Отклонено", "always": "♾ Разрешено всегда"}[answer]
    await q.answer(label)
    await q.edit_message_text(q.message.text + f"\n\n{label}")


async def on_stranger(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    log.warning("Чужой пользователь %s (%s) пишет боту", user and user.id, user and user.username)


async def on_shutdown(app: Application) -> None:
    for s in sessions.values():
        await s.close()


def main() -> None:
    app = (
        ApplicationBuilder()
        .token(config.telegram_token)
        # нужно, чтобы нажатие кнопки обрабатывалось, пока агент ждёт подтверждения
        .concurrent_updates(True)
        .post_shutdown(on_shutdown)
        .build()
    )
    app.add_handler(CommandHandler(["start", "help"], cmd_start, filters=OWNER))
    app.add_handler(CommandHandler("new", cmd_new, filters=OWNER))
    app.add_handler(CommandHandler("stop", cmd_stop, filters=OWNER))
    app.add_handler(CommandHandler("mode", cmd_mode, filters=OWNER))
    app.add_handler(CommandHandler("status", cmd_status, filters=OWNER))
    app.add_handler(CallbackQueryHandler(on_approval, pattern=r"^ap:"))
    app.add_handler(MessageHandler(OWNER & (filters.Document.ALL | filters.PHOTO), on_file))
    app.add_handler(MessageHandler(OWNER & filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(~OWNER, on_stranger))
    log.info("Бот запущен. Модель %s, папка %s", config.model, config.workspace)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()

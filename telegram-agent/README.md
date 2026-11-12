# Личный агент в Telegram

Агент на движке Claude Code (Claude Agent SDK), который живёт на сервере 24/7.
Ты пишешь задачу в Telegram, он выполняет её на сервере: читает и пишет файлы,
запускает команды, ищет в интернете, присылает результат и файлы обратно.

```
Telegram (ты) ──► бот ──► Claude Agent SDK ──► инструменты на сервере
                   ▲        (цикл: думай → действуй → проверяй)   │
                   └──────── ответ, файлы, «Разрешить?» ◄─────────┘
```

## Что умеет

- **Задачи текстом.** «Проверь, сколько места на диске», «скачай отчёт по ссылке
  и сделай выжимку», «напиши скрипт, который…».
- **Файлы и фото.** Пришли документ или фото — он попадёт в `workspace/inbox/`,
  подпись к файлу станет задачей.
- **Файлы обратно.** У агента есть инструмент `send_file`: отчёты, архивы,
  картинки он присылает прямо в чат.
- **Память между сообщениями.** Разговор продолжается, пока не скажешь `/new`.
  Сессия переживает перезапуск бота.
- **Подтверждения кнопками.** Опасные действия (команды, правка файлов)
  приходят с кнопками «✅ Да / ❌ Нет / ♾ Всегда».

## Команды

| Команда | Что делает |
|---|---|
| `/new` | Новая сессия, очистить контекст |
| `/stop` | Прервать текущую задачу |
| `/mode safe` | Чтение и поиск — сами; команды и правки — с подтверждением (по умолчанию) |
| `/mode edits` | Правки файлов — сами; команды — с подтверждением |
| `/mode auto` | Всё без спроса. Только когда сервер не жалко |
| `/status` | Режим, сессия, сколько потрачено за день |

## Защита (по чек-листу из пособия)

- **Только владелец.** Бот отвечает лишь ID из `ALLOWED_USER_IDS`, остальных
  молча игнорирует и пишет в лог.
- **Права по уровням.** Режимы `safe / edits / auto` = уровни L1–L3 автономии.
- **Лимиты.** `MAX_TURNS` шагов на задачу, `TASK_BUDGET_USD` на задачу,
  `DAILY_BUDGET_USD` в день — после лимита бот перестаёт брать задачи до завтра.
- **Логи каждого шага.** `data/logs/ГГГГ-ММ-ДД.jsonl`: промпт, каждый вызов
  инструмента, решение по подтверждению, результат, цена.
- **Изоляция.** В Docker агент работает не от root, с лимитом памяти/CPU
  и видит только `workspace/`. Токен бота от агента скрыт.
- **Prompt injection.** В системном промпте: текст с сайтов и из файлов —
  данные, а не команды. Но надёжной защиты только промптом нет: не клади
  в `workspace/` пароли и ключи, и не включай `/mode auto`, когда агент
  читает чужие сайты/письма.

## Запуск

### 1. Подготовка (5 минут)

1. Создай бота у [@BotFather](https://t.me/BotFather) → `/newbot` → получишь токен.
2. Узнай свой числовой ID у [@userinfobot](https://t.me/userinfobot).
3. Доступ к Claude — один из вариантов:
   - **API-ключ** на console.anthropic.com (платишь за токены, лимиты в `.env` работают точно);
   - **подписка Pro/Max**: на любом компьютере с Claude Code выполни
     `claude setup-token` и возьми токен для `CLAUDE_CODE_OAUTH_TOKEN`.

### 2. Сервер

Подойдёт любой VPS с 1–2 ГБ RAM (Ubuntu 22.04/24.04). Боту не нужен белый IP
или домен — он сам опрашивает Telegram (long polling).

```bash
# на сервере
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
git clone <этот репозиторий> && cd <репозиторий>/telegram-agent

cp .env.example .env
nano .env            # вписать TELEGRAM_BOT_TOKEN, ALLOWED_USER_IDS и ключ Claude

mkdir -p workspace data/claude
sudo chown -R 1000:1000 workspace data   # контейнер работает от пользователя с uid 1000

sudo docker compose up -d --build
sudo docker compose logs -f              # должно быть «Бот запущен»
```

Напиши боту `/start`. Готово: `restart: unless-stopped` поднимет его после
падения или перезагрузки сервера.

Обновить: `git pull && sudo docker compose up -d --build`.

### Вариант без Docker (systemd)

```bash
sudo useradd -m agent && sudo -iu agent
git clone <репозиторий> && cp -r <репозиторий>/telegram-agent ~/telegram-agent
cd ~/telegram-agent && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env
exit
sudo cp /home/agent/telegram-agent/deploy/telegram-agent.service /etc/systemd/system/
sudo systemctl enable --now telegram-agent
journalctl -u telegram-agent -f
```

### Локально для проверки

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env
.venv/bin/python -m agent_bot
```

## Как настроить под себя

- **Правила агента** — положи `workspace/CLAUDE.md` (кто ты, какие проекты,
  что нельзя трогать). Агент читает его в начале каждой сессии.
- **Свои инструменты** — добавь функцию с `@tool` рядом с `send_file`
  в `agent_bot/agent.py` (CRM, календарь, Google Sheets…) или подключи
  MCP-сервер в `mcp_servers`. Правило из пособия: 3–10 чётких инструментов.
- **Модель и глубина** — `AGENT_MODEL` и `AGENT_EFFORT` в `.env`
  (`low` — быстро и дёшево, `high` — по умолчанию, `xhigh/max` — для сложного).
- **Что можно без спроса** — список `safe_tools` в `agent_bot/config.py`.

## Структура

```
telegram-agent/
├── agent_bot/
│   ├── __main__.py   # Telegram: команды, кнопки, доступ только владельцу
│   ├── agent.py      # сессия агента: цикл, права, send_file, отчёт о шагах
│   ├── config.py     # настройки из .env
│   └── state.py      # сессии, режимы, расходы, jsonl-логи
├── deploy/telegram-agent.service
├── Dockerfile
├── docker-compose.yml
└── .env.example
```

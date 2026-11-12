"""Настройки бота: всё берётся из переменных окружения (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Не задана переменная окружения {name} (см. .env.example)")
    return value


@dataclass(frozen=True)
class Config:
    telegram_token: str
    allowed_user_ids: frozenset[int]
    model: str
    effort: str
    workspace: Path
    data_dir: Path
    max_turns: int
    task_budget_usd: float
    daily_budget_usd: float
    approval_timeout_s: int
    default_mode: str
    # Инструменты, которые агент вызывает без спроса (только чтение).
    safe_tools: tuple[str, ...] = field(
        default=(
            "Read",
            "Glob",
            "Grep",
            "WebSearch",
            "WebFetch",
            "TodoWrite",
            "mcp__telegram__send_file",
        )
    )

    @classmethod
    def load(cls) -> "Config":
        ids = {
            int(x)
            for x in _env("ALLOWED_USER_IDS").replace(" ", "").split(",")
            if x
        }
        if not ids:
            raise RuntimeError("ALLOWED_USER_IDS пуст — бот был бы открыт всем")
        if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_CODE_OAUTH_TOKEN")):
            raise RuntimeError(
                "Нужен ANTHROPIC_API_KEY (оплата по API) или CLAUDE_CODE_OAUTH_TOKEN "
                "(подписка, токен из `claude setup-token`)"
            )
        mode = os.getenv("DEFAULT_MODE", "safe")
        if mode not in ("safe", "edits", "auto"):
            raise RuntimeError("DEFAULT_MODE: safe | edits | auto")
        workspace = Path(os.getenv("WORKSPACE_DIR", "./workspace")).resolve()
        data_dir = Path(os.getenv("DATA_DIR", "./data")).resolve()
        workspace.mkdir(parents=True, exist_ok=True)
        (data_dir / "logs").mkdir(parents=True, exist_ok=True)
        return cls(
            telegram_token=_env("TELEGRAM_BOT_TOKEN"),
            allowed_user_ids=frozenset(ids),
            model=os.getenv("AGENT_MODEL", "claude-opus-5-5"),
            effort=os.getenv("AGENT_EFFORT", "high"),
            workspace=workspace,
            data_dir=data_dir,
            max_turns=int(os.getenv("MAX_TURNS", "60")),
            task_budget_usd=float(os.getenv("TASK_BUDGET_USD", "3")),
            daily_budget_usd=float(os.getenv("DAILY_BUDGET_USD", "15")),
            approval_timeout_s=int(os.getenv("APPROVAL_TIMEOUT_S", "900")),
            default_mode=mode,
        )

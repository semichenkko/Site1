"""Состояние, которое переживает перезапуск: id сессий, режимы, расходы, логи."""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path
from typing import Any


class State:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "state.json"
        self._logs = data_dir / "logs"
        try:
            self._data: dict[str, Any] = json.loads(self._path.read_text("utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self._data = {}
        self._data.setdefault("sessions", {})
        self._data.setdefault("modes", {})
        self._data.setdefault("spend", {})

    def _save(self) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self._path)

    # --- сессии агента (чтобы продолжать разговор после перезапуска) ---
    def get_session(self, chat_id: int) -> str | None:
        return self._data["sessions"].get(str(chat_id))

    def set_session(self, chat_id: int, session_id: str | None) -> None:
        if session_id:
            self._data["sessions"][str(chat_id)] = session_id
        else:
            self._data["sessions"].pop(str(chat_id), None)
        self._save()

    # --- режим прав ---
    def get_mode(self, chat_id: int, default: str) -> str:
        return self._data["modes"].get(str(chat_id), default)

    def set_mode(self, chat_id: int, mode: str) -> None:
        self._data["modes"][str(chat_id)] = mode
        self._save()

    # --- расходы ---
    def spent_today(self) -> float:
        return float(self._data["spend"].get(date.today().isoformat(), 0.0))

    def add_spend(self, usd: float) -> None:
        key = date.today().isoformat()
        self._data["spend"][key] = round(self.spent_today() + usd, 4)
        self._save()

    # --- журнал каждого шага (jsonl по дням) ---
    def log(self, chat_id: int, event: str, **fields: Any) -> None:
        line = {"ts": time.time(), "chat": chat_id, "event": event, **fields}
        path = self._logs / f"{date.today().isoformat()}.jsonl"
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")

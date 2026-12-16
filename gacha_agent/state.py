"""每日执行状态存储：按日期记录每个游戏/任务的执行结果，保证重复运行幂等。"""

from __future__ import annotations

import datetime as _dt
import json
import threading
import time
from pathlib import Path
from typing import Any


def today_str(now: _dt.datetime | None = None) -> str:
    now = now or _dt.datetime.now()
    return now.strftime("%Y-%m-%d")


class StateStore:
    def __init__(self, state_dir: Path | str) -> None:
        self.state_dir = Path(state_dir)
        self.path = self.state_dir / "runs.json"
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {"version": 1, "runs": {}}
        self._load()

    def _load(self) -> None:
        if self.path.is_file():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("runs"), dict):
                    self._data = data
            except (OSError, ValueError):
                pass

    def save(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def _day(self, date: str) -> dict[str, Any]:
        return self._data["runs"].setdefault(date, {})

    def record(
        self,
        game: str,
        task_id: str,
        status: str,
        detail: str = "",
        date: str | None = None,
    ) -> dict[str, Any]:
        date = date or today_str()
        with self._lock:
            entry = {
                "status": status,
                "detail": detail[:2000],
                "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            self._day(date).setdefault(game, {})[task_id] = entry
            self.save()
            return entry

    def get(self, game: str, task_id: str, date: str | None = None) -> dict[str, Any] | None:
        date = date or today_str()
        return self._data["runs"].get(date, {}).get(game, {}).get(task_id)

    def is_done(self, game: str, task_id: str, date: str | None = None) -> bool:
        entry = self.get(game, task_id, date)
        return bool(entry and entry.get("status") == "success")

    def day_summary(self, date: str | None = None) -> dict[str, Any]:
        date = date or today_str()
        return self._data["runs"].get(date, {})

    def all_runs(self) -> dict[str, Any]:
        return self._data["runs"]

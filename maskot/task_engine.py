"""Orbi görev kayıt motoru: sohbet isteklerini ve araç adımlarını kalıcı olarak izler."""
from __future__ import annotations

import uuid
import json
import os
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

from .constants import TASKS_PATH
import threading

_LOCK = threading.RLock()

def _load_tasks():
    try:
        if TASKS_PATH.exists():
            data = json.loads(TASKS_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
    except Exception:
        pass
    return []

def _save_tasks(data):
    try:
        TASKS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = TASKS_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data[-100:], ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, TASKS_PATH)
    except Exception:
        pass


class TaskEngine:
    def __init__(self) -> None:
        self._tasks: List[dict] = _load_tasks()
        if not isinstance(self._tasks, list):
            self._tasks = []
        self._active_id: Optional[str] = None

    @staticmethod
    def _now() -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")

    def _save(self) -> None:
        with _LOCK:
            _save_tasks(self._tasks)

    def start(self, title: str, plan: Optional[List[str]] = None) -> str:
        task_id = uuid.uuid4().hex[:12]
        self._tasks.append({
            "id": task_id, "title": title[:240], "status": "running",
            "created_at": self._now(), "updated_at": self._now(),
            "steps": [{"label": str(x)[:160], "status": "planned", "detail": "Planlanan adım", "at": self._now()} for x in (plan or [])[:8]], "summary": ""
        })
        self._active_id = task_id
        self._save()
        return task_id

    def add_step(self, label: str, status: str = "running", detail: str = "") -> None:
        task = self._active()
        if not task:
            return
        task["steps"].append({"label": str(label)[:160], "status": status,
                              "detail": str(detail)[:300], "at": self._now()})
        task["updated_at"] = self._now()
        self._save()

    def finish(self, status: str, summary: str = "") -> None:
        task = self._active()
        if not task:
            return
        task["status"] = status
        if status == "completed":
            for step in task.get("steps", []):
                if step.get("status") == "running":
                    step["status"] = "completed"
        task["summary"] = str(summary)[:500]
        task["updated_at"] = self._now()
        self._active_id = None
        self._save()

    def _active(self) -> Optional[dict]:
        return next((t for t in reversed(self._tasks) if t.get("id") == self._active_id), None)

    def all(self) -> List[dict]:
        return list(reversed(self._tasks[-100:]))

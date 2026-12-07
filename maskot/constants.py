"""Ortak sabitler: günlük kaydı, platform bayrakları, dosya yolları ve çalışma zamanı paylaşımı."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Dict


log = logging.getLogger("ai_maskot")

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
PLATFORM_KEY = "win" if IS_WIN else ("mac" if IS_MAC else "linux")

APP_DIR = Path.home() / ".ai_maskot"
CONFIG_PATH = APP_DIR / "config.json"
SCRIPT_DIR = Path(__file__).resolve().parent.parent   # proje kökü (assets/ burada aranır)

MAX_TOOL_ROUNDS = 6
MAX_HISTORY = 20
HISTORY_PATH = APP_DIR / "history.json"
CHAT_SESSIONS_PATH = APP_DIR / "chat_sessions.json"
MEMORY_PATH = APP_DIR / "memory.json"
REMINDERS_PATH = APP_DIR / "reminders.json"
FOCUS_PATH = APP_DIR / "focus.json"
TODOS_PATH = APP_DIR / "todos.json"
TASKS_PATH = APP_DIR / "tasks.json"
DAILY_STATE_PATH = APP_DIR / "daily_state.json"
LOG_PATH = APP_DIR / "maskot.log"
CRASH_PATH = APP_DIR / "crash.log"
RUNTIME: Dict[str, object] = {"cfg": None}   # araçların ayarlara erişmesi için (MascotWindow doldurur)

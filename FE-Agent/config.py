# FE-Agent Configuration
# Most machine-specific values are read from environment variables.
# You can place them in FE-Agent/.env and keep .env out of GitHub.

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"


def _parse_bool(value, default=False):
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _parse_int(value, default=0):
    if value is None or value == "":
        return default
    try:
        return int(value, 0)
    except ValueError:
        return default


def _parse_float(value, default=0.0):
    if value is None or value == "":
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _load_env_file(path):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as env_file:
        for line in env_file:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


_load_env_file(str(ENV_PATH))

# ── API ──────────────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")

# ── Toggles ──────────────────────────────────────────────────────────────────
USE_RAM = _parse_bool(os.environ.get("USE_RAM"), True)
USE_VISION = _parse_bool(os.environ.get("USE_VISION"), False)

# ── Emulator / VBA-M settings ─────────────────────────────────────────────────
VBA_EXE_PATH = os.environ.get("VBA_EXE_PATH", "")
VBA_WINDOW_TITLE = os.environ.get("VBA_WINDOW_TITLE", "VisualBoyAdvance")
ROM_PATH = os.environ.get("ROM_PATH", "")
ROM_NAME = os.environ.get("ROM_NAME", "")

# ── Paths ────────────────────────────────────────────────────────────────────
LOG_DIR = "./logs"
PROMPT_FILE = "./prompts/system_prompt.txt"

# ── GBA Memory (set by calibrate.py — do not edit manually) ─────────────────
GBA_EWRAM_BASE = _parse_int(os.environ.get("GBA_EWRAM_BASE"), 0)

# ── VBA-M Default Key Mapping (GBA button → Windows virtual key code) ────────
# These match VBA-M's out-of-the-box keyboard defaults. If you've remapped
# keys in VBA-M's preferences, update these values to match.
VBA_KEY_MAP = {
    "A": 0x0D,  # Enter
    "B": 0x08,  # Backspace
    "START": 0x10,  # Shift
    "SELECT": 0x51,  # Q
    "UP": 0x57,  # W
    "DOWN": 0x53,  # S
    "LEFT": 0x41,  # A
    "RIGHT": 0x44,  # D
    "L": 0x52,  # R
    "R": 0x45,  # E
}

# ── Agent Behavior ───────────────────────────────────────────────────────────
MAX_TURNS_PER_CHAPTER = _parse_int(os.environ.get("MAX_TURNS_PER_CHAPTER"), 200)
TURN_DELAY_SECONDS = _parse_float(os.environ.get("TURN_DELAY_SECONDS"), 5.0)

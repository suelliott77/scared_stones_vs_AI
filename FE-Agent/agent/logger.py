# agent/logger.py
# Writes one JSON entry per agent turn to a run log file.

import json
import os
from datetime import datetime
from config import LOG_DIR, USE_VISION


class RunLogger:
    def __init__(self):
        os.makedirs(LOG_DIR, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_path = os.path.join(LOG_DIR, f"run_{timestamp}.json")
        self.entries = []
        print(f"[Logger] Logging to {self.log_path}")

    def log_turn(
        self,
        turn_number: int,
        game_state: dict,
        action: dict,
        outcome: str,
    ):
        entry = {
            "turn":            turn_number,
            "chapter":         game_state.get("chapter"),
            "phase":           game_state.get("phase"),
            "timestamp":       datetime.now().isoformat(),
            "vision_used":     USE_VISION and game_state.get("screenshot_b64") is not None,
            "player_units":    game_state.get("player_units", []),
            "enemy_units":     game_state.get("enemy_units", []),
            "claude_reasoning": action.get("reasoning", ""),
            "action":          {k: v for k, v in action.items() if k != "reasoning"},
            "outcome":         outcome,
        }
        self.entries.append(entry)
        self._flush()

    def _flush(self):
        """Write all entries to disk after every turn."""
        with open(self.log_path, "w", encoding="utf-8") as f:
            json.dump(self.entries, f, indent=2)

    def summary(self) -> str:
        total = len(self.entries)
        if total == 0:
            return "No turns logged."
        last = self.entries[-1]
        chapter = last.get("chapter", "?")
        units_alive = len([u for u in last.get("player_units", []) if u.get("hp", 0) > 0])
        return (
            f"Run ended after {total} turns. "
            f"Final chapter: {chapter}. "
            f"Units still alive: {units_alive}. "
            f"Log: {self.log_path}"
        )

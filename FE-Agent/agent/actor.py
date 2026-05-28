# agent/actor.py
# Translates Claude's action dict into GBA button presses via pywin32.
# Sends WM_KEYDOWN / WM_KEYUP messages directly to the VBA-M window — no focus required.

import time
import win32api
import win32con
import win32gui
from config import TURN_DELAY_SECONDS, VBA_KEY_MAP, VBA_WINDOW_TITLE


def _find_vbam_hwnd() -> int:
    """Find the VBA-M window handle, with fallback to partial title match."""
    hwnd = win32gui.FindWindow(None, VBA_WINDOW_TITLE)
    if hwnd:
        return hwnd
    found = []
    def _cb(h, _):
        title = win32gui.GetWindowText(h)
        if "VisualBoyAdvance" in title:
            found.append(h)
    win32gui.EnumWindows(_cb, None)
    if found:
        return found[0]
    raise RuntimeError(
        "Could not find VBA-M window.\n"
        "Make sure VBA-M is open and check VBA_WINDOW_TITLE in config.py."
    )


class Actor:
    def __init__(self):
        self.hwnd = _find_vbam_hwnd()
        title = win32gui.GetWindowText(self.hwnd)
        print(f"[Actor] Found VBA-M window: '{title}' (hwnd={self.hwnd})")
        # Track cursor position so we know where it is between actions.
        # Will be set from game state on first execute() call.
        self._cursor_x: int | None = None
        self._cursor_y: int | None = None

    def _press(self, button: str, times: int = 1, delay: float = 0.10):
        """Send a GBA button press to VBA-M."""
        vk = VBA_KEY_MAP.get(button.upper())
        if vk is None:
            print(f"[Actor] Unknown button: {button}")
            return
        for _ in range(times):
            win32api.PostMessage(self.hwnd, win32con.WM_KEYDOWN, vk, 0)
            time.sleep(0.06)
            win32api.PostMessage(self.hwnd, win32con.WM_KEYUP, vk, 0)
            time.sleep(delay)

    def _move_cursor(self, target_x: int, target_y: int, from_x: int, from_y: int):
        """Move the map cursor from (from_x, from_y) to (target_x, target_y)."""
        dx = target_x - from_x
        dy = target_y - from_y
        if dx > 0:
            self._press("RIGHT", times=dx)
        elif dx < 0:
            self._press("LEFT",  times=abs(dx))
        if dy > 0:
            self._press("DOWN",  times=dy)
        elif dy < 0:
            self._press("UP",    times=abs(dy))

    def execute(self, action: dict, game_state: dict) -> str:
        """Execute the action returned by the decider. Returns a short outcome string."""
        act        = action.get("action", "end_turn")
        unit_id    = action.get("unit_id")
        target_x   = action.get("target_x")
        target_y   = action.get("target_y")
        target_uid = action.get("target_unit_id")

        # Wait for any ongoing animations to finish before acting
        time.sleep(TURN_DELAY_SECONDS)

        # ── End turn ─────────────────────────────────────────────────────────────
        if act == "end_turn":
            # Open map menu with START.
            # FE8 map menu is circular: pressing UP from the first item wraps to
            # the last item, which is always "End".  One UP + A is reliable.
            self._press("START")
            time.sleep(0.5)
            self._press("UP")   # wrap to last item = End
            time.sleep(0.2)
            self._press("A")
            # Cursor returns to first player unit after turn ends
            self._cursor_x = None
            self._cursor_y = None
            return "end_turn executed"

        # ── Unit actions: move / wait / attack / heal ─────────────────────────────
        elif act in ("move", "wait", "attack", "heal"):
            # Find the unit we're controlling
            player_units = game_state.get("player_units", [])
            unit = next((u for u in player_units if u["unit_id"] == unit_id), None)
            if unit is None and player_units:
                unit = player_units[0]   # fall back to first unit
            if unit is None:
                return f"unit {unit_id} not found"

            unit_x, unit_y = unit["x"], unit["y"]

            # ── KEY FIX: At the start of each player phase, FE8 places the
            # cursor on the first unacted player unit (Eirika).  We must NOT
            # move the cursor from (0,0) to the unit — it's ALREADY THERE.
            # Only move the cursor if we're somewhere other than the unit's tile.
            cur_x = self._cursor_x if self._cursor_x is not None else unit_x
            cur_y = self._cursor_y if self._cursor_y is not None else unit_y

            # Navigate to unit if cursor isn't already there
            if cur_x != unit_x or cur_y != unit_y:
                self._move_cursor(unit_x, unit_y, cur_x, cur_y)
                time.sleep(0.2)

            # Select the unit
            self._press("A")
            time.sleep(0.4)
            self._cursor_x = unit_x
            self._cursor_y = unit_y

            # ── Move cursor to destination ────────────────────────────────────────
            dest_x = target_x if target_x is not None else unit_x
            dest_y = target_y if target_y is not None else unit_y

            if dest_x != unit_x or dest_y != unit_y:
                self._move_cursor(dest_x, dest_y, unit_x, unit_y)
                time.sleep(0.2)

            # Confirm the destination tile (opens action menu)
            self._press("A")
            time.sleep(0.5)
            self._cursor_x = dest_x
            self._cursor_y = dest_y

            # ── Action menu ───────────────────────────────────────────────────────
            if act in ("move", "wait"):
                # "Wait" is always the LAST item in the action menu.
                # FE8 action menu is circular — UP from first item wraps to last (Wait).
                self._press("UP")   # wrap to last item = Wait
                time.sleep(0.2)
                self._press("A")
                return f"unit {unit_id} {'waited' if act == 'wait' else 'moved'} to ({dest_x},{dest_y})"

            elif act == "attack":
                # "Attack" is normally the FIRST item — just confirm it.
                self._press("A")
                time.sleep(0.3)
                # Confirm the first available target
                self._press("A")
                return f"unit {unit_id} attacked toward ({dest_x},{dest_y})"

            elif act == "heal":
                # Navigate down to "Staff" then confirm target
                self._press("DOWN")
                time.sleep(0.1)
                self._press("A")
                time.sleep(0.3)
                self._press("A")
                return f"unit {unit_id} healed target {target_uid}"

        # ── Generic menu fallback ─────────────────────────────────────────────────
        elif act == "menu_select":
            option_index = target_x or 0
            for _ in range(option_index):
                self._press("DOWN")
            self._press("A")
            return f"menu option {option_index} selected"

        else:
            print(f"[Actor] Unknown action: {act}")
            return f"unknown action: {act}"

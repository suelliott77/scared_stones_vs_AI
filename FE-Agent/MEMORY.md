# FE-Agent — Project Memory

## What This Project Is

An AI agent that plays **Fire Emblem: The Sacred Stones** on the VisualBoyAdvance-M (VBA-M) emulator. The agent observes game state, reasons about what move to make, executes inputs via Lua scripting, and logs every decision. The goal is to see how far Claude can get through the game autonomously.

---

## Owner

- **Name:** Sutton Elliott
- **Machine:** Windows PC
- **Python path:** C:\Python314\python.exe
- **VBA-M path:** Wherever Sutton has it installed (confirm on first session)
- **ROM:** Fire Emblem — The Sacred Stones (USA).gba (location TBD by Sutton)
- **Project folder:** Wherever this Cowork folder lives

---

## Architecture Overview

```
Agent Loop (Python)
  │
  ├── [OBSERVE] Game State Sources (toggleable)
  │       ├── Toggle A: RAM Reader  — fast, cheap, structured (DEFAULT ON)
  │       └── Toggle B: Vision      — screenshot → Claude Vision API (DEFAULT OFF)
  │
  ├── [DECIDE] Claude API (claude-sonnet-4-20250514)
  │       └── Receives game state, returns next action + reasoning
  │
  ├── [ACT] Lua Bridge
  │       └── VBA-M Lua script receives action, sends button inputs
  │
  └── [LOG] Run Logger
          └── JSON file, one entry per turn
```

---

## Tech Stack

| Layer | Tool |
|---|---|
| Emulator | VisualBoyAdvance-M (VBA-M) |
| Lua Bridge | VBA-M built-in Lua scripting API |
| Agent Controller | Python 3.x |
| AI Decision Layer | Claude API (claude-sonnet-4-20250514) |
| Vision (optional) | Pillow + Claude vision API |
| Memory Reading | Python ctypes or pymem (read VBA-M process RAM) |
| Logging | JSON, one file per run |

---

## Project Phases

### Phase 1 — Lua Bridge (START HERE)
- Write a Lua script that runs inside VBA-M
- Expose: button input sender, RAM read function, screenshot trigger
- Test: manually trigger a button press from Lua console

### Phase 2 — RAM State Extractor
- Identify Sacred Stones RAM addresses for:
  - Current chapter/map
  - Each unit: HP, max HP, position (x, y), class, alive/dead
  - Enemy units: same fields
  - Current phase (player/enemy/other)
  - Cursor position
- Build Python functions to poll these addresses via the Lua bridge

### Phase 3 — Agent Loop
- Python loop: read state → build prompt → call Claude API → parse action → send to Lua bridge
- Action vocabulary: move unit, attack, wait, end turn, menu navigation
- Include reasoning field in Claude's response (structured JSON output)

### Phase 4 — Vision Toggle
- Capture VBA-M window screenshot using Pillow/pygetwindow
- Send as base64 image to Claude API alongside (or instead of) RAM state
- Controlled by config flag: `USE_VISION = True / False`

### Phase 5 — Logger
- Write one JSON entry per agent turn:
  - Turn number, chapter, timestamp
  - Full game state snapshot
  - Claude's reasoning
  - Action taken
  - Whether vision was used
  - Outcome (what happened after the action)
- Save to /logs/run_<timestamp>.json

---

## Key Files (to be created)

```
FE-Agent/
├── MEMORY.md                  ← this file
├── README.md                  ← project brief (human readable)
├── config.py                  ← toggles, paths, API settings
├── main.py                    ← entry point, runs the agent loop
├── lua/
│   └── bridge.lua             ← Lua script loaded into VBA-M
├── agent/
│   ├── observer.py            ← RAM reader + vision capture
│   ├── decider.py             ← Claude API call + response parser
│   ├── actor.py               ← sends actions to Lua bridge
│   └── logger.py              ← writes run logs
├── ram/
│   └── sacred_stones_map.py   ← RAM address constants for Sacred Stones
├── logs/
│   └── (run logs go here)
└── prompts/
    └── system_prompt.txt      ← Claude's system prompt for the game agent
```

---

## Sacred Stones RAM Addresses (GBA)

These are known community-documented addresses. Verify against a RAM watch in VBA-M before trusting them in production.

| Data | Address | Type |
|---|---|---|
| Current chapter | 0x0202BCF0 | u8 |
| Current phase | 0x0202AE30 | u8 (0=player, 1=enemy) |
| Unit array base | 0x0202BE00 | struct array |
| Unit struct size | 0x48 bytes | — |
| Unit HP offset | +0x07 | u8 |
| Unit max HP offset | +0x08 | u8 |
| Unit X offset | +0x10 | u8 |
| Unit Y offset | +0x11 | u8 |
| Unit class offset | +0x04 | u8 |
| Unit alive flag | +0x01 | u8 (0=alive, nonzero=dead/empty) |

Enemy units start at a separate array — research needed in Phase 2.

---

## Claude Agent Prompt Design (Phase 3)

The system prompt should tell Claude:
- It is playing Fire Emblem: The Sacred Stones as an autonomous agent
- Its goal is to survive and complete chapters
- It receives structured game state (JSON) and must return a structured action (JSON)
- It should reason step-by-step before committing to an action
- Fire Emblem is a turn-based tactical RPG — positioning and weapon triangle matter

Response format Claude should return:
```json
{
  "reasoning": "...",
  "action": "move | attack | wait | end_turn | menu_select",
  "unit_id": 0,
  "target_x": 5,
  "target_y": 3,
  "target_unit_id": null
}
```

---

## Config Flags (config.py)

```python
USE_VISION = False          # Toggle Claude vision API on/off
USE_RAM = True              # Toggle RAM reading on/off
VBA_WINDOW_TITLE = "VisualBoyAdvance"
ROM_NAME = "Fire Emblem - The Sacred Stones (USA)"
CLAUDE_MODEL = "claude-sonnet-4-20250514"
LOG_DIR = "./logs"
LUA_BRIDGE_PORT = 8765      # If using socket-based Lua bridge
```

---

## Notes & Decisions

- Input method: **Lua scripting** (not pyautogui) — cleaner, no focus/window issues
- Vision is optional and off by default to save tokens
- Logging every turn is non-negotiable — the logs ARE the experiment data
- Start with Prologue / Chapter 1 to validate the loop before going further
- Do not attempt to hardcode strategy — let Claude reason from state

---

## Session Log

*(Add entries here as work progresses)*

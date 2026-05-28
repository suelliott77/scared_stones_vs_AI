# agent/decider.py
# Sends game state to Claude API and parses the action response.

import json
import anthropic
from pathlib import Path
from config import ANTHROPIC_API_KEY, CLAUDE_MODEL, PROMPT_FILE, USE_VISION

# Load system prompt once at import time
_system_prompt = Path(PROMPT_FILE).read_text(encoding="utf-8")

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def _build_user_content(state: dict, turn_number: int) -> list:
    """Build the user message content block(s) for the API call."""

    # Serialize state without the screenshot for the text block
    state_for_text = {k: v for k, v in state.items() if k != "screenshot_b64"}
    state_for_text["turn_number"] = turn_number

    text_block = {
        "type": "text",
        "text": (
            f"Turn {turn_number}. Current game state:\n\n"
            f"```json\n{json.dumps(state_for_text, indent=2)}\n```\n\n"
            "What is your next action? Respond with only a JSON object."
        )
    }

    content = [text_block]

    # Append screenshot if vision is on and we have one
    if USE_VISION and state.get("screenshot_b64"):
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": state["screenshot_b64"],
            }
        })

    return content


def decide(state: dict, turn_number: int) -> dict:
    """
    Send game state to Claude and return the parsed action dict.
    Returns a dict with keys: reasoning, action, unit_id, target_x, target_y, target_unit_id
    """
    content = _build_user_content(state, turn_number)

    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1000,
        system=_system_prompt,
        messages=[
            {"role": "user", "content": content}
        ]
    )

    raw_text = response.content[0].text.strip()

    # Strip markdown fences if Claude wraps it anyway
    if raw_text.startswith("```"):
        raw_text = raw_text.split("```")[1]
        if raw_text.startswith("json"):
            raw_text = raw_text[4:]
        raw_text = raw_text.strip()

    try:
        action = json.loads(raw_text)
    except json.JSONDecodeError as e:
        print(f"[Decider] Failed to parse Claude response: {e}")
        print(f"[Decider] Raw response: {raw_text}")
        # Safe fallback: end the turn
        action = {
            "reasoning": "Parse error — defaulting to end_turn for safety.",
            "action": "end_turn",
            "unit_id": None,
            "target_x": None,
            "target_y": None,
            "target_unit_id": None,
        }

    return action

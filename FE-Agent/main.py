# main.py
# FE-Agent entry point.
# Attaches to VBA-M process, then runs the observe → decide → act → log loop.

import time
import sys
from config import MAX_TURNS_PER_CHAPTER, USE_VISION
from agent.observer import Observer
from agent.decider  import decide
from agent.actor    import Actor
from agent.logger   import RunLogger


def main():
    print("=" * 60)
    print("  FE-Agent — Fire Emblem: Sacred Stones AI Runner")
    print("=" * 60)
    print(f"  Vision: {'ON' if USE_VISION else 'OFF'}")
    print()

    # ── Attach to VBA-M ──────────────────────────────────────────────────────
    print("[Main] Attaching to VBA-M...")
    try:
        observer = Observer()
        actor    = Actor()
    except RuntimeError as e:
        print(f"\n[Error] {e}")
        sys.exit(1)

    logger = RunLogger()
    print("[Main] Ready.\n")

    turn = 0

    # ── Main agent loop ───────────────────────────────────────────────────────
    try:
        while turn < MAX_TURNS_PER_CHAPTER:
            turn += 1
            print(f"\n── Turn {turn} " + "─" * 40)

            # 1. Observe
            state   = observer.observe()
            chapter = state.get("chapter", "?")
            phase   = state.get("phase", "?")
            p_units = state.get("player_units", [])
            e_units = state.get("enemy_units", [])

            print(f"   Chapter {chapter} | Phase: {phase}")
            print(f"   Player units: {len(p_units)} | Enemy units: {len(e_units)}")

            # Skip acting during enemy phase — just wait and re-poll
            if phase == "enemy":
                print("   [Waiting for player phase...]")
                time.sleep(3.0)
                turn -= 1
                continue

            # 2. Decide
            print("   Asking Claude for next action...")
            action = decide(state, turn)
            print(f"   Action  : {action.get('action')} (unit {action.get('unit_id')})")
            print(f"   Reason  : {action.get('reasoning', '')[:120]}...")

            # 3. Act
            outcome = actor.execute(action, state)
            print(f"   Outcome : {outcome}")

            # 4. Log
            logger.log_turn(turn, state, action, outcome)

            # TODO: detect chapter transition from RAM and reset turn counter

    except KeyboardInterrupt:
        print("\n\n[Main] Stopped by user.")

    except Exception as e:
        print(f"\n[Main] Unexpected error: {e}")
        import traceback
        traceback.print_exc()

    finally:
        print(f"\n{logger.summary()}")
        print("[Main] Done.")


if __name__ == "__main__":
    main()

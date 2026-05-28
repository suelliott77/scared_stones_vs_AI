# calibrate.py
# One-time setup tool. Run this BEFORE main.py to find where VBA-M
# has mapped GBA RAM in its process memory.
#
# How it works:
#   1. Attaches to the VBA-M process
#   2. Scans all readable memory for a byte pattern unique to Eirika's
#      unit struct at the start of the Prologue (Chapter 1)
#   3. Calculates the GBA EWRAM base offset from the match
#   4. Writes GBA_EWRAM_BASE to config.py automatically
#
# When to run:
#   - First time setup
#   - Any time you update VBA-M (the base address can shift)
#
# Requirements:
#   - VBA-M must be open
#   - Sacred Stones must be loaded at the Prologue map
#   - No units should have moved yet (Eirika must have full HP: 16/16)

import re
import ctypes
import ctypes.wintypes
import pymem
import pymem.exception

PROCESS_NAME    = "visualboyadvance-m.exe"
GBA_EWRAM_START = 0x02000000  # GBA virtual address where EWRAM begins

# ── Search pattern ────────────────────────────────────────────────────────────
# From VBA-M Memory Viewer at GBA address 0x0202BE50 (32-bit mode), we saw:
#   0880735C 01000001
#
# VBA-M's 32-bit viewer shows little-endian values, so the actual bytes in
# memory are the reverse of each 4-byte group:
#   0x0880735C stored little-endian → bytes: 5C 73 80 08  (GBA ROM pointer)
#   0x01000001 stored little-endian → bytes: 01 00 00 01
#
# This 8-byte sequence with a ROM pointer embedded is highly unique in EWRAM.
PATTERN          = bytes([0x5C, 0x73, 0x80, 0x08, 0x01, 0x00, 0x00, 0x01])
PATTERN_GBA_ADDR = 0x0202BE50  # GBA address where this pattern starts


# ── Windows memory scanning ───────────────────────────────────────────────────

class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BaseAddress",       ctypes.c_void_p),
        ("AllocationBase",    ctypes.c_void_p),
        ("AllocationProtect", ctypes.wintypes.DWORD),
        ("RegionSize",        ctypes.c_size_t),
        ("State",             ctypes.wintypes.DWORD),
        ("Protect",           ctypes.wintypes.DWORD),
        ("Type",              ctypes.wintypes.DWORD),
    ]

MEM_COMMIT    = 0x1000
PAGE_NOACCESS = 0x01
PAGE_GUARD    = 0x100
CHUNK_SIZE    = 4 * 1024 * 1024  # read large regions in 4 MB chunks to avoid OOM


def scan_process_for_pattern(pm: pymem.Pymem, pattern: bytes) -> list[int]:
    """Scan all readable committed memory regions for a byte pattern."""
    matches = []
    address = 0
    mbi = MEMORY_BASIC_INFORMATION()
    mbi_size = ctypes.sizeof(mbi)
    regions_scanned = 0
    bytes_scanned = 0

    while True:
        result = ctypes.windll.kernel32.VirtualQueryEx(
            pm.process_handle,
            ctypes.c_void_p(address),
            ctypes.byref(mbi),
            mbi_size
        )
        if not result:
            break

        base = mbi.BaseAddress or 0
        size = mbi.RegionSize

        # Only skip truly unreadable pages — no size cap
        if (mbi.State == MEM_COMMIT
                and not (mbi.Protect & PAGE_NOACCESS)):
            # Read large regions in chunks so we don't allocate huge buffers at once
            offset = 0
            while offset < size:
                chunk_size = min(CHUNK_SIZE, size - offset)
                try:
                    data = pm.read_bytes(base + offset, chunk_size)
                    idx = 0
                    # Overlap by pattern length so we don't miss cross-chunk matches
                    while True:
                        pos = data.find(pattern, idx)
                        if pos == -1:
                            break
                        matches.append(base + offset + pos)
                        idx = pos + 1
                    bytes_scanned += chunk_size
                    regions_scanned += 1
                except Exception:
                    pass
                offset += chunk_size

        address = base + size
        if address >= 0x7FFFFFFFFFFF:  # 64-bit user-mode ceiling
            break

    print(f"[Calibrate] Scanned {regions_scanned} regions ({bytes_scanned / 1024 / 1024:.1f} MB total)")
    return matches


# ── Config writer ─────────────────────────────────────────────────────────────

def write_base_to_config(ewram_base: int):
    config_path = "config.py"
    with open(config_path, "r", encoding="utf-8") as f:
        content = f.read()

    new_line = f"GBA_EWRAM_BASE = 0x{ewram_base:08X}"
    if "GBA_EWRAM_BASE" in content:
        content = re.sub(r"GBA_EWRAM_BASE\s*=\s*0x[0-9A-Fa-f]+", new_line, content)
    else:
        content += f"\n# ── GBA Memory (set by calibrate.py) ────────────────────────────────────────\n{new_line}\n"

    with open(config_path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"[Calibrate] Written to config.py: {new_line}")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  FE-Agent — Calibration Tool")
    print("=" * 60)
    print()
    print("This scans VBA-M's process memory to find the GBA RAM base address.")
    print()
    print("Before continuing:")
    print("  1. VBA-M must be open")
    print("  2. Sacred Stones must be loaded at the PROLOGUE (Chapter 1)")
    print("  3. No units should have acted yet (Eirika HP must be 16/16)")
    print()
    input("Press Enter when ready...")
    print()

    print(f"[Calibrate] Attaching to {PROCESS_NAME}...")
    try:
        pm = pymem.Pymem(PROCESS_NAME)
    except pymem.exception.ProcessNotFound:
        print(f"\n[Error] Could not find {PROCESS_NAME}.")
        print("Make sure VBA-M is open with the game running.")
        return

    print(f"[Calibrate] Attached (PID {pm.process_id})")
    print(f"[Calibrate] Scanning for ROM pointer pattern at GBA 0x{PATTERN_GBA_ADDR:08X}: {PATTERN.hex(' ')}")
    print("            (this may take 10-30 seconds...)")
    print()

    matches = scan_process_for_pattern(pm, PATTERN)

    if not matches:
        print("[Error] Pattern not found.")
        print()
        print("Possible reasons:")
        print("  - The Prologue hasn't started yet (try loading a save on Chapter 1)")
        print("  - A unit has already moved (Eirika's HP may have changed)")
        print("  - The RAM addresses differ in this ROM version")
        print()
        print("Try using VBA-M's Memory Viewer (Tools → Memory Viewer) to verify")
        print("that address 0x0202BE07 shows the value 0x10 (16) for Eirika's HP.")
        return

    # Calculate EWRAM base from each match and validate by reading known addresses
    offset = PATTERN_GBA_ADDR - GBA_EWRAM_START

    # Key GBA addresses to validate against — values that should be in-range for prologue
    CHAPTER_GBA   = 0x0202BCF0  # chapter ID: should be 0–22
    PHASE_GBA     = 0x0202AE30  # phase: 0 = player, 1 = enemy (informational only)

    def read_u8_at(base, gba_addr):
        try:
            return pm.read_uchar(base + (gba_addr - GBA_EWRAM_START))
        except Exception:
            return None

    print(f"[Calibrate] Found {len(matches)} match(es) — validating each:")
    candidates = []
    for i, proc_addr in enumerate(matches):
        ewram_base = proc_addr - offset
        chapter    = read_u8_at(ewram_base, CHAPTER_GBA)
        phase      = read_u8_at(ewram_base, PHASE_GBA)
        # Primary check: chapter must be a valid Sacred Stones chapter (0–22).
        # Phase is informational only — the phase address may read unexpected values
        # when the game is in a cutscene, prep screen, or world map state.
        valid = chapter is not None and 0 <= chapter <= 22
        if valid and phase not in (0, 1, 2):
            tag = "✓ VALID (chapter ok; phase unexpected — may be cutscene/prep screen)"
        elif valid:
            tag = "✓ VALID"
        else:
            tag = "✗ skip"
        print(f"  [{i}] EWRAM base: 0x{ewram_base:016X}  chapter={chapter}  phase={phase}  {tag}")
        if valid:
            candidates.append((i, ewram_base, chapter, phase))
    print()

    if not candidates:
        print("[Error] No valid candidates — chapter ID out of range for all matches.")
        print("Make sure you're on the battle map and the chapter is loaded.")
        return

    if len(candidates) == 1:
        chosen_base = candidates[0][1]
        print(f"[Calibrate] Auto-selected index [{candidates[0][0]}] (only valid match).")
    else:
        print("Multiple valid candidates found (VBA-M likely has save-state copies).")
        print("Pick the one with the lowest index — that's typically the live game state.")
        valid_indices = [str(c[0]) for c in candidates]
        idx_str = input(f"Enter index [{valid_indices[0]}]: ").strip() or valid_indices[0]
        chosen = next(c for c in candidates if str(c[0]) == idx_str)
        chosen_base = chosen[1]

    print()
    write_base_to_config(chosen_base)
    print()
    print("[Calibrate] Done! You can now run main.py.")


if __name__ == "__main__":
    main()

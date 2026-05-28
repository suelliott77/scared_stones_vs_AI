# dump_ram.py
# Diagnostic tool — run this with VBA-M open at the Prologue map (Eirika HP 16/16).
# Dumps the GBA EWRAM region around the unit array so we can map out the struct layout.
#
# Usage:
#   python dump_ram.py
#
# What it does:
#   1. Attaches to VBA-M using the calibrated GBA_EWRAM_BASE from config.py
#   2. Hex-dumps GBA 0x0202BC00–0x0202BF80 (the area containing unit data)
#   3. Searches for the HP=16 pattern (0x10 0x10) to locate Eirika's unit struct
#   4. For each candidate, prints a struct breakdown with stat annotations
#   5. Prints a best-guess sacred_stones_map.py patch

import sys
import pymem
import pymem.exception
from config import GBA_EWRAM_BASE

GBA_EWRAM_START   = 0x02000000
DUMP_START        = 0x0202BC00   # start of our dump window
DUMP_END          = 0x0202D000   # wider range to catch enemy array (total 0x1400 = 5120 bytes)
BYTES_PER_ROW     = 16

# ── Eirika's known Prologue stats (for matching / annotation) ─────────────────
EIRIKA_KNOWN = {
    "hp":     16,   # 0x10
    "maxhp":  16,   # 0x10
    "str":     4,
    "lck":     5,
    "skl":     9,
    "def":     5,
    "res":     1,
    "con":     5,
    "lvl":     1,
}

# Candidate struct sizes to try when back-tracking from HP match
CANDIDATE_STRUCT_SIZES = [0x48, 0x44, 0x50, 0x4C]
ARRAY_BASES_TO_TRY = [0x0202BE00, 0x0202BDA0, 0x0202BE10]


def to_proc(gba_addr: int) -> int:
    return GBA_EWRAM_BASE + (gba_addr - GBA_EWRAM_START)


def read_region(pm: pymem.Pymem, gba_start: int, length: int) -> bytes:
    """Read a GBA memory region in small chunks, filling unreadable pages with 0xFF."""
    CHUNK = 16  # read 16 bytes at a time — small enough to avoid crossing bad pages
    result = bytearray()
    for offset in range(0, length, CHUNK):
        chunk_len = min(CHUNK, length - offset)
        try:
            chunk = pm.read_bytes(to_proc(gba_start + offset), chunk_len)
            result.extend(chunk)
        except Exception:
            # Unreadable page — fill with sentinel value 0xFF so the dump is still full-length
            result.extend(b'\xFF' * chunk_len)
    return bytes(result)


def hexdump(data: bytes, base_addr: int, highlight: set = None):
    """Print a hex dump with optional highlighted offsets."""
    highlight = highlight or set()
    for row in range(0, len(data), BYTES_PER_ROW):
        addr = base_addr + row
        chunk = data[row:row + BYTES_PER_ROW]
        hex_parts = []
        for i, b in enumerate(chunk):
            mark = ">" if (row + i) in highlight else " "
            hex_parts.append(f"{mark}{b:02X}")
        hex_str = " ".join(hex_parts)
        ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        print(f"  {addr:08X}:  {hex_str:<{BYTES_PER_ROW * 4}}  {ascii_str}")


def find_hp_candidates(data: bytes, base_gba: int) -> list[int]:
    """Find GBA addresses where two consecutive bytes look like (maxHP, curHP) pairs.
    We look for: 16/16 (Eirika), 30/30 (Seth full), 30/anything (Seth damaged),
    and any byte pair where both values are 1–40 (plausible HP range for enemies too)."""
    candidates = []
    for i in range(len(data) - 1):
        a, b = data[i], data[i + 1]
        # Both values must be in a plausible HP range (1–40) and current <= max
        if 1 <= a <= 40 and 1 <= b <= a:
            candidates.append(base_gba + i)
    return candidates


def try_struct_at(data: bytes, base_gba: int, struct_gba: int, struct_size: int):
    """
    Print a structured breakdown assuming unit struct starts at struct_gba.
    data is the full dump starting at base_gba.
    """
    offset_in_data = struct_gba - base_gba
    if offset_in_data < 0 or offset_in_data + struct_size > len(data):
        print(f"    [Out of dump range — can't show struct at 0x{struct_gba:08X}]")
        return

    raw = data[offset_in_data:offset_in_data + struct_size]
    print(f"\n  ── Struct at GBA 0x{struct_gba:08X} ({struct_size:#x} bytes) ──")
    for i, b in enumerate(raw):
        print(f"    +{i:02X}  0x{b:02X}  ({b:3d})", end="")
        # Annotate based on common FE8 stat values
        if b == EIRIKA_KNOWN["hp"] and i + 1 < len(raw) and raw[i + 1] == EIRIKA_KNOWN["maxhp"]:
            print("  ← HP current (16) OK", end="")
        elif i > 0 and raw[i - 1] == EIRIKA_KNOWN["hp"] and b == EIRIKA_KNOWN["maxhp"]:
            print("  ← HP max (16) OK", end="")
        elif b == EIRIKA_KNOWN["str"]:
            print(f"  ← could be STR ({b})", end="")
        elif b == EIRIKA_KNOWN["skl"]:
            print(f"  ← could be SKL ({b})", end="")
        elif b == EIRIKA_KNOWN["def"]:
            print(f"  ← could be DEF ({b})", end="")
        elif b == EIRIKA_KNOWN["res"]:
            print(f"  ← could be RES ({b})", end="")
        elif b == EIRIKA_KNOWN["lck"]:
            print(f"  ← could be LCK ({b})", end="")
        elif b == EIRIKA_KNOWN["con"]:
            print(f"  ← could be CON ({b})", end="")
        elif b == 0x01:
            print(f"  ← could be classId=0x01 (Lord) or charId=0x01 (Eirika)", end="")
        print()


def main():
    print("=" * 70)
    print("  FE-Agent — RAM Diagnostic Dump")
    print("=" * 70)
    print()

    if GBA_EWRAM_BASE == 0:
        print("[Error] GBA_EWRAM_BASE is 0 in config.py. Run calibrate.py first.")
        sys.exit(1)

    print(f"  GBA_EWRAM_BASE = 0x{GBA_EWRAM_BASE:016X}")
    print()

    print("[Dump] Attaching to visualboyadvance-m.exe...")
    try:
        pm = pymem.Pymem("visualboyadvance-m.exe")
    except pymem.exception.ProcessNotFound:
        print("[Error] VBA-M not found. Open VBA-M with Sacred Stones loaded.")
        sys.exit(1)
    print(f"[Dump] Attached (PID {pm.process_id})")
    print()

    # ── Sanity-check: try to read the calibration anchor byte ────────────────
    # The pattern 5C 73 80 08 should be at GBA 0x0202BE50 if EWRAM base is correct.
    print("[Dump] Sanity-checking GBA_EWRAM_BASE...")
    try:
        anchor = pm.read_bytes(to_proc(0x0202BE50), 4)
        if anchor == bytes([0x5C, 0x73, 0x80, 0x08]):
            print(f"[Dump] OK Calibration anchor confirmed at GBA 0x0202BE50: {anchor.hex(' ')}")
        else:
            print(f"[Dump] FAIL Anchor mismatch at GBA 0x0202BE50: got {anchor.hex(' ')} — expected 5C 73 80 08")
            print()
            print("  GBA_EWRAM_BASE in config.py is stale.")
            print("  VBA-M's RAM address changes every time it is restarted.")
            print()
            print("  ► Close this script, run calibrate.py, then re-run dump_ram.py")
            print("    without closing VBA-M in between.")
            sys.exit(1)
    except Exception as e:
        print(f"[Dump] FAIL Could not read calibration anchor: {e}")
        print()
        print("  GBA_EWRAM_BASE in config.py is stale (VBA-M was likely restarted).")
        print()
        print("  ► Close this script, run calibrate.py, then re-run dump_ram.py")
        print("    without closing VBA-M in between.")
        sys.exit(1)
    print()

    # ── Read the dump region ──────────────────────────────────────────────────
    length = DUMP_END - DUMP_START
    print(f"[Dump] Reading GBA 0x{DUMP_START:08X}–0x{DUMP_END:08X} ({length} bytes)...")
    data = read_region(pm, DUMP_START, length)
    print()

    # ── Full hex dump ─────────────────────────────────────────────────────────
    print("─" * 70)
    print("  FULL HEX DUMP")
    print("─" * 70)
    # Find HP=16/16 positions to highlight
    hp_offsets = set()
    for gba_addr in find_hp_candidates(data, DUMP_START):
        off = gba_addr - DUMP_START
        hp_offsets.add(off)
        hp_offsets.add(off + 1)

    hexdump(data, DUMP_START, highlight=hp_offsets)
    print()

    # ── HP pattern search ─────────────────────────────────────────────────────
    print("─" * 70)
    print("  HP=16/16 PATTERN SEARCH (looking for 0x10 0x10 pairs)")
    print("─" * 70)
    hp_candidates = find_hp_candidates(data, DUMP_START)
    if not hp_candidates:
        print("  No 0x10 0x10 pairs found in this region.")
        print("  Make sure you're at the Prologue map with Eirika at full HP (16/16).")
    else:
        print(f"  Found {len(hp_candidates)} pair(s):")
        for gba_addr in hp_candidates:
            print(f"    GBA 0x{gba_addr:08X}  (HP at +0 / MaxHP at +1)")
        print()

        # For each HP candidate, back-calculate possible struct starts
        print("─" * 70)
        print("  STRUCT BOUNDARY ANALYSIS")
        print("─" * 70)
        for hp_addr in hp_candidates:
            hp_offset_in_struct = hp_addr - DUMP_START
            print(f"\n  If HP is at GBA 0x{hp_addr:08X}:")
            for sz in CANDIDATE_STRUCT_SIZES:
                for base in ARRAY_BASES_TO_TRY:
                    if hp_addr < base:
                        continue
                    relative = hp_addr - base
                    # How many full structs fit before this address?
                    idx = relative // sz
                    struct_start = base + idx * sz
                    hp_off_in_struct = hp_addr - struct_start
                    if 0 <= hp_off_in_struct < sz:
                        print(f"    Array base 0x{base:08X}, struct_size={sz:#x}: "
                              f"struct[{idx}] @ 0x{struct_start:08X}, HP at offset +{hp_off_in_struct:#x}")
                        try_struct_at(data, DUMP_START, struct_start, sz)
                        break  # only show first valid base per struct size

    # ── Print specific addresses for verification ─────────────────────────────
    print()
    print("─" * 70)
    print("  KEY ADDRESS SPOT-CHECKS")
    print("─" * 70)

    def spot_check(label, gba_addr, note=""):
        off = gba_addr - DUMP_START
        if 0 <= off < len(data):
            val = data[off]
            print(f"  {label:35s}  GBA 0x{gba_addr:08X}  =  0x{val:02X}  ({val:3d})  {note}")
        else:
            print(f"  {label:35s}  GBA 0x{gba_addr:08X}  [outside dump range]")

    spot_check("chapter_id",        0x0202BCF0, "expect 0x00 (Prologue)")
    spot_check("phase",             0x0202AE30, "expect 0x00 (player phase)")
    spot_check("Eirika HP?",        0x0202BEA6, "expect 0x10 (16)")
    spot_check("Eirika maxHP?",     0x0202BEA7, "expect 0x10 (16)")
    spot_check("unit_array_base+0", 0x0202BE00, "first byte of slot 0")
    spot_check("unit_array_base+1", 0x0202BE01, "second byte of slot 0")
    spot_check("slot0+0x48",        0x0202BE48, "first byte of slot 1 (if stride=0x48)")
    spot_check("slot0+0x50",        0x0202BE50, "first byte of slot 1 (if stride=0x50)")
    spot_check("BEA0",              0x0202BEA0, "start of row containing HP")
    spot_check("BEA0+1",            0x0202BEA1, "")
    spot_check("BEA0+2",            0x0202BEA2, "")
    spot_check("BEA0+3",            0x0202BEA3, "")

    print()
    print("─" * 70)
    print("  COPY THIS OUTPUT AND SHARE IT TO GET sacred_stones_map.py FIXED.")
    print("─" * 70)
    print()


if __name__ == "__main__":
    main()

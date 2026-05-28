# agent/observer.py
# Reads GBA game state directly from VBA-M process memory using pymem.
# No Lua bridge required — attaches to the VBA-M process and reads RAM directly.

import base64
import io
import pymem
import pymem.exception
from config import GBA_EWRAM_BASE, USE_VISION, VBA_WINDOW_TITLE
from ram.sacred_stones_map import (
    CHAPTER_ID, CURRENT_PHASE,
    UNIT_ARRAY_BASE, UNIT_STRUCT_SIZE,
    ENEMY_ARRAY_BASE, ENEMY_STRUCT_SIZE,
    UnitOffset, CLASS_NAMES,
    PCHAR_DATA_NAMES, PCLASS_DATA_NAMES, is_valid_rom_ptr,
    ALLEGIANCE_PLAYER, ALLEGIANCE_NPC, ALLEGIANCE_ENEMY,
)

# GBA virtual address where EWRAM begins
GBA_EWRAM_START  = 0x02000000
MAX_PLAYER_SLOTS = 16   # FE8 player unit array capacity
MAX_ENEMY_SLOTS  = 50   # scan up to this many enemy slots


class RAMReader:
    """Reads GBA RAM from VBA-M's process memory via pymem."""

    def __init__(self):
        try:
            self.pm = pymem.Pymem("visualboyadvance-m.exe")
        except pymem.exception.ProcessNotFound:
            raise RuntimeError(
                "Could not attach to visualboyadvance-m.exe.\n"
                "Make sure VBA-M is open with Sacred Stones loaded."
            )
        if GBA_EWRAM_BASE == 0:
            raise RuntimeError(
                "GBA_EWRAM_BASE is 0 in config.py.\n"
                "Run calibrate.py first to find the correct base address."
            )
        self.ewram_base = GBA_EWRAM_BASE
        print(f"[Observer] Attached to VBA-M (PID {self.pm.process_id})")
        print(f"[Observer] GBA EWRAM base: 0x{self.ewram_base:08X}")

    def _to_process_addr(self, gba_addr: int) -> int:
        """Convert a GBA EWRAM address (0x02xxxxxx) to a VBA-M process address."""
        return self.ewram_base + (gba_addr - GBA_EWRAM_START)

    def read_u8(self, gba_addr: int) -> int:
        return self.pm.read_uchar(self._to_process_addr(gba_addr))

    def read_u32(self, gba_addr: int) -> int:
        """Read a 4-byte little-endian unsigned int from GBA address space."""
        return self.pm.read_uint(self._to_process_addr(gba_addr))


def _read_units(reader: RAMReader, array_base: int, struct_size: int,
                max_slots: int, required_allegiance: int) -> list[dict]:
    """
    Scan an array of unit structs and return those matching the required faction.

    required_allegiance:
      ALLEGIANCE_PLAYER (0x02) → player-controlled units
      ALLEGIANCE_ENEMY  (0x80) → any unit with the enemy flag bit set (byte & 0x80)
    """
    units = []
    for i in range(max_slots):
        base = array_base + (i * struct_size)
        try:
            # Unit is alive if pCharData is a valid GBA ROM pointer.
            pchar_data = reader.read_u32(base + UnitOffset.PCHAR_DATA)
            if not is_valid_rom_ptr(pchar_data):
                continue

            hp_max = reader.read_u8(base + UnitOffset.HP_MAX)
            if hp_max == 0:
                continue  # dead or empty

            # Filter by faction / allegiance
            allegiance = reader.read_u8(base + UnitOffset.ALLEGIANCE)
            if required_allegiance == ALLEGIANCE_ENEMY:
                if not (allegiance & ALLEGIANCE_ENEMY):
                    continue  # not an enemy
            else:
                if allegiance != required_allegiance:
                    continue  # wrong faction

            pclass_data = reader.read_u32(base + UnitOffset.PCLASS_DATA)
            char_name   = PCHAR_DATA_NAMES.get(pchar_data,  f"Unit#{i}")
            class_name  = PCLASS_DATA_NAMES.get(pclass_data, f"Class@0x{pclass_data:08X}")

            units.append({
                "unit_id":    i,
                "char_name":  char_name,
                "class_name": class_name,
                "hp":         reader.read_u8(base + UnitOffset.HP_CURRENT),
                "hp_max":     hp_max,
                "x":          reader.read_u8(base + UnitOffset.POS_X),
                "y":          reader.read_u8(base + UnitOffset.POS_Y),
                "allegiance": allegiance,
            })
        except Exception:
            continue
    return units


def _capture_screenshot_b64() -> str | None:
    """Capture the VBA-M window and return as a base64-encoded PNG string."""
    try:
        import pygetwindow as gw
        from PIL import ImageGrab

        windows = gw.getWindowsWithTitle(VBA_WINDOW_TITLE)
        if not windows:
            # Try partial title match in case ROM name is in the title bar
            windows = [w for w in gw.getAllWindows() if "VisualBoyAdvance" in w.title]
        if not windows:
            print("[Observer] VBA-M window not found for screenshot.")
            return None

        win = windows[0]
        bbox = (win.left, win.top, win.right, win.bottom)
        img = ImageGrab.grab(bbox)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()
    except Exception as e:
        print(f"[Observer] Screenshot failed: {e}")
        return None


def _scan_unit_region(reader: RAMReader,
                      gba_start: int = 0x0202BE00,
                      gba_end:   int = 0x0202C000
                      ) -> dict[str, list[dict]]:
    """
    Brute-force scan of a GBA memory region for unit structs.
    Reads the region in one shot, then walks every 4-byte aligned position
    looking for valid ROM pCharData pointers.  Classifies found units by
    the allegiance byte at UnitOffset.ALLEGIANCE relative to the pCharData field.

    Returns {"player": [...], "ally": [...], "enemy": [...]}
    """
    PCHAR_OFF  = UnitOffset.PCHAR_DATA   # = 0x04
    ALLEG_OFF  = UnitOffset.ALLEGIANCE   # = 0x0F  (relative to struct start)
    HP_MAX_OFF = UnitOffset.HP_MAX       # = 0x16
    HP_CUR_OFF = UnitOffset.HP_CURRENT   # = 0x17
    POS_X_OFF  = UnitOffset.POS_X        # = 0x18
    POS_Y_OFF  = UnitOffset.POS_Y        # = 0x19
    PCLASS_OFF = UnitOffset.PCLASS_DATA  # = 0x08

    length = gba_end - gba_start
    try:
        data = reader.pm.read_bytes(reader._to_process_addr(gba_start), length)
    except Exception:
        # Fall back to chunk-by-chunk if single read fails
        CHUNK = 0x1000
        parts = []
        for off in range(0, length, CHUNK):
            try:
                parts.append(reader.pm.read_bytes(
                    reader._to_process_addr(gba_start + off),
                    min(CHUNK, length - off)))
            except Exception:
                parts.append(bytes(min(CHUNK, length - off)))
        data = b"".join(parts)

    result = {"player": [], "ally": [], "enemy": []}
    seen_pchar = set()   # deduplicate — same unit might match at multiple offsets

    for i in range(0, len(data) - PCLASS_OFF - 4, 4):
        # i is the offset of pCharData within 'data'
        # struct_start is i - PCHAR_OFF bytes back
        struct_off = i - PCHAR_OFF
        if struct_off < 0:
            continue

        b = data[i:i+4]
        pchar = int.from_bytes(b, 'little')
        if not is_valid_rom_ptr(pchar):
            continue
        if pchar in seen_pchar:
            continue

        # Read fields relative to struct start
        def rb(off):
            idx = struct_off + off
            return data[idx] if 0 <= idx < len(data) else 0

        def ru32(off):
            idx = struct_off + off
            if idx + 4 > len(data):
                return 0
            return int.from_bytes(data[idx:idx+4], 'little')

        allegiance  = rb(ALLEG_OFF)
        hp_max      = rb(HP_MAX_OFF)
        hp_cur      = rb(HP_CUR_OFF)
        pos_x       = rb(POS_X_OFF)
        pos_y       = rb(POS_Y_OFF)
        pclass_data = ru32(PCLASS_OFF)

        if hp_max == 0 or hp_max > 60:   # sanity — skip obviously invalid
            continue

        struct_gba = gba_start + struct_off
        char_name  = PCHAR_DATA_NAMES.get(pchar,  f"Unit@0x{pchar:08X}")
        class_name = PCLASS_DATA_NAMES.get(pclass_data, f"Class@0x{pclass_data:08X}")

        entry = {
            "unit_id":    struct_gba,   # GBA address of struct (unique per unit)
            "char_name":  char_name,
            "class_name": class_name,
            "hp":         hp_cur,
            "hp_max":     hp_max,
            "x":          pos_x,
            "y":          pos_y,
            "allegiance": allegiance,
        }
        seen_pchar.add(pchar)

        if allegiance == ALLEGIANCE_PLAYER:
            result["player"].append(entry)
        elif allegiance == ALLEGIANCE_NPC:
            result["ally"].append(entry)
        elif allegiance & ALLEGIANCE_ENEMY:
            result["enemy"].append(entry)

    return result


def _find_player_units_ewram(reader: RAMReader) -> list[tuple[int, int, int, int]]:
    """
    Brute-force EWRAM scan for player-faction unit structs.
    Reads EWRAM in 4KB chunks, then walks each chunk looking for:
      - valid GBA ROM pointer at candidate offset (pCharData position)
      - allegiance == 0x02 at that candidate + (ALLEGIANCE - PCHAR_DATA)
      - hp_max > 0 and <= 40 at candidate + (HP_MAX - PCHAR_DATA)
    Returns list of (gba_addr_of_pchar, pchar_value, hp_max, hp_current).
    """
    EWRAM_START  = 0x02000000
    EWRAM_END    = 0x02040000   # full 256 KB
    CHUNK_SIZE   = 0x1000       # 4 KB at a time
    ALLEG_OFF    = UnitOffset.ALLEGIANCE - UnitOffset.PCHAR_DATA   # relative to pCharData
    HP_MAX_OFF   = UnitOffset.HP_MAX     - UnitOffset.PCHAR_DATA
    HP_CUR_OFF   = UnitOffset.HP_CURRENT - UnitOffset.PCHAR_DATA

    results = []
    for chunk_start in range(EWRAM_START, EWRAM_END, CHUNK_SIZE):
        try:
            data = reader.pm.read_bytes(reader._to_process_addr(chunk_start), CHUNK_SIZE)
        except Exception:
            continue
        # Walk every 4-byte aligned position within the chunk
        for off in range(0, CHUNK_SIZE - 4, 4):
            # Read 4-byte little-endian as potential pCharData
            b = data[off:off+4]
            val = int.from_bytes(b, 'little')
            if not is_valid_rom_ptr(val):
                continue
            # Check allegiance and HP at expected struct offsets
            a_off = off + ALLEG_OFF
            m_off = off + HP_MAX_OFF
            c_off = off + HP_CUR_OFF
            if a_off < 0 or m_off >= CHUNK_SIZE or c_off >= CHUNK_SIZE:
                continue
            alleg  = data[a_off] if a_off >= 0 else 0
            hp_max = data[m_off]
            hp_cur = data[c_off]
            if alleg == ALLEGIANCE_PLAYER and 0 < hp_max <= 40:
                gba_addr = chunk_start + off
                results.append((gba_addr, val, hp_max, hp_cur))
    return results


def _debug_scan_slots(reader: RAMReader, array_base: int, struct_size: int,
                      num_slots: int, label: str):
    """Print raw pCharData, hp_max, and allegiance for every slot — helps diagnose filter issues."""
    print(f"[Observer] {label} raw slot scan (base=0x{array_base:08X}, stride=0x{struct_size:02X}):")
    found_any = False
    for i in range(num_slots):
        base = array_base + (i * struct_size)
        try:
            pchar  = reader.read_u32(base + UnitOffset.PCHAR_DATA)
            hp_max = reader.read_u8(base + UnitOffset.HP_MAX)
            alleg  = reader.read_u8(base + UnitOffset.ALLEGIANCE)
            if pchar != 0 or hp_max != 0:
                valid = is_valid_rom_ptr(pchar)
                print(f"    Slot {i:02d} GBA 0x{base:08X}: pCharData=0x{pchar:08X} "
                      f"({'ROM' if valid else 'BAD':3s})  hp_max={hp_max:3d}  "
                      f"allegiance=0x{alleg:02X}")
                found_any = True
        except Exception as e:
            print(f"    Slot {i:02d}: read error — {e}")
    if not found_any:
        print(f"    (all slots empty)")


class Observer:
    def __init__(self):
        self.reader = RAMReader()

        # Quick slot scan to confirm what we're reading (remove after initial debugging)
        _debug_scan_slots(self.reader, UNIT_ARRAY_BASE,  UNIT_STRUCT_SIZE,  4, "Player array")
        _debug_scan_slots(self.reader, ENEMY_ARRAY_BASE, ENEMY_STRUCT_SIZE, 4, "Enemy array")

    def observe(self) -> dict:
        """Return structured game state, with optional screenshot."""
        chapter   = self.reader.read_u8(CHAPTER_ID)
        phase_raw = self.reader.read_u8(CURRENT_PHASE)
        return {
            "chapter":  chapter,
            "phase":    "player" if phase_raw == 0 else "enemy",
            # Player units: allegiance == 0x02 (player-controlled)
            "player_units": _read_units(
                self.reader, UNIT_ARRAY_BASE, UNIT_STRUCT_SIZE,
                MAX_PLAYER_SLOTS, ALLEGIANCE_PLAYER
            ),
            # Enemy units: allegiance has enemy flag (0x80) set.
            # Scans both player and enemy array bases since the layout is not fully confirmed.
            "enemy_units": _read_units(
                self.reader, ENEMY_ARRAY_BASE, ENEMY_STRUCT_SIZE,
                MAX_ENEMY_SLOTS, ALLEGIANCE_ENEMY
            ),
            "screenshot_b64": _capture_screenshot_b64() if USE_VISION else None,
        }

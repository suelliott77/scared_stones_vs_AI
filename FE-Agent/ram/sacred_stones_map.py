# ram/sacred_stones_map.py
# Known RAM addresses for Fire Emblem: The Sacred Stones (USA, GBA)
# Verified against live memory dump from VBA-M 2.2.2 on 2026-05-28.

# ── Map / Chapter ─────────────────────────────────────────────────────────────
CHAPTER_ID      = 0x0202BCF0   # u8 — current chapter (0 = Prologue) ✓ verified
CURRENT_PHASE   = 0x0202AE30   # u8 — 0 = player phase, 1 = enemy phase
                                #      (phase address is approximate — chapter is primary check)

# ── Player Unit Array ─────────────────────────────────────────────────────────
# Battle-state address confirmed via EWRAM-wide scan on 2026-05-28.
# Eirika found at slot 0 (0x0201D7F0), pCharData=0x08803D64, HP 16/16.
# NOTE: 0x0202BE00 is the save/setup area — not the live combat array.
UNIT_ARRAY_BASE  = 0x0201D7F0  # Base of live player combat unit array ✓ confirmed
UNIT_STRUCT_SIZE = 0x48        # Each unit entry is 0x48 (72) bytes ✓

# Offsets within each unit struct:
class UnitOffset:
    # ── Alive detection ──────────────────────────────────────────────────────
    # The unit is alive/active if the 4-byte pCharData pointer (offset +0x04) is
    # a valid GBA ROM address (0x08000000–0x0DFFFFFF).
    # Empty slots have 0x00000000 here; garbage slots have non-ROM values.
    # Eirika's pCharData = 0x08803D64 (confirmed).
    PCHAR_DATA  = 0x04   # u32 — ROM pointer to CharacterData struct

    # ── Identity ─────────────────────────────────────────────────────────────
    UNIT_ID     = 0x0C   # u8  — character ID (0x01 = Eirika confirmed via level/charId byte)
    PCLASS_DATA = 0x08   # u32 — ROM pointer to ClassData struct

    # ── Combat stats ─────────────────────────────────────────────────────────
    HP_MAX      = 0x16   # u8  — max HP    (Eirika = 16 ✓, Seth = 30 — confirmed order)
    HP_CURRENT  = 0x17   # u8  — current HP (Eirika = 16 ✓)

    # ── Allegiance / faction ─────────────────────────────────────────────────
    # Distinguishes player units from NPC allies and enemies.
    # 0x02 = player-controlled, 0x01 = NPC/ally (green), 0x80+ = enemy
    ALLEGIANCE  = 0x0F   # u8  — faction byte (confirmed from live dump)

    # ── Map position ─────────────────────────────────────────────────────────
    # +0x28/+0x29 read as 0 (units off-map or field not populated until first move).
    # +0x18/+0x19 show plausible tile coordinates during battle — using those.
    POS_X       = 0x18   # u8  — map column (tentative, verify post-first-move)
    POS_Y       = 0x19   # u8  — map row    (tentative)

# ── Known pCharData pointers → character name ─────────────────────────────────
# Populated from live memory; add more as you discover them.
PCHAR_DATA_NAMES = {
    0x08803D64: "Eirika",
    # 0x08XXXXXX: "Seth",   ← add after running dump_ram.py on Chapter 1
}

# ── Known pClassData pointers → class name ────────────────────────────────────
PCLASS_DATA_NAMES = {
    0x080871B8: "Lord (Eirika)",
    # add more as discovered
}

# ── Alive check helper ────────────────────────────────────────────────────────
GBA_ROM_START = 0x08000000
GBA_ROM_END   = 0x0DFFFFFF

def is_valid_rom_ptr(value: int) -> bool:
    """Return True if value looks like a real GBA ROM pointer (not null/garbage)."""
    return GBA_ROM_START <= value <= GBA_ROM_END


# ── Allegiance constants ──────────────────────────────────────────────────────
ALLEGIANCE_PLAYER = 0x02   # player-controlled (Eirika, Seth in Ch1+)
ALLEGIANCE_NPC    = 0x01   # green/ally unit (Seth in Prologue)
ALLEGIANCE_ENEMY  = 0x80   # enemy flag — byte & 0x80 != 0 means hostile

# ── Enemy Unit Array ──────────────────────────────────────────────────────────
# Observed: 1 enemy at GBA 0x0202BEC8 (pCharData=0x08804B34, allegiance=0x81).
# This address does NOT align with stride 0x48 from 0x0202BE00 — the enemy array
# may use a different base or the game uses a unified array with gaps.
# Current approach: scan a wide range and classify by allegiance byte.
ENEMY_ARRAY_BASE  = 0x0202BEC8  # first observed enemy struct (confirmed)
ENEMY_STRUCT_SIZE = 0x48        # assumed same layout


# ── Class ID lookup (legacy — used for fallback name display) ─────────────────
CLASS_NAMES = {
    0x01: "Lord (Eirika)",
    0x02: "Lord (Ephraim)",
    0x05: "Knight",
    0x06: "Cavalier",
    0x07: "Soldier",
    0x0B: "Archer",
    0x0F: "Mage",
    0x10: "Cleric",
    0x11: "Troubadour",
    0x13: "Fighter",
    0x14: "Pirate",
    0x15: "Brigand",
    0x1E: "Shaman",
    0x23: "Wyvern Rider",
    0x29: "Hero",
    0x2E: "Paladin",
    0x35: "Sage",
    0x39: "Bishop",
}


# ── Helper ────────────────────────────────────────────────────────────────────
def unit_address(index: int, enemy: bool = False) -> int:
    """Return the GBA base address of the unit at the given index."""
    base = ENEMY_ARRAY_BASE if enemy else UNIT_ARRAY_BASE
    size = ENEMY_STRUCT_SIZE if enemy else UNIT_STRUCT_SIZE
    return base + (index * size)

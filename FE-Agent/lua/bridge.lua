-- lua/bridge.lua
-- Load this script inside VBA-M via Tools → Lua Scripting → New Lua Script Window
-- It opens a local socket server that the Python agent connects to.
-- The Python agent sends a command, this script executes it and returns a response.

local socket = require("socket")  -- LuaSocket (bundled with VBA-M)

local HOST = "127.0.0.1"
local PORT = 8765

-- ── Button map ───────────────────────────────────────────────────────────────
-- VBA-M joypad button constants
local BUTTONS = {
    A      = 0x0001,
    B      = 0x0002,
    SELECT = 0x0004,
    START  = 0x0008,
    RIGHT  = 0x0010,
    LEFT   = 0x0020,
    UP     = 0x0040,
    DOWN   = 0x0080,
    R      = 0x0100,
    L      = 0x0200,
}

-- ── Helpers ───────────────────────────────────────────────────────────────────
local function read_u8(addr)
    return memory.readbyte(addr)
end

local function read_u16(addr)
    return memory.readword(addr)
end

-- Press a button for one frame, then release
local function press_button(btn_name)
    local mask = BUTTONS[btn_name]
    if not mask then return end
    joypad.set(1, { [btn_name] = true })
    emu.frameadvance()
    joypad.set(1, {})
    emu.frameadvance()
end

-- ── Game state reader ─────────────────────────────────────────────────────────
local UNIT_BASE  = 0x0202BE00
local UNIT_SIZE  = 0x48
local ENEMY_BASE = 0x0202C070  -- unverified, may need adjustment
local MAX_UNITS  = 20

local function read_units(base, max)
    local units = {}
    for i = 0, max - 1 do
        local addr = base + (i * UNIT_SIZE)
        local alive_flag = read_u8(addr + 0x01)
        if alive_flag == 0 then  -- 0 = slot occupied/alive
            local unit = {
                index     = i,
                class_id  = read_u8(addr + 0x04),
                hp        = read_u8(addr + 0x07),
                hp_max    = read_u8(addr + 0x08),
                x         = read_u8(addr + 0x10),
                y         = read_u8(addr + 0x11),
            }
            -- Skip obviously empty slots (no HP)
            if unit.hp_max > 0 then
                table.insert(units, unit)
            end
        end
    end
    return units
end

local function get_game_state()
    local chapter = read_u8(0x0202BCF0)
    local phase   = read_u8(0x0202AE30)  -- 0=player, 1=enemy

    local player_units = read_units(UNIT_BASE, MAX_UNITS)
    local enemy_units  = read_units(ENEMY_BASE, MAX_UNITS)

    -- Serialize to a simple pipe-delimited string for easy Python parsing
    -- Format: chapter|phase|PUNITS|EUNITS
    -- Each unit: index,class,hp,hp_max,x,y
    local function serialize_units(units)
        local parts = {}
        for _, u in ipairs(units) do
            table.insert(parts, string.format(
                "%d,%d,%d,%d,%d,%d",
                u.index, u.class_id, u.hp, u.hp_max, u.x, u.y
            ))
        end
        return table.concat(parts, ";")
    end

    return string.format(
        "%d|%d|%s|%s",
        chapter, phase,
        serialize_units(player_units),
        serialize_units(enemy_units)
    )
end

-- ── Socket server ─────────────────────────────────────────────────────────────
print("[FE-Agent] Starting Lua bridge on " .. HOST .. ":" .. PORT)

local server = assert(socket.bind(HOST, PORT))
server:settimeout(0)  -- non-blocking so emulator doesn't freeze

local client = nil

-- Command dispatcher
-- Commands from Python:
--   STATE           → return serialized game state
--   PRESS:<BTN>     → press a button (A, B, UP, DOWN, LEFT, RIGHT, START, SELECT, L, R)
--   FRAME           → advance one frame
--   PING            → health check

local function handle_command(cmd)
    cmd = cmd:match("^%s*(.-)%s*$")  -- trim whitespace

    if cmd == "STATE" then
        return get_game_state()

    elseif cmd:sub(1, 6) == "PRESS:" then
        local btn = cmd:sub(7):upper()
        press_button(btn)
        return "OK"

    elseif cmd == "FRAME" then
        emu.frameadvance()
        return "OK"

    elseif cmd == "PING" then
        return "PONG"

    else
        return "ERR:unknown command"
    end
end

-- Main loop — runs alongside emulator frames
emu.registerafter(function()
    -- Accept new connection if none active
    if not client then
        local c, err = server:accept()
        if c then
            c:settimeout(0)
            client = c
            print("[FE-Agent] Python agent connected.")
        end
    end

    -- Handle incoming command
    if client then
        local data, err = client:receive("*l")  -- read one line
        if data then
            local response = handle_command(data)
            client:send(response .. "\n")
        elseif err == "closed" then
            print("[FE-Agent] Client disconnected.")
            client = nil
        end
    end
end)

print("[FE-Agent] Bridge running. Waiting for Python agent...")

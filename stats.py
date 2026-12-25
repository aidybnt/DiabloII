import struct
import pymem
import pymem.process

from scenes import DEFAULT_SCENES

DB_PATH = "d2_farm_stats.db"
SCENE_ADDR = ("D2Client.dll", 0x11C310)
SPECS = [
    ("b_boss", "B Boss", "d2hackmap.dll", 0xDEB04C),
    ("s_super", "S 固定金怪", "d2hackmap.dll", 0xDEB050),
    ("r_rare", "R 金怪", "d2hackmap.dll", 0xDEB048),
    ("c_champ", "C 头目", "d2hackmap.dll", 0xDEB044),
    ("m_minion", "M 随从", "d2hackmap.dll", 0xDEB040),
    ("total", "Total", "d2hackmap.dll", 0xDEB054),
    ("loads", "Loads", "d2hackmap.dll", 0xDEB058),
]

TOTAL_ADDR = ("d2hackmap.dll", 0xDEB054)
pm = pymem.Pymem("Game.exe")

mod = pymem.process.module_from_name(pm.process_handle, TOTAL_ADDR[0])
if mod is None:
    raise RuntimeError(f"未找到模块: {TOTAL_ADDR[0]}")

raw = pm.read_bytes(mod.lpBaseOfDll + TOTAL_ADDR[1], 4)
total = struct.unpack("<I", raw)[0]
print("Total:", total)
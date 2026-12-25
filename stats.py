import struct
import time
import pymem
import pymem.exception
import pymem.process

SCENE_ADDR = ("D2Client.dll", 0x11C310)
DIFF_ADDR = ("D2Client.dll", 0x11C390)
PLAYERS_ADDR = ("d2hackmap.dll", 0x465960)
DIFF_NAMES = {0: "普通", 1: "噩梦", 2: "地狱"}

STATS = [
    ("今日场次", "d2hackmap.dll", 0xDEB058),
    ("今日刷怪", "d2hackmap.dll", 0xDEB054),
    ("BOSS", "d2hackmap.dll", 0xDEB04C),
    ("固定金怪", "d2hackmap.dll", 0xDEB050),
    ("金怪", "d2hackmap.dll", 0xDEB048),
    ("头目", "d2hackmap.dll", 0xDEB044),
    ("随从", "d2hackmap.dll", 0xDEB040),
]

pm = pymem.Pymem("Game.exe")
bases: dict[str, int] = {}

def target_of(mod_name: str, offset: int) -> int:
    key = mod_name.lower()
    if key not in bases:
        mod = pymem.process.module_from_name(pm.process_handle, mod_name)
        if mod is None:
            raise RuntimeError(f"未找到模块: {mod_name}")
        bases[key] = mod.lpBaseOfDll
    return bases[key] + offset

def read_u32(addr: int) -> int:
    return struct.unpack("<I", pm.read_bytes(addr, 4))[0]

scene_target = target_of(*SCENE_ADDR)
diff_target = target_of(*DIFF_ADDR)
players_target = target_of(*PLAYERS_ADDR)
stat_targets = [(label, target_of(mod, off)) for label, mod, off in STATS]
last_len = 0

def show_line(text: str) -> None:
    global last_len
    pad = " " * max(0, last_len - len(text))
    print(f"\r{text}{pad}", end="", flush=True)
    last_len = len(text)

try:
    while True:
        try:
            level_id = read_u32(scene_target)
            values = {label: read_u32(addr) for label, addr in stat_targets}
            diff_val = read_u32(diff_target)
            players = read_u32(players_target)
        except (pymem.exception.MemoryReadError, pymem.exception.WinAPIError):
            show_line("状态: 游戏已完全退出")
            print()
            break

        stats_text = " | ".join(f"{label}:{values[label]}" for label, _ in stat_targets)
        if not (0 < level_id < 256):
            show_line(f"状态: 主界面/选人中 | {stats_text}")
        else:
            diff_text = DIFF_NAMES.get(diff_val, f"未知({diff_val})")
            show_line(f"状态: 游戏中 | 难度:{diff_text} | PP:{players} | {stats_text}")

        time.sleep(0.5)
except KeyboardInterrupt:
    print()

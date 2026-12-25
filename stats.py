import struct            # 把内存读出的原始字节翻译成整数
import time              # 控制每次读取之间的等待间隔
from datetime import datetime

import pymem             # 连接并读取目标进程内存
import pymem.exception   # 显式导入异常类型，用来判断游戏进程是否退出
import pymem.process     # 显式导入进程模块，用来查找 DLL 的起始地址
import sqlite_utils      # 轻量 SQLite 封装库，直接传字典自动建表/补列
from scenes import DEFAULT_SCENES

DB_PATH = "d2_farm_stats.db"

# 固定配置：(模块名, 相对该模块基址的十六进制偏移)
SCENE_ADDR = ("D2Client.dll", 0x11C310)    # 场景 ID：房间内为 1~136，主界面/选人界面为 0
DIFF_ADDR = ("D2Client.dll", 0x11C390)     # 难度编号：0=普通，1=噩梦，2=地狱
PLAYERS_ADDR = ("d2hackmap.dll", 0x465960) # 当前实际生效的 PP 数
DIFF_NAMES = {0: "普通", 1: "噩梦", 2: "地狱"}

# 需要统计的 7 项数据：(显示名称, 模块名, 偏移)
STATS = [
    ("今日场次", "d2hackmap.dll", 0xDEB058),  # Loads
    ("今日刷怪", "d2hackmap.dll", 0xDEB054),  # Total
    ("BOSS", "d2hackmap.dll", 0xDEB04C),      # B Boss
    ("固定金怪", "d2hackmap.dll", 0xDEB050),  # S 固定金怪
    ("金怪", "d2hackmap.dll", 0xDEB048),      # R 金怪
    ("头目", "d2hackmap.dll", 0xDEB044),      # C 头目
    ("随从", "d2hackmap.dll", 0xDEB040),      # M 随从
]
KILL_LABELS = ["今日刷怪", "BOSS", "固定金怪", "金怪", "头目", "随从"]

db = sqlite_utils.Database(DB_PATH)
try:
    pm = pymem.Pymem("Game.exe")
except pymem.exception.ProcessNotFound:
    print("游戏未启动")
    raise SystemExit(0)


bases: dict[str, int] = {}    # 缓存各 DLL 的加载基址，避免循环里重复查找


def target_of(mod_name: str, offset: int) -> int:
    """计算“模块本次加载基址 + 固定偏移”，得到最终内存地址。"""
    key = mod_name.lower()
    if key not in bases:
        mod = pymem.process.module_from_name(pm.process_handle, mod_name)
        if mod is None:
            raise RuntimeError(f"未找到模块: {mod_name}")
        bases[key] = mod.lpBaseOfDll
    return bases[key] + offset


def read_u32(addr: int) -> int:
    """从指定内存地址读取 4 字节，按小端序无符号整数返回。"""
    return struct.unpack("<I", pm.read_bytes(addr, 4))[0]


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def scene_name_of(level_id: int) -> str:
    return DEFAULT_SCENES.get(level_id, f"未知场景({level_id})")


# 启动时先把所有目标地址算好，后面循环里直接读
scene_target = target_of(*SCENE_ADDR)
diff_target = target_of(*DIFF_ADDR)
players_target = target_of(*PLAYERS_ADDR)
stat_targets = [(label, target_of(mod, off)) for label, mod, off in STATS]
last_len = 0  # 记录上一行字符数，用来补空格盖掉旧尾巴


def show_line(text: str) -> None:
    """用回车符 \r 回到行首原地覆盖，不换行也不清屏闪烁。"""
    global last_len
    pad = " " * max(0, last_len - len(text))
    print(f"\r{text}{pad}", end="", flush=True)
    last_len = len(text)


def save_kill_delta(level_id: int, diff_text: str, players: int, deltas: dict[str, int]) -> None:
    """1) 每次击杀变动：往 kill_deltas 表写一条场景增量。"""
    row = {
        "时间": now_str(),
        "场景ID": level_id,
        "场景": scene_name_of(level_id),
        "难度": diff_text,
        "PP": players,
        **deltas,
    }
    db["kill_deltas"].insert(row, alter=True)


def save_run_summary(run_start_values: dict[str, int], end_values: dict[str, int], diff_text: str, players: int) -> None:
    """2) 每次小退回主界面：往 run_summaries 表写一条本场小结。"""
    gains = {k: max(0, end_values[k] - run_start_values[k]) for k in KILL_LABELS}
    row = {
        "结束时间": now_str(),
        "难度": diff_text,
        "PP": players,
        "场次编号": end_values["今日场次"],
        **gains,
    }
    db["run_summaries"].insert(row, alter=True)


def save_daily_total(last_values: dict[str, int]) -> None:
    """3) 完全退出游戏时：按当天日期覆盖更新 daily_totals 表里的当天总计。"""
    today = datetime.now().strftime("%Y-%m-%d")
    row = {
        "日期": today,
        "更新时间": now_str(),
        **last_values,
    }
    db["daily_totals"].upsert(row, pk="日期", alter=True)


in_game = False
run_start_values: dict[str, int] | None = None
last_in_game_ctx: tuple[int, str, int, dict[str, int]] | None = None
last_values: dict[str, int] | None = None

try:
    while True:
        try:
            level_id = read_u32(scene_target)
            values = {label: read_u32(addr) for label, addr in stat_targets}
            diff_val = read_u32(diff_target)
            players = read_u32(players_target)
        except (pymem.exception.MemoryReadError, pymem.exception.WinAPIError):
            if in_game and run_start_values is not None and last_in_game_ctx is not None:
                _, prev_diff, prev_pp, prev_vals = last_in_game_ctx
                save_run_summary(run_start_values, prev_vals, prev_diff, prev_pp)
            if last_values is not None:
                save_daily_total(last_values)
            show_line("状态: 游戏已完全退出（已保存当天总计）")
            print()
            break

        last_values = values
        stats_text = " | ".join(f"{label}:{values[label]}" for label, _ in stat_targets)

        if not (0 < level_id < 256):
            # 刚从房间小退回主界面/选人界面 -> 保存本场小结
            if in_game and run_start_values is not None and last_in_game_ctx is not None:
                _, prev_diff, prev_pp, prev_vals = last_in_game_ctx
                save_run_summary(run_start_values, prev_vals, prev_diff, prev_pp)
            in_game = False
            run_start_values = None
            last_in_game_ctx = None
            show_line(f"状态: 主界面/选人中 | {stats_text}")
        else:
            diff_text = DIFF_NAMES.get(diff_val, f"未知({diff_val})")
            if not in_game:
                # 刚进入新房间，记录开局基准值
                in_game = True
                run_start_values = values.copy()
            elif last_in_game_ctx is not None:
                # 对比上一拍，击杀数变大就归属到上一拍所在的场景记一条增量
                prev_lid, prev_diff, prev_pp, prev_vals = last_in_game_ctx
                deltas = {k: max(0, values[k] - prev_vals[k]) for k in KILL_LABELS}
                if any(deltas.values()):
                    save_kill_delta(prev_lid, prev_diff, prev_pp, deltas)

            last_in_game_ctx = (level_id, diff_text, players, values)
            show_line(f"状态: 游戏中 | 难度:{diff_text} | PP:{players} | {stats_text}")

        time.sleep(0.5)
except KeyboardInterrupt:
    if last_values is not None:
        save_daily_total(last_values)
    print()

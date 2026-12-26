import struct
import time
from datetime import datetime

import pymem
import pymem.exception
import pymem.process
import sqlite_utils
from PySide6.QtCore import QThread, Signal
from scenes import DEFAULT_SCENES

# ==================== 1. 基础配置与内存偏移 ====================
# 本地 SQLite 数据库文件名，界面端通过导入 DB_PATH 与后台共用同一份文件
DB_PATH = "d2_farm_stats.db"
# 场景 ID、难度、玩家人数（PP）各自所在的模块名与相对偏移（RVA）
SCENE_ADDR = ("D2Client.dll", 0x11C310)
DIFF_ADDR = ("D2Client.dll", 0x11C390)
PLAYERS_ADDR = ("d2hackmap.dll", 0x465960)
DIFF_NAMES = {0: "普通", 1: "噩梦", 2: "地狱"}

# 需要读取的 7 项统计指标：(列名, 所属 DLL, 相对偏移)
STATS = [
    ("今日场次", "d2hackmap.dll", 0xDEB058),
    ("今日刷怪", "d2hackmap.dll", 0xDEB054),
    ("BOSS", "d2hackmap.dll", 0xDEB04C),
    ("固定金怪", "d2hackmap.dll", 0xDEB050),
    ("金怪", "d2hackmap.dll", 0xDEB048),
    ("头目", "d2hackmap.dll", 0xDEB044),
    ("随从", "d2hackmap.dll", 0xDEB040),
]
# 参与击杀差值（delta）计算的 6 个击杀类字段（不含“今日场次”）
KILL_LABELS = ["今日刷怪", "BOSS", "固定金怪", "金怪", "头目", "随从"]


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def scene_name_of(level_id: int) -> str:
    # 把数字场景 ID 翻译成中文地图名；字典里没收录时直接显示编号方便补录
    return DEFAULT_SCENES.get(level_id, f"未知场景({level_id})")


class FarmTrackerThread(QThread):
    # ==================== 2. 线程通信与启停开关 ====================
    # 子线程不能直接改 UI 控件，只能通过 Signal 把状态文字和刷新通知发给主窗口
    status_changed = Signal(str)
    data_updated = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._running = True

    def stop(self) -> None:
        # 关窗口时将标记置为 False，让外层和内层 while 循环自然退出
        self._running = False

    # ==================== 3. 数据库落盘方法 ====================
    def _add_to_daily_total(self, db, inc: dict[str, int]) -> None:
        # 按当天日期（YYYY-MM-DD）读取已有累计值，叠加本次增量 inc 后原地 upsert
        today = datetime.now().strftime("%Y-%m-%d")
        existing = {}
        if db["daily_totals"].exists():
            rows = list(db.query("SELECT * FROM daily_totals WHERE 日期 = ?", [today]))
            if rows:
                existing = rows[0]
        row = {"日期": today, "更新时间": now_str()}
        for label, _, _ in STATS:
            row[label] = int(existing.get(label) or 0) + int(inc.get(label) or 0)
        db["daily_totals"].upsert(row, pk="日期", alter=True)

    def _upsert_scene_buffer(self, db, scene_buf: dict, new_deltas: dict[str, int]) -> None:
        """同一段场景驻留期间复用同一条 rowid 原地更新，既不刷碎行又能实时落盘。"""
        for k in KILL_LABELS:
            scene_buf["deltas"][k] += new_deltas[k]
        # 这段驻留期间还没杀过任何怪时不写空行
        if not any(scene_buf["deltas"].values()):
            return
        row = {
            "时间": now_str(),
            "场景ID": scene_buf["level_id"],
            "场景": scene_name_of(scene_buf["level_id"]),
            "难度": scene_buf["diff"],
            "PP": scene_buf["pp"],
            **scene_buf["deltas"],
        }
        table = db["kill_deltas"]
        # 首次有击杀时插入并记下 last_rowid；后续击杀直接 update 同一行
        if scene_buf["rowid"] is None:
            table.insert(row, alter=True)
            scene_buf["rowid"] = table.last_rowid
        else:
            table.update(scene_buf["rowid"], row, alter=True)
        # 把同一份增量同步累加到当日总计表
        self._add_to_daily_total(db, new_deltas)

    def _save_run_summary(self, db, start_vals: dict[str, int], end_vals: dict[str, int], diff_text: str, players: int) -> None:
        # 退回选人界面或游戏进程退出时结算本场：用结束快照减去进场快照
        gains = {k: max(0, end_vals[k] - start_vals[k]) for k in KILL_LABELS}
        row = {
            "结束时间": now_str(),
            "难度": diff_text,
            "PP": players,
            "场次编号": end_vals["今日场次"],
            **gains,
        }
        db["run_summaries"].insert(row, alter=True)
        # 结算完一场后，给当日总计里的“今日场次”加 1
        self._add_to_daily_total(db, {"今日场次": 1})

    # ==================== 4. 附加进程与计算内存地址 ====================
    def _attach(self):
        try:
            pm = pymem.Pymem("Game.exe")
        except pymem.exception.ProcessNotFound:
            self.status_changed.emit("状态: 等待游戏启动...")
            return None
        except pymem.exception.CouldNotOpenProcess:
            self.status_changed.emit("状态: 无法打开 Game.exe（请以管理员身份运行）")
            return None

        # 获取两个 DLL 在当前进程中的实际加载基址（统一转小写做字典键）
        bases: dict[str, int] = {}
        for mod_name in ("D2Client.dll", "d2hackmap.dll"):
            mod = pymem.process.module_from_name(pm.process_handle, mod_name)
            if mod is None:
                self.status_changed.emit(f"状态: 等待模块加载 ({mod_name})...")
                return None
            bases[mod_name.lower()] = mod.lpBaseOfDll

        def addr_of(mod_name: str, off: int) -> int:
            # 最终虚拟地址 = 模块基址 + 相对偏移
            return bases[mod_name.lower()] + off

        targets = {
            "scene": addr_of(*SCENE_ADDR),
            "diff": addr_of(*DIFF_ADDR),
            "players": addr_of(*PLAYERS_ADDR),
            "stats": [(label, addr_of(mod, off)) for label, mod, off in STATS],
        }
        return pm, targets

    # ==================== 5. 双层主循环：重连 + 每 0.5 秒采样 ====================
    def run(self) -> None:
        db = sqlite_utils.Database(DB_PATH)
        # 外层循环：负责在游戏未启动或退出后每秒重试一次附加
        while self._running:
            attached = self._attach()
            if attached is None:
                time.sleep(1.0)
                continue

            pm, targets = attached
            in_game = False
            run_start_vals: dict[str, int] | None = None
            last_ctx = None
            scene_buf: dict | None = None

            # 内层循环：附加成功后每 0.5 秒读取一次 4 字节小端无符号整数（"<I"）
            while self._running:
                try:
                    level_id = struct.unpack("<I", pm.read_bytes(targets["scene"], 4))[0]
                    diff_val = struct.unpack("<I", pm.read_bytes(targets["diff"], 4))[0]
                    players = struct.unpack("<I", pm.read_bytes(targets["players"], 4))[0]
                    values = {
                        label: struct.unpack("<I", pm.read_bytes(addr, 4))[0]
                        for label, addr in targets["stats"]
                    }
                except (pymem.exception.MemoryReadError, pymem.exception.WinAPIError):
                    # 游戏直接关闭/崩溃时，如果之前正在房内，用上一拍快照补存本场小结
                    if in_game and run_start_vals and last_ctx:
                        _, prev_diff, prev_pp, prev_vals = last_ctx
                        self._save_run_summary(db, run_start_vals, prev_vals, prev_diff, prev_pp)
                    self.data_updated.emit()
                    self.status_changed.emit("状态: 游戏已完全退出（已保存本场数据），等待下次启动...")
                    break

                stats_text = " | ".join(f"{label}:{values[label]}" for label, _ in targets["stats"])

                # 场景 ID 不在 1~255 之间说明处于主界面或选人画面
                if not (0 < level_id < 256):
                    # 刚从房间退出来时结算本场并清空单场上下文
                    if in_game and run_start_vals and last_ctx:
                        _, prev_diff, prev_pp, prev_vals = last_ctx
                        self._save_run_summary(db, run_start_vals, prev_vals, prev_diff, prev_pp)
                        self.data_updated.emit()
                    in_game = False
                    run_start_vals = None
                    last_ctx = None
                    scene_buf = None
                    self.status_changed.emit(f"状态: 主界面/选人中 | {stats_text}")
                else:
                    diff_text = DIFF_NAMES.get(diff_val, f"未知({diff_val})")
                    if not in_game:
                        # 刚进新房间：记下进场起点快照和首个场景缓冲区
                        in_game = True
                        run_start_vals = values.copy()
                        scene_buf = {
                            "rowid": None,
                            "level_id": level_id,
                            "diff": diff_text,
                            "pp": players,
                            "deltas": {k: 0 for k in KILL_LABELS},
                        }
                    elif last_ctx is not None and scene_buf is not None:
                        # 已在房内：先算这 0.5 秒的击杀差值并归到“上一拍所在场景”
                        prev_lid, prev_diff, prev_pp, prev_vals = last_ctx
                        deltas = {k: max(0, values[k] - prev_vals[k]) for k in KILL_LABELS}
                        if any(deltas.values()):
                            self._upsert_scene_buffer(db, scene_buf, deltas)
                            self.data_updated.emit()
                        # 结算完上一拍差值后，如果发现场景、难度或 PP 变了，再另开新缓冲区
                        if (level_id, diff_text, players) != (prev_lid, prev_diff, prev_pp):
                            scene_buf = {
                                "rowid": None,
                                "level_id": level_id,
                                "diff": diff_text,
                                "pp": players,
                                "deltas": {k: 0 for k in KILL_LABELS},
                            }
                    # 保存本拍上下文，供下一拍（0.5 秒后）做差值对比
                    last_ctx = (level_id, diff_text, players, values)
                    self.status_changed.emit(f"状态: 游戏中 | 难度:{diff_text} | PP:{players} | {stats_text}")

                time.sleep(0.5)
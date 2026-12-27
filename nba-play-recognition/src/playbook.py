"""
Golden State Warriors (金州勇士隊) Canonical Half-Court Playbook Definitions.

Coordinate System (NBA Half-Court in feet):
- x: [0, 50] ft (0 = left sideline, 25 = basket center, 50 = right sideline)
- y: [0, 47] ft (0 = baseline, 5.25 = hoop center, 19 = free-throw line, 47 = half-court)

Warriors Archetype Roles (Role-Permutation Invariant in Recognizer):
- 0 (1): Curry / Lead Guard Shooter (PG)
- 1 (2): Wing Shooter (SG)
- 2 (3): Wing Slasher / Spacer (SF)
- 3 (4): Draymond / High-Post Hub & Screener (PF)
- 4 (5): Center / Rim Runner & Screener (C)

Shared Opening Branches (for authentic progressive recognition):
- Branch A (Draymond High-Post Hub): Split Action, Split Slip, Elbow Zoom
- Branch B (Curry Low-Post Start):   Elevator Doors, Floppy Stagger
- Branch C (2-Man & Half-Court Sets): High PnR Short Roll, Horns Flare, Hammer Set
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

COURT_WIDTH = 50.0
COURT_LENGTH = 47.0
HOOP_X = 25.0
HOOP_Y = 5.25

ROLE_LABELS = ["PG", "SG", "SF", "PF", "C"]
ROLE_NUMBERS = ["1", "2", "3", "4", "5"]
WARRIORS_ARCHETYPES = ["1·控衛射手", "2·側翼射手", "3·側翼前鋒", "4·高位發牌", "5·掩護中鋒"]


@dataclass
class KeyAction:
    """A semantic basketball action occurring at a specific normalized time [0, 1]."""
    t: float
    kind: str  # "setup", "screen", "cut", "pass", "dho", "drive", "flare", "roll", "slip"
    actor: int  # role index 0..4
    target: int | None = None
    label_zh: str = ""
    x: float = 25.0
    y: float = 20.0
    angle_deg: float = 0.0


@dataclass
class PlayTemplate:
    id: str
    name_en: str
    name_zh: str
    category: str
    duration_sec: float
    summary_zh: str
    completion_threshold: float
    waypoints: Dict[int, List[Tuple[float, float, float]]]
    ball_timeline: List[Tuple[float, float, int, int | None]]
    actions: List[KeyAction] = field(default_factory=list)
    abort_reasons_zh: List[str] = field(default_factory=list)


def _lerp(a: float, b: float, u: float) -> float:
    return a + (b - a) * u


def sample_waypoints(
    pts: List[Tuple[float, float, float]], t_norm: float
) -> Tuple[float, float]:
    """Smoothstep piecewise interpolation over (t_norm, x, y)."""
    if t_norm <= pts[0][0]:
        return pts[0][1], pts[0][2]
    if t_norm >= pts[-1][0]:
        return pts[-1][1], pts[-1][2]

    for i in range(len(pts) - 1):
        t0, x0, y0 = pts[i]
        t1, x1, y1 = pts[i + 1]
        if t0 <= t_norm <= t1:
            span = max(t1 - t0, 1e-6)
            u = (t_norm - t0) / span
            u_smooth = u * u * (3.0 - 2.0 * u)
            return _lerp(x0, x1, u_smooth), _lerp(y0, y1, u_smooth)
    return pts[-1][1], pts[-1][2]


def sample_play_frame(
    play: PlayTemplate, t_norm: float, mirrored: bool = False
) -> Tuple[List[Tuple[float, float]], Tuple[float, float], int]:
    """Sample 5 offensive player positions, ball position, and ball holder at normalized time."""
    players: List[Tuple[float, float]] = []
    for r in range(5):
        x, y = sample_waypoints(play.waypoints[r], t_norm)
        if mirrored:
            x = COURT_WIDTH - x
        players.append((x, y))

    holder = play.ball_timeline[0][2]
    bx, by = players[holder]
    for t_start, t_end, src, dst in play.ball_timeline:
        if t_start <= t_norm <= t_end:
            if dst is None or src == dst:
                holder = src
                bx, by = players[src]
            else:
                u = (t_norm - t_start) / max(t_end - t_start, 1e-6)
                sx, sy = players[src]
                dx, dy = players[dst]
                bx = _lerp(sx, dx, u)
                by = _lerp(sy, dy, u)
                holder = dst if u > 0.5 else src
            break
    return players, (bx, by), holder


def sample_play_trajectory(
    play: PlayTemplate, num_frames: int = 60, mirrored: bool = False
) -> Dict:
    """Sample full canonical trajectory of a play."""
    frames = []
    for i in range(num_frames):
        t_norm = i / max(num_frames - 1, 1)
        players, ball, holder = sample_play_frame(play, t_norm, mirrored=mirrored)
        frames.append(
            {
                "frame": i,
                "t": round(t_norm * play.duration_sec, 3),
                "t_norm": round(t_norm, 4),
                "players": players,
                "ball": ball,
                "holder": holder,
            }
        )
    return {
        "play_id": play.id,
        "mirrored": mirrored,
        "duration_sec": play.duration_sec,
        "frames": frames,
    }


def get_playbook() -> List[PlayTemplate]:
    """Return 8 signature Golden State Warriors half-court offensive sets."""
    return [
        # 1. WARRIORS SPLIT ACTION (User Diagram: Post-Entry Split Cut & Flare)
        PlayTemplate(
            id="gsw_split",
            name_en="Warriors Split Action",
            name_zh="勇士強側分裂掩護 (Split Action)",
            category="低/中位發牌傳切",
            duration_sec=5.5,
            summary_zh="2 號側翼傳球給 5 號中低位發牌手（①），隨即橫切至弧頂為 1 號設下無球掩護（②），1 號借掩護空切禁區（③），2 號掩護後外彈至弧頂左側（④），5 號直塞空切的 1 號終結（⑤）。",
            completion_threshold=0.74,
            waypoints={
                0: [(0.0, 24.0, 33.5), (0.28, 23.0, 31.0), (0.52, 20.5, 25.0), (0.78, 21.5, 18.0), (1.0, 22.0, 15.0)],
                1: [(0.0, 8.5, 25.0), (0.25, 11.5, 27.5), (0.50, 18.5, 30.0), (0.75, 16.0, 31.5), (1.0, 11.5, 33.0)],
                2: [(0.0, 47.0, 3.0), (0.50, 46.8, 3.5), (1.0, 46.5, 4.0)],
                3: [(0.0, 42.0, 25.0), (0.50, 41.8, 24.5), (1.0, 41.5, 24.0)],
                4: [(0.0, 14.5, 11.5), (0.30, 14.5, 11.5), (0.75, 15.0, 12.0), (1.0, 15.5, 12.5)],
            },
            ball_timeline=[
                (0.0, 0.16, 1, None),
                (0.16, 0.30, 1, 4),
                (0.30, 0.78, 4, None),
                (0.78, 0.92, 4, 0),
                (0.92, 1.01, 0, None),
            ],
            actions=[
                KeyAction(0.22, "pass", 1, 4, "① 側翼 2 號傳球給中低位 5 號", 14.5, 11.5),
                KeyAction(0.48, "screen", 1, 0, "② 2 號橫切弧頂設下分裂掩護", 18.5, 30.0),
                KeyAction(0.65, "cut", 0, None, "③ 1 號借掩護空切禁區", 21.5, 18.0),
                KeyAction(0.80, "flare", 1, None, "④ 2 號掩護後外彈拉開", 11.5, 33.0),
                KeyAction(0.88, "pass", 4, 0, "⑤ 5 號直塞禁區空切 1 號", 22.0, 15.0),
            ],
            abort_reasons_zh=[
                "防守對 Split 掩護採取果斷換防（Switch），弧頂與籃下都沒有出球窗口",
                "發牌手在中低位遭到貼身包夾，無法安全傳出分裂空切球",
            ],
        ),
        # 2. WARRIORS SPLIT SLIP (Branch A: Same opening as Split Action for first ~40%!)
        PlayTemplate(
            id="gsw_split_slip",
            name_en="Warriors Split Slip Cut",
            name_zh="勇士假分裂掩護反跑 (Split Slip)",
            category="高位發牌傳切",
            duration_sec=5.2,
            summary_zh="起手式與 Split Action 完全相同！1 號傳球給 4 號後假意去幫強側隊友做分裂掩護，騙到對手準備換防時突然「Slip」反跑直插籃下，4 號直接擊地直塞開後門上籃。",
            completion_threshold=0.76,
            waypoints={
                0: [(0.0, 26, 33), (0.28, 34, 26), (0.46, 38, 19), (0.72, 29, 12), (1.0, 25, 7)],
                1: [(0.0, 45, 9), (0.30, 43, 13), (0.55, 45, 14), (0.85, 46, 10), (1.0, 46, 9)],
                2: [(0.0, 5, 9), (0.50, 5, 9), (1.0, 5, 11)],
                3: [(0.0, 32, 20), (0.28, 33, 21), (0.72, 32, 21), (1.0, 30, 20)],
                4: [(0.0, 17, 13), (0.50, 15, 14), (0.85, 14, 12), (1.0, 14, 11)],
            },
            ball_timeline=[
                (0.0, 0.22, 0, None),
                (0.22, 0.34, 0, 3),
                (0.34, 0.72, 3, None),
                (0.72, 0.84, 3, 0),
                (0.84, 1.0, 0, None),
            ],
            actions=[
                KeyAction(0.24, "pass", 0, 3, "1 號交球肘區發牌手 (4 號)", 29, 27),
                KeyAction(0.46, "slip", 0, 1, "1 號假裝 Split 掩護瞬間變向", 38, 19),
                KeyAction(0.68, "cut", 0, None, "1 號反跑空切直插禁區後門", 28, 11),
                KeyAction(0.78, "pass", 3, 0, "4 號擊地直塞籃下上籃", 29, 14),
            ],
            abort_reasons_zh=[
                "護框中鋒提早收縮籃下封死後門路線，1 號空切無球可接",
                "追防者緊貼未吃晃，反跑路線被提前卡位",
            ],
        ),
        # 3. WARRIORS ELBOW ZOOM / DHO (Branch A: Shares Draymond Elbow Hub!)
        PlayTemplate(
            id="gsw_elbow_zoom",
            name_en="Warriors Elbow Zoom (DHO)",
            name_zh="勇士肘區下掩護遞手 (Elbow Zoom)",
            category="高位發牌傳切",
            duration_sec=5.5,
            summary_zh="同樣由 4 號在肘區高位持球發牌，但強側改由中鋒（5 號）先設 Pin-Down 下掩護助射手繞出，隨即無縫銜接 4 號的高速運球手遞手（DHO）投三分或切入。",
            completion_threshold=0.76,
            waypoints={
                0: [(0.0, 26, 33), (0.30, 21, 31), (0.65, 11, 25), (1.0, 7, 17)],
                1: [(0.0, 45, 9), (0.28, 43, 14), (0.52, 40, 22), (0.72, 34, 26), (1.0, 27, 16)],
                2: [(0.0, 5, 9), (0.50, 5, 9), (1.0, 5, 9)],
                3: [(0.0, 32, 20), (0.30, 34, 23), (0.60, 36, 25), (0.82, 31, 18), (1.0, 26, 10)],
                4: [(0.0, 38, 13), (0.32, 41, 15), (0.65, 43, 12), (1.0, 44, 8)],
            },
            ball_timeline=[
                (0.0, 0.22, 0, None),
                (0.22, 0.34, 0, 3),
                (0.34, 0.60, 3, None),
                (0.60, 0.68, 3, 1),
                (0.68, 1.0, 1, None),
            ],
            actions=[
                KeyAction(0.24, "pass", 0, 3, "1 號交球肘區發牌手 (4 號)", 29, 27),
                KeyAction(0.38, "screen", 4, 1, "5 號底線 Pin-Down 下掩護", 41, 15, -30),
                KeyAction(0.62, "dho", 3, 1, "4 號與 2 號高速 DHO 遞手", 36, 24.5, 45),
                KeyAction(0.84, "drive", 1, None, "2 號借遞手加速切入或拔起三分", 29, 19),
            ],
            abort_reasons_zh=[
                "防守對肘區持球者施壓並擠過 Pin-Down，遞手時機被破壞",
                "發牌手假遞手未交球，直接收球轉往弱側重整",
            ],
        ),
        # 4. ELEVATOR DOORS (Branch B: Curry Low-Paint Start!)
        PlayTemplate(
            id="gsw_elevator",
            name_en="Warriors Elevator Doors",
            name_zh="勇士電梯門關門戰術 (Elevator Doors)",
            category="招牌無球掩護",
            duration_sec=5.4,
            summary_zh="金州勇士最具標誌性的招牌戰術！1 號射手埋伏籃下深處，4 號與 5 號分站禁區兩側預備，1 號直線高速穿越兩人中間衝出弧頂，雙掩護者瞬間向內「關上電梯門」夾住追防者，接球大空檔三分。",
            completion_threshold=0.78,
            waypoints={
                0: [(0.0, 25, 8), (0.26, 25, 11), (0.54, 25, 20), (0.78, 25, 29), (1.0, 25, 31)],
                1: [(0.0, 11, 29), (0.35, 13, 29), (0.75, 15, 29), (1.0, 15, 29)],
                2: [(0.0, 45, 9), (0.50, 45, 9), (1.0, 45, 9)],
                3: [(0.0, 19, 17), (0.44, 20, 19), (0.64, 23, 20), (1.0, 23, 19)],
                4: [(0.0, 31, 17), (0.44, 30, 19), (0.64, 27, 20), (1.0, 27, 19)],
            },
            ball_timeline=[
                (0.0, 0.72, 1, None),
                (0.72, 0.84, 1, 0),
                (0.84, 1.0, 0, None),
            ],
            actions=[
                KeyAction(0.15, "setup", 0, None, "1 號籃下深處啟動、雙塔禁區待命", 25, 8),
                KeyAction(0.48, "cut", 0, None, "1 號直線高速穿越禁區中路", 25, 13.5),
                KeyAction(0.62, "screen", 3, 0, "4、5 號同步向內關上電梯門", 25, 20.5, 0),
                KeyAction(0.76, "pass", 1, 0, "傳球弧頂大空檔三分即投", 20, 30),
            ],
            abort_reasons_zh=[
                "對手預判電梯門提前站位在弧頂外圍，1 號無法順利穿越中路",
                "雙掩護關門太晚被追防者擠過，射手被迫放棄出手",
            ],
        ),
        # 5. FLOPPY STAGGER (Branch B: Same Curry Low-Paint Start as Elevator Doors!)
        PlayTemplate(
            id="gsw_floppy",
            name_en="Warriors Floppy Stagger",
            name_zh="勇士雙門梯次掩護 (Floppy Stagger)",
            category="招牌無球掩護",
            duration_sec=5.5,
            summary_zh="與電梯門同樣從 1 號籃下啟動！但 1 號不走中路關門，而是閱讀防守繞出右側由 5 號與 3 號組成的雙重梯次掩護（Stagger Screen），彈出右側翼接球投籃。",
            completion_threshold=0.76,
            waypoints={
                0: [(0.0, 25, 8), (0.24, 26, 9), (0.50, 34, 12), (0.76, 42, 21), (1.0, 43, 26)],
                1: [(0.0, 14, 30), (0.35, 22, 32), (0.70, 29, 32), (1.0, 29, 32)],
                2: [(0.0, 38, 15), (0.32, 38, 16), (0.65, 37, 17), (1.0, 36, 12)],
                3: [(0.0, 18, 15), (0.40, 16, 14), (0.75, 12, 13), (1.0, 8, 10)],
                4: [(0.0, 32, 15), (0.35, 33, 12), (0.72, 31, 12), (1.0, 27, 10)],
            },
            ball_timeline=[
                (0.0, 0.72, 1, None),
                (0.72, 0.84, 1, 0),
                (0.84, 1.0, 0, None),
            ],
            actions=[
                KeyAction(0.15, "setup", 0, None, "1 號籃下深處啟動（與電梯門相似）", 25, 8),
                KeyAction(0.42, "screen", 4, 0, "5 號第一道右側下掩護", 33, 12, -35),
                KeyAction(0.58, "screen", 2, 0, "3 號第二道梯次掩護 (Stagger)", 37.5, 16.5, -45),
                KeyAction(0.74, "cut", 0, None, "1 號繞出右側翼三分線", 42.5, 23),
                KeyAction(0.78, "pass", 1, 0, "橫傳右側翼接球三分", 36, 28),
            ],
            abort_reasons_zh=[
                "防守採 Top-Lock 鎖死外彈路線，射手被逼進底角無法接球",
                "梯次掩護遭換防瓦解，弧頂持球者轉為重新組織",
            ],
        ),
        # 6. CURRY-DRAYMOND HIGH PNR SHORT ROLL
        PlayTemplate(
            id="gsw_short_roll",
            name_en="Curry-Draymond Short Roll",
            name_zh="柯瑞-格林高位擋拆短順下 (Short Roll)",
            category="招牌擋拆 4打3",
            duration_sec=5.6,
            summary_zh="1 號弧頂借 4 號高位掩護，吸引對手雙人包夾（Blitz）後提前分球給短順下至罰球線的 4 號；4 號在罰球線打 4 打 3 閱讀協防，吊球籃下 5 號吃餅！",
            completion_threshold=0.78,
            waypoints={
                0: [(0.0, 25, 35), (0.26, 26, 32), (0.50, 34, 28), (0.76, 39, 26), (1.0, 38, 28)],
                1: [(0.0, 5, 9), (0.50, 4, 8), (1.0, 4, 8)],
                2: [(0.0, 46, 9), (0.50, 46, 8), (1.0, 46, 8)],
                3: [(0.0, 28, 22), (0.26, 29, 29), (0.46, 29, 27), (0.72, 26, 18), (1.0, 25, 17)],
                4: [(0.0, 18, 8), (0.50, 19, 8), (0.80, 22, 7), (1.0, 24, 6.5)],
            },
            ball_timeline=[
                (0.0, 0.56, 0, None),
                (0.56, 0.68, 0, 3),
                (0.68, 0.80, 3, None),
                (0.80, 0.90, 3, 4),
                (0.90, 1.0, 4, None),
            ],
            actions=[
                KeyAction(0.28, "screen", 3, 0, "4 號弧頂高位持球掩護", 29, 28.5, 30),
                KeyAction(0.54, "roll", 3, None, "4 號短順下停在罰球線接應", 26, 18.5),
                KeyAction(0.62, "pass", 0, 3, "1 號破包夾口袋傳球給 4 號", 31, 23),
                KeyAction(0.84, "pass", 3, 4, "4 號罰球線 4 打 3 吊球籃下吃餅", 24.5, 11),
            ],
            abort_reasons_zh=[
                "對手改採沉退換防不包夾，短順下空間未拉開",
                "口袋傳球路線被干擾，1 號拉回外線改打單打",
            ],
        ),
        # 7. HORNS FLARE (WARRIORS SIGNATURE HORNS COUNTER)
        PlayTemplate(
            id="gsw_horns_flare",
            name_en="Warriors Horns Flare",
            name_zh="勇士牛角外彈三分戰術 (Horns Flare)",
            category="高位牛角衍生",
            duration_sec=5.5,
            summary_zh="勇士常見的 Horns 牛角變體：1 號將球傳給右側肘區 4 號後，立刻反向借左側肘區 5 號的外彈掩護（Flare Screen）彈至左側 45 度三分線，接 4 號跨半場長傳拔起三分。",
            completion_threshold=0.76,
            waypoints={
                0: [(0.0, 25, 34), (0.28, 25, 31), (0.56, 16, 26), (0.80, 9, 27), (1.0, 8, 27)],
                1: [(0.0, 4, 7), (0.50, 4, 7), (1.0, 4, 7)],
                2: [(0.0, 46, 7), (0.50, 46, 8), (1.0, 46, 10)],
                3: [(0.0, 33, 20), (0.30, 34, 22), (0.74, 34, 22), (1.0, 32, 20)],
                4: [(0.0, 17, 20), (0.35, 17, 23), (0.62, 16, 24), (0.88, 21, 14), (1.0, 24, 9)],
            },
            ball_timeline=[
                (0.0, 0.24, 0, None),
                (0.24, 0.36, 0, 3),
                (0.36, 0.72, 3, None),
                (0.72, 0.86, 3, 0),
                (0.86, 1.0, 0, None),
            ],
            actions=[
                KeyAction(0.15, "setup", 3, None, "雙長人牛角肘區落位", 25, 20),
                KeyAction(0.28, "pass", 0, 3, "1 號傳球右側肘區 4 號", 29, 27),
                KeyAction(0.56, "screen", 4, 0, "5 號弱側肘區 Flare 外彈掩護", 16, 24, -40),
                KeyAction(0.74, "flare", 0, None, "1 號外彈至左側 45 度三分線", 9, 27),
                KeyAction(0.80, "pass", 3, 0, "4 號跨場橫傳外線大空檔", 21, 25),
            ],
            abort_reasons_zh=[
                "防守識破 Flare 掩護直接換防追出三分線，跨場傳球受阻",
                "4 號在肘區遭到包夾壓迫，只能回傳重組進攻",
            ],
        ),
        # 8. WARRIORS HAMMER SET
        PlayTemplate(
            id="gsw_hammer",
            name_en="Warriors Hammer Set",
            name_zh="勇士底角釘子掩護 (Hammer Set)",
            category="強弱側轉移",
            duration_sec=5.6,
            summary_zh="Steve Kerr 從馬刺體系帶進勇士的殺手鐧！強側側翼沿底線切入吸引弱側協防，同一時間弱側內線替底角射手設下 Hammer 掩護，大對角長傳弱側底角空檔三分。",
            completion_threshold=0.78,
            waypoints={
                0: [(0.0, 36, 28), (0.25, 41, 22), (0.50, 42, 14), (0.74, 35, 9), (1.0, 32, 9)],
                1: [(0.0, 45, 7), (0.35, 44, 15), (0.70, 42, 26), (1.0, 39, 29)],
                2: [(0.0, 12, 23), (0.38, 10, 18), (0.66, 6, 11), (0.85, 4, 7), (1.0, 4, 7)],
                3: [(0.0, 16, 12), (0.40, 12, 11), (0.64, 9, 10), (0.85, 11, 11), (1.0, 13, 12)],
                4: [(0.0, 29, 16), (0.35, 29, 12), (0.70, 26, 8), (1.0, 25, 7)],
            },
            ball_timeline=[
                (0.0, 0.72, 0, None),
                (0.72, 0.86, 0, 2),
                (0.86, 1.0, 2, None),
            ],
            actions=[
                KeyAction(0.28, "drive", 0, None, "持球者強側底線突破吸引協防", 41, 18),
                KeyAction(0.45, "cut", 1, None, "強側底角上提清出突破空間", 43, 21),
                KeyAction(0.62, "screen", 3, 2, "4 號弱側底角 Hammer 掩護", 9.5, 10.5, 45),
                KeyAction(0.76, "cut", 2, None, "射手溜進弱側底角三分空檔", 4.5, 7.5),
                KeyAction(0.80, "pass", 0, 2, "跨場大對角長傳弱側底角", 19, 8),
            ],
            abort_reasons_zh=[
                "強側防守死守底線沒放切入空間，弱側 Hammer 掩護無法發動",
                "切入遭遇夾擊被迫提前停球回傳外線",
            ],
        ),
    ]

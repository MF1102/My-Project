"""
Custom User-Provided Official Golden State Warriors Play Diagrams (4 Core Plays).

Each PlayTemplate is encoded directly from the user's official tactical diagrams in
canonical 50x47 ft NBA half-court coordinates (x in [0,50], y=0 baseline, y=47 halfcourt):
1. split_action — Post-Entry Split Cut & Flare (5 numbered steps)
2. thumb_out    — 4-Frame Thumbs Out Cross-Screen + In-Between Entry + Rub Ball-Screen
3. slob_wtf     — Sideline Out-of-Bounds "The WTF Play" (Flare + Back-Screen Lob/Pop)
4. blob_rub     — Baseline Out-of-Bounds "BLOB Stack Rub" (4-Man Stack + Rub Cut Layup)
"""

from __future__ import annotations

from typing import Dict, List

from .playbook import KeyAction, PlayTemplate


def get_custom_diagrams() -> Dict[str, PlayTemplate]:
    plays = [
        # 1. SPLIT ACTION (from user's 5-step dark purple diagram)
        PlayTemplate(
            id="split_action",
            name_en="Warriors Split Action",
            name_zh="勇士強側分裂掩護 (Split Action)",
            category="低/中位發牌傳切",
            duration_sec=5.5,
            summary_zh="2 號側翼進球給 5 號中低位（①），橫切弧頂設無球掩護（②），1 號借掩護空切禁區（③），2 號外彈拉開（④），5 號直塞禁區 1 號終結（⑤）。",
            completion_threshold=0.72,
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
                KeyAction(0.22, "pass", 1, 4, "① 2 號進球給中低位 5 號", 14.5, 11.5),
                KeyAction(0.48, "screen", 1, 0, "② 2 號橫切弧頂設分裂掩護", 18.5, 30.0),
                KeyAction(0.65, "cut", 0, None, "③ 1 號借掩護空切禁區", 21.5, 18.0),
                KeyAction(0.80, "flare", 1, None, "④ 2 號掩護後外彈拉開", 11.5, 33.0),
                KeyAction(0.88, "pass", 4, 0, "⑤ 5 號直塞空切 1 號", 22.0, 15.0),
            ],
        ),
        # 2. THUMB OUT (from user's 4-frame diagram)
        PlayTemplate(
            id="thumb_out",
            name_en="Warriors Thumb Out",
            name_zh="勇士拇指外彈戰術 (Thumb Out)",
            category="跨區橫掩護接擋拆",
            duration_sec=7.0,
            summary_zh="1 號傳弧頂 5 號，4 號橫切籃下替 2 號設跨區掩護，5 號轉移給上提的 3 號再餵給中低位 2 號，最後 3 號橫跑、5 號下衝替 2 號設球權擋拆。",
            completion_threshold=0.72,
            waypoints={
                # Role 0 (1): Top-right guard -> passes to 5 -> spaces right wing
                0: [(0.0, 41.0, 38.0), (0.20, 41.0, 32.0), (0.60, 43.0, 31.0), (1.0, 43.0, 31.0)],
                # Role 1 (2): Right corner -> curls off 4's cross screen to left in-between -> attacks off 5's ball screen
                1: [(0.0, 46.0, 7.0), (0.28, 36.0, 11.0), (0.55, 14.0, 9.5), (0.78, 14.5, 10.0), (1.0, 22.0, 12.0)],
                # Role 2 (3): Left corner -> lifts to left wing -> enters to 2 -> runs through across to right wing
                2: [(0.0, 4.0, 7.0), (0.30, 5.0, 18.0), (0.62, 5.0, 20.0), (0.82, 24.0, 18.5), (1.0, 45.0, 19.0)],
                # Role 3 (4): Left wing -> cuts across paint to screen for 2 -> pops out to right corner
                3: [(0.0, 4.5, 22.0), (0.25, 18.0, 11.0), (0.45, 31.0, 9.0), (0.68, 45.5, 9.5), (1.0, 46.0, 9.5)],
                # Role 4 (5): High top hub -> passes to 3 -> dives down to set ball screen for 2
                4: [(0.0, 25.0, 34.0), (0.35, 25.0, 35.0), (0.65, 25.0, 38.0), (0.88, 18.5, 13.0), (1.0, 22.0, 8.0)],
            },
            ball_timeline=[
                (0.0, 0.14, 0, None),
                (0.14, 0.24, 0, 4),    # 1 passes to 5
                (0.24, 0.36, 4, None),
                (0.36, 0.48, 4, 2),    # 5 passes to lifting 3
                (0.48, 0.62, 2, None),
                (0.62, 0.74, 2, 1),    # 3 enters to 2 in grey area
                (0.74, 1.01, 1, None), # 2 uses 5's ball screen
            ],
            actions=[
                KeyAction(0.18, "pass", 0, 4, "1 號傳球給弧頂 5 號", 25.0, 34.0),
                KeyAction(0.40, "screen", 3, 1, "4 號橫切禁區替 2 號設跨區掩護", 31.0, 9.0),
                KeyAction(0.66, "pass", 2, 1, "3 號吊球給左側中低位 2 號", 14.0, 9.5),
                KeyAction(0.88, "screen", 4, 1, "5 號下衝替 2 號設球權擋拆", 18.5, 13.0),
            ],
        ),
        # 3. SLOB WTF (from user's 2-panel "The WTF Play" diagram)
        PlayTemplate(
            id="slob_wtf",
            name_en="Warriors SLOB WTF",
            name_zh="勇士邊線戰術 (SLOB WTF)",
            category="邊線發球戰術",
            duration_sec=5.5,
            summary_zh="3 號左側邊線發球給 5 號，4 號替弧頂 2 號設外彈掩護拉開弱側，接著 1 號替進場的 3 號設背掩護直切籃下，1 號再借 5 號掩護彈出外線。",
            completion_threshold=0.72,
            waypoints={
                # Role 0 (1): Left low block -> back-screens for 3 -> curls off 5's screen to top-left
                0: [(0.0, 16.5, 10.0), (0.45, 13.0, 17.0), (0.72, 12.0, 23.0), (1.0, 15.0, 29.0)],
                # Role 1 (2): Top of key -> fades off 4's flare screen to weak-side right wing
                1: [(0.0, 25.5, 33.0), (0.35, 35.0, 28.0), (0.65, 43.0, 21.0), (1.0, 43.5, 20.0)],
                # Role 2 (3): Left sideline inbounder -> enters to 5 -> uses 1's back-screen to cut to rim
                2: [(0.0, 1.5, 22.0), (0.35, 5.0, 21.0), (0.62, 13.0, 18.0), (0.85, 20.0, 14.0), (1.0, 24.5, 8.5)],
                # Role 3 (4): Right-top flare screener -> pops to top-right for catch from 5
                3: [(0.0, 31.0, 25.0), (0.40, 29.5, 28.0), (0.75, 34.0, 29.5), (1.0, 35.0, 29.5)],
                # Role 4 (5): Left-top receiver -> sets screen for 1 -> swings ball to 4
                4: [(0.0, 15.5, 28.0), (0.50, 18.0, 29.5), (0.85, 19.0, 29.5), (1.0, 19.5, 29.5)],
            },
            ball_timeline=[
                (0.0, 0.16, 2, None),
                (0.16, 0.30, 2, 4),    # 3 inbounds to 5
                (0.30, 0.68, 4, None),
                (0.68, 0.82, 4, 3),    # 5 passes to 4
                (0.82, 0.94, 3, 2),    # 4 hits cutting 3 at rim
                (0.94, 1.01, 2, None),
            ],
            actions=[
                KeyAction(0.22, "pass", 2, 4, "3 號邊線發球給 5 號", 15.5, 28.0),
                KeyAction(0.40, "flare", 1, None, "2 號借 4 號掩護外彈弱側翼", 43.0, 21.0),
                KeyAction(0.62, "screen", 0, 2, "1 號替 3 號設背掩護切籃下", 13.0, 18.0),
                KeyAction(0.85, "pass", 3, 2, "傳球給空切籃下的 3 號", 24.5, 8.5),
            ],
        ),
        # 4. BLOB STACK RUB (from user's "BLOB STACK RUB" diagram, mapped to y=0 baseline)
        PlayTemplate(
            id="blob_rub",
            name_en="Warriors BLOB Rub",
            name_zh="勇士底線掩護戰術 (BLOB Rub)",
            category="底線發球堆疊戰術",
            duration_sec=4.8,
            summary_zh="2-3-4-5 禁區中路縱向堆疊站位，1 號底線長傳弧頂 5 號，2/3 號分向兩翼拉開，4 號假掩護順下 Rub Cut，1 號同步切入接 5 號回傳上籃。",
            completion_threshold=0.72,
            waypoints={
                # Role 0 (1): Right baseline inbounder -> passes deep to 5 -> cuts straight to rim
                0: [(0.0, 33.5, 1.0), (0.35, 33.0, 1.5), (0.70, 29.0, 4.0), (1.0, 26.0, 5.5)],
                # Role 1 (2): Bottom of stack -> breaks out to left wing
                1: [(0.0, 25.0, 9.0), (0.45, 17.0, 11.0), (1.0, 10.5, 14.5)],
                # Role 2 (3): Middle of stack -> breaks out to right wing
                2: [(0.0, 25.0, 14.0), (0.45, 33.0, 15.0), (1.0, 40.0, 17.5)],
                # Role 3 (4): Top of paint stack -> rubs off 3 and curls straight to rim for layup
                3: [(0.0, 25.0, 18.5), (0.40, 28.5, 15.5), (0.75, 29.5, 10.5), (1.0, 27.5, 6.8)],
                # Role 4 (5): Top of key -> pops high to receive inbound -> return pass to rim cutter
                4: [(0.0, 25.0, 25.5), (0.35, 25.5, 30.0), (0.75, 26.0, 31.5), (1.0, 26.0, 31.5)],
            },
            ball_timeline=[
                (0.0, 0.22, 0, None),
                (0.22, 0.42, 0, 4),    # Phase 1: 1 inbounds to 5 at top
                (0.42, 0.70, 4, None),
                (0.70, 0.88, 4, 3),    # Return pass to 4 (or 1) at rim
                (0.88, 1.01, 3, None),
            ],
            actions=[
                KeyAction(0.30, "pass", 0, 4, "1 號底線長傳弧頂 5 號", 25.5, 30.0),
                KeyAction(0.50, "screen", 3, 2, "2/3 號分向兩翼拉開，4 號順下 Rub Cut", 28.5, 15.5),
                KeyAction(0.80, "pass", 4, 3, "5 號回傳切入籃下上籃", 27.5, 6.8),
            ],
        ),
    ]
    return {p.id: p for p in plays}

"""
NBA Broadcast-Grade Glassmorphic Tactical HUD & AR Overlay Renderer.

Uses Pillow (with Windows Microsoft JhengHei Bold for crisp Traditional Chinese typography)
+ OpenCV anti-aliased vector graphics to render:
1. Second-Spectrum style 3D ground-contact foot rings under Warriors players.
2. Soft translucent 3D court paint wireframe + shadowed gold/cyan AR floor arrows.
3. Top-Left Obsidian Glass Play Recognition Card (GSW Royal Blue & Championship Gold theme).
4. Top-Right Full NBA 2D Tactical Court Clipboard (3pt arc, FT circle, restricted arc,
   live players, and 5-player numbered Standard Movement Diagram when CONFIRMED).
5. Bottom floating translucent hotkey pill bar.
"""

from __future__ import annotations

import math
import os
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .homography import apply_homography
from .playbook import COURT_LENGTH, COURT_WIDTH, sample_waypoints


# Cached fonts so Pillow rendering stays < 2 ms per frame
_FONT_CACHE: Dict[Tuple[str, int], ImageFont.FreeTypeFont] = {}

FONT_BOLD_CANDIDATES = [
    r"C:\Windows\Fonts\msjhbd.ttc",
    r"C:\Windows\Fonts\msjh.ttc",
    r"C:\Windows\Fonts\segoeuib.ttf",
]
FONT_REG_CANDIDATES = [
    r"C:\Windows\Fonts\msjh.ttc",
    r"C:\Windows\Fonts\segoeui.ttf",
]


def _get_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    key = ("B" if bold else "R", size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = FONT_BOLD_CANDIDATES if bold else FONT_REG_CANDIDATES
    for path in candidates:
        if os.path.exists(path):
            try:
                f = ImageFont.truetype(path, size)
                _FONT_CACHE[key] = f
                return f
            except Exception:
                pass
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _alpha_paste(frame_bgr: np.ndarray, pil_rgba: Image.Image, x0: int, y0: int) -> None:
    """Fast ROI alpha-composite of a Pillow RGBA panel onto an OpenCV BGR frame."""
    h_img, w_img = frame_bgr.shape[:2]
    pw, ph = pil_rgba.size
    if x0 >= w_img or y0 >= h_img or x0 + pw <= 0 or y0 + ph <= 0:
        return
    sx1 = max(0, -x0)
    sy1 = max(0, -y0)
    dx1 = max(0, x0)
    dy1 = max(0, y0)
    cw = min(pw - sx1, w_img - dx1)
    ch = min(ph - sy1, h_img - dy1)
    if cw <= 0 or ch <= 0:
        return

    arr = np.array(pil_rgba)[sy1 : sy1 + ch, sx1 : sx1 + cw]
    alpha = arr[:, :, 3:4].astype(np.float32) / 255.0
    fg_bgr = arr[:, :, :3][:, :, ::-1].astype(np.float32)
    bg = frame_bgr[dy1 : dy1 + ch, dx1 : dx1 + cw].astype(np.float32)
    blended = fg_bgr * alpha + bg * (1.0 - alpha)
    frame_bgr[dy1 : dy1 + ch, dx1 : dx1 + cw] = blended.astype(np.uint8)


def draw_player_floor_rings(frame_bgr: np.ndarray, players, ball_px: Optional[Tuple[float, float]] = None) -> None:
    """Draw sleek Second-Spectrum style ground-contact ellipses under Warriors players."""
    overlay = frame_bgr.copy()
    for p in players:
        if p.team != "offense":
            continue
        x1, y1, x2, y2 = [int(v) for v in p.bbox]
        cx = int((x1 + x2) * 0.5)
        bw = max(18, int((x2 - x1) * 0.55))
        rx = max(16, min(42, bw))
        ry = max(6, int(rx * 0.34))

        # Check if ball is near this player's torso -> highlight in Championship Gold
        is_holder = False
        if ball_px is not None:
            bh = max(y2 - y1, 20)
            dist = math.hypot(ball_px[0] - cx, ball_px[1] - (y1 + bh * 0.45)) / bh
            is_holder = dist < 0.72

        ring_bgr = (44, 199, 255) if is_holder else (235, 165, 35)  # Gold vs Royal Cyan-Blue
        cv2.ellipse(overlay, (cx, y2), (rx, ry), 0, 0, 360, ring_bgr, -1, cv2.LINE_AA)
        cv2.ellipse(frame_bgr, (cx, y2), (rx, ry), 0, 0, 360, ring_bgr, 2, cv2.LINE_AA)
        if is_holder:
            cv2.ellipse(frame_bgr, (cx, y2), (rx + 5, ry + 3), 0, 0, 360, (255, 255, 255), 1, cv2.LINE_AA)

    cv2.addWeighted(overlay, 0.24, frame_bgr, 0.76, 0, frame_bgr)

    if ball_px is not None:
        bx, by = int(ball_px[0]), int(ball_px[1])
        cv2.circle(frame_bgr, (bx, by), 8, (44, 199, 255), 2, cv2.LINE_AA)
        cv2.circle(frame_bgr, (bx, by), 3, (255, 255, 255), -1, cv2.LINE_AA)


def draw_soft_court_wireframe(frame_bgr: np.ndarray, H_inv) -> None:
    """Draw a subtle translucent cyan paint wireframe on the broadcast floor."""
    if H_inv is None:
        return
    h, w = frame_bgr.shape[:2]

    def proj(x: float, y: float) -> Optional[Tuple[int, int]]:
        u, v = apply_homography(H_inv, x, y)
        if -w <= u <= 2 * w and -h <= v <= 2 * h:
            return (int(u), int(v))
        return None

    overlay = frame_bgr.copy()
    paint_poly = [proj(17, 0), proj(33, 0), proj(33, 19), proj(17, 19)]
    if all(p is not None for p in paint_poly):
        pts = np.array(paint_poly, dtype=np.int32)
        cv2.fillPoly(overlay, [pts], (180, 120, 30))
        cv2.polylines(overlay, [pts], True, (220, 235, 110), 2, cv2.LINE_AA)

    for p1, p2 in [((0.0, 0.0), (50.0, 0.0)), ((3.0, 0.0), (3.0, 14.0)), ((47.0, 0.0), (47.0, 14.0))]:
        q1, q2 = proj(*p1), proj(*p2)
        if q1 and q2:
            cv2.line(overlay, q1, q2, (190, 225, 120), 1, cv2.LINE_AA)

    cv2.addWeighted(overlay, 0.28, frame_bgr, 0.72, 0, frame_bgr)


def _draw_ar_floor_arrows(frame_bgr: np.ndarray, step, H_inv, playbook_by_id, play_diagrams) -> None:
    """Project shadowed Championship-Gold AR movement arrows onto the 3D broadcast floor."""
    pid = step.confirmed_play_id
    paths = None
    if play_diagrams and pid in play_diagrams:
        paths = play_diagrams[pid]
    elif pid in playbook_by_id:
        play = playbook_by_id[pid]
        paths = [[sample_waypoints(play.waypoints[r], k / 16.0) for k in range(17)] for r in range(5)]
    if not paths:
        return

    h, w = frame_bgr.shape[:2]
    for path in paths:
        pts_px = []
        for x, y in path:
            if step.confirmed_mirrored:
                x = COURT_WIDTH - x
            u, v = apply_homography(H_inv, x, y)
            if -w <= u <= 2 * w and -h <= v <= 2 * h:
                pts_px.append((int(u), int(v)))
        if len(pts_px) < 2:
            continue
        # Only draw arrows for players who actually move (> 25px total travel)
        travel = math.hypot(pts_px[-1][0] - pts_px[0][0], pts_px[-1][1] - pts_px[0][1])
        if travel < 22:
            continue
        # Drop-shadow pass for broadcast contrast
        for i in range(len(pts_px) - 2):
            cv2.line(frame_bgr, pts_px[i], pts_px[i + 1], (12, 18, 28), 6, cv2.LINE_AA)
        cv2.arrowedLine(frame_bgr, pts_px[-2], pts_px[-1], (12, 18, 28), 6, cv2.LINE_AA, tipLength=0.35)
        # Bright Championship Gold foreground stroke
        for i in range(len(pts_px) - 2):
            cv2.line(frame_bgr, pts_px[i], pts_px[i + 1], (44, 199, 255), 3, cv2.LINE_AA)
        cv2.arrowedLine(frame_bgr, pts_px[-2], pts_px[-1], (44, 199, 255), 3, cv2.LINE_AA, tipLength=0.35)


def _render_left_hud_panel(
    out,
    tracker_state: str,
    fps: float,
    gpu_label: str,
    paused: bool,
    model_tag: str,
    scale: float,
) -> Image.Image:
    W = int(430 * scale)
    H = int(242 * scale)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Glassmorphic dark obsidian card with rounded corners + subtle border
    rad = int(14 * scale)
    draw.rounded_rectangle([0, 0, W - 1, H - 1], radius=rad, fill=(11, 17, 29, 218), outline=(58, 78, 112, 210), width=max(1, int(1.5 * scale)))
    # GSW Royal Blue & Championship Gold top accent bar
    draw.rounded_rectangle([int(12 * scale), int(10 * scale), int(16 * scale), int(54 * scale)], radius=2, fill=(255, 199, 44, 255))

    f_badge = _get_font(max(10, int(11 * scale)), bold=True)
    f_meta = _get_font(max(10, int(11 * scale)), bold=False)
    f_title = _get_font(max(14, int(17 * scale)), bold=True)
    f_sub = _get_font(max(11, int(12 * scale)), bold=False)
    f_row = _get_font(max(11, int(13 * scale)), bold=True)

    # Top header row
    draw.text((int(26 * scale), int(10 * scale)), "GSW PLAY AI", font=f_badge, fill=(255, 199, 44, 255))
    draw.text((int(26 * scale), int(27 * scale)), f"{gpu_label} · {model_tag} · {fps:.0f} FPS", font=f_meta, fill=(148, 168, 198, 240))

    # Status pill (top-right of left card)
    if paused:
        pill_txt, pill_bg, pill_fg = "PAUSED", (75, 85, 105, 220), (225, 232, 240, 255)
    elif tracker_state == "LOCKED":
        pill_txt, pill_bg, pill_fg = "● LIVE LOCKED", (16, 110, 68, 225), (110, 245, 175, 255)
    else:
        pill_txt, pill_bg, pill_fg = "● SEARCHING", (140, 82, 16, 225), (255, 212, 102, 255)

    pw = int(108 * scale)
    px1 = W - pw - int(14 * scale)
    draw.rounded_rectangle([px1, int(14 * scale), W - int(14 * scale), int(38 * scale)], radius=int(11 * scale), fill=pill_bg)
    draw.text((px1 + int(11 * scale), int(19 * scale)), pill_txt, font=f_badge, fill=pill_fg)

    # Divider line
    draw.line([(int(16 * scale), int(58 * scale)), (W - int(16 * scale), int(58 * scale))], fill=(42, 58, 86, 200), width=1)

    step = out.step if out else None

    if tracker_state != "LOCKED":
        draw.text((int(18 * scale), int(76 * scale)), "自動偵測 NBA 球場視角中...", font=f_title, fill=(255, 206, 86, 255))
        draw.text((int(18 * scale), int(108 * scale)), "切回半場主轉播鏡頭時將自動鎖定並辨識", font=f_sub, fill=(170, 186, 210, 240))
    elif step is None:
        n_found = len(out.reconstructed_offense_ft) if out else 0
        draw.text((int(18 * scale), int(76 * scale)), f"等待勇士 5 人進入進攻半場 ({n_found}/5)", font=f_title, fill=(225, 234, 248, 255))
        draw.text((int(18 * scale), int(108 * scale)), "若球衣未框到，請按 [S] 點選勇士球衣取樣", font=f_sub, fill=(160, 178, 205, 240))
    else:
        if step.status == "CONFIRMED":
            title_col = (74, 238, 152, 255)
            bar_col = (46, 213, 132, 255)
            title_txt = f"● 戰術確認：{step.confirmed_play_name_zh or step.confirmed_play_name_en}"
        elif step.status == "INCOMPLETE":
            title_col = (255, 186, 73, 255)
            bar_col = (255, 174, 52, 255)
            title_txt = "● 戰術未跑出 — 最可能候選"
        else:
            title_col = (96, 195, 255, 255)
            bar_col = (56, 168, 255, 255)
            title_txt = f"● 跑動辨識中：{step.candidates[0].name_zh}"

        draw.text((int(18 * scale), int(68 * scale)), title_txt, font=f_title, fill=title_col)

        # Top-3 sleek rounded probability bars
        for i, c in enumerate(step.candidates[:3]):
            y_base = int((104 + i * 42) * scale)
            pct = int(round(c.probability * 100))
            label = c.name_zh if len(c.name_zh) <= 22 else c.name_en
            draw.text((int(18 * scale), y_base), f"{i + 1}. {label}", font=f_row, fill=(238, 243, 252, 255) if i == 0 else (182, 196, 218, 235))
            pct_str = f"{pct}%"
            draw.text((W - int(52 * scale), y_base), pct_str, font=f_row, fill=title_col if i == 0 else (160, 176, 202, 235))

            bx1 = int(18 * scale)
            bx2 = W - int(18 * scale)
            by1 = y_base + int(22 * scale)
            by2 = by1 + int(8 * scale)
            draw.rounded_rectangle([bx1, by1, bx2, by2], radius=int(4 * scale), fill=(30, 42, 64, 235))
            fill_w = max(int(8 * scale), int((bx2 - bx1) * max(0.0, min(1.0, c.probability))))
            if pct > 0:
                fill_c = bar_col if i == 0 else (100, 125, 165, 235)
                draw.rounded_rectangle([bx1, by1, bx1 + fill_w, by2], radius=int(4 * scale), fill=fill_c)

    return img


def _render_tactical_court_panel(
    out,
    playbook_by_id,
    play_diagrams: Optional[Dict],
    scale: float,
    score_event=None,
) -> Image.Image:
    W = int(268 * scale)
    H = int(270 * scale)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    rad = int(14 * scale)
    draw.rounded_rectangle([0, 0, W - 1, H - 1], radius=rad, fill=(13, 20, 34, 224), outline=(58, 78, 112, 215), width=max(1, int(1.5 * scale)))

    f_hdr = _get_font(max(10, int(11 * scale)), bold=True)
    f_num = _get_font(max(9, int(10 * scale)), bold=True)

    step = out.step if out else None
    is_confirmed = bool(step and step.status == "CONFIRMED" and step.confirmed_play_id)
    active_pid = (
        step.confirmed_play_id
        if is_confirmed
        else (score_event.play_id if score_event is not None and score_event.play_id else None)
    )
    active_en = (
        step.confirmed_play_name_en
        if is_confirmed
        else (score_event.play_name_en if score_event is not None else "")
    )
    active_mirrored = bool(step.confirmed_mirrored) if is_confirmed else False

    if active_pid:
        hdr_txt = f"標準球員跑動圖 · {active_en}"
        hdr_col = (255, 199, 44, 255) if (score_event is not None and not is_confirmed) else (74, 238, 152, 255)
    else:
        hdr_txt = "即時 2D 半場戰術雷達"
        hdr_col = (175, 195, 225, 245)
    draw.text((int(12 * scale), int(9 * scale)), hdr_txt, font=f_hdr, fill=hdr_col)

    # Inner court rectangle
    pad_x = int(14 * scale)
    top_y = int(32 * scale)
    cw = W - 2 * pad_x
    ch = H - top_y - int(14 * scale)

    # Dark navy hardwood court surface
    draw.rounded_rectangle([pad_x, top_y, pad_x + cw, top_y + ch], radius=int(6 * scale), fill=(22, 33, 52, 245), outline=(92, 116, 154, 235), width=1)

    def ft(fx: float, fy: float) -> Tuple[int, int]:
        return (pad_x + int((fx / COURT_WIDTH) * cw), top_y + int((fy / COURT_LENGTH) * ch))

    line_c = (82, 106, 144, 220)
    # Paint box (GSW Royal Blue tint)
    p1 = ft(17, 0)
    p2 = ft(33, 19)
    draw.rectangle([p1[0], p1[1], p2[0], p2[1]], fill=(29, 66, 138, 110), outline=line_c, width=1)

    # Free throw circle
    ft_c = ft(25, 19)
    ft_r = int((6.0 / COURT_WIDTH) * cw)
    draw.ellipse([ft_c[0] - ft_r, ft_c[1] - ft_r, ft_c[0] + ft_r, ft_c[1] + ft_r], outline=line_c, width=1)

    # 3-point corner lines + arc
    draw.line([ft(3, 0), ft(3, 14)], fill=line_c, width=1)
    draw.line([ft(47, 0), ft(47, 14)], fill=line_c, width=1)
    hoop = ft(25, 5.25)
    r3_x = int((23.75 / COURT_WIDTH) * cw)
    r3_y = int((23.75 / COURT_LENGTH) * ch)
    draw.arc([hoop[0] - r3_x, hoop[1] - r3_y, hoop[0] + r3_x, hoop[1] + r3_y], start=21, end=159, fill=line_c, width=1)

    # Backboard & Orange Rim
    draw.line([ft(22, 4.0), ft(28, 4.0)], fill=(210, 220, 235, 240), width=2)
    rim_r = max(3, int(4 * scale))
    draw.ellipse([hoop[0] - rim_r, hoop[1] - rim_r, hoop[0] + rim_r, hoop[1] + rim_r], outline=(255, 145, 45, 255), width=2)

    # Draw Standard 5-Player Movement Diagram when CONFIRMED or SCORED
    if active_pid:
        pid = active_pid
        paths = None
        if play_diagrams and pid in play_diagrams:
            paths = play_diagrams[pid]
        elif pid in playbook_by_id:
            play = playbook_by_id[pid]
            paths = [[sample_waypoints(play.waypoints[r], k / 16.0) for k in range(17)] for r in range(5)]

        if paths:
            role_colors = [
                (255, 199, 44, 255),   # 1: Championship Gold
                (72, 235, 158, 255),   # 2: Emerald
                (86, 198, 255, 255),   # 3: Sky Cyan
                (255, 128, 176, 255),  # 4: Coral Pink
                (186, 152, 255, 255),  # 5: Lavender
            ]
            for r, path in enumerate(paths):
                col = role_colors[r % len(role_colors)]
                pts = [ft(COURT_WIDTH - x if active_mirrored else x, y) for x, y in path]
                if len(pts) >= 2:
                    draw.line(pts, fill=col, width=max(2, int(2.2 * scale)))
                    # Crisp arrowhead at final segment
                    x1, y1 = pts[-2]
                    x2, y2 = pts[-1]
                    ang = math.atan2(y2 - y1, x2 - x1)
                    if math.hypot(x2 - x1, y2 - y1) > 3:
                        alen = int(8 * scale)
                        a1 = (x2 - int(alen * math.cos(ang - 0.5)), y2 - int(alen * math.sin(ang - 0.5)))
                        a2 = (x2 - int(alen * math.cos(ang + 0.5)), y2 - int(alen * math.sin(ang + 0.5)))
                        draw.polygon([(x2, y2), a1, a2], fill=col)
                    # Numbered player start badge
                    br = int(8 * scale)
                    sx, sy = pts[0]
                    draw.ellipse([sx - br, sy - br, sx + br, sy + br], fill=col, outline=(11, 17, 29, 255), width=1)
                    draw.text((sx - int(3.5 * scale), sy - int(6 * scale)), str(r + 1), font=f_num, fill=(10, 15, 25, 255))

    # Live tracked Warriors player dots
    if out and out.reconstructed_offense_ft:
        pr = max(4, int(5.5 * scale))
        for i, (px, py) in enumerate(out.reconstructed_offense_ft):
            cx, cy = ft(px, py)
            is_h = (i == out.reconstructed_holder)
            fill_c = (255, 199, 44, 255) if is_h else (45, 140, 255, 255)
            if is_h:
                draw.ellipse([cx - pr - 3, cy - pr - 3, cx + pr + 3, cy + pr + 3], outline=(255, 199, 44, 180), width=2)
            draw.ellipse([cx - pr, cy - pr, cx + pr, cy + pr], fill=fill_c, outline=(255, 255, 255, 255), width=1)

    return img


def _render_score_callout_banner(score_event, alpha_mult: float, scale: float) -> Image.Image:
    """Render an ESPN-style Championship Gold 'PLAY SCORED!' callout banner with play name."""
    W = int(460 * scale)
    H = int(96 * scale)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    a_bg = int(232 * alpha_mult)
    a_fg = int(255 * alpha_mult)
    a_sub = int(210 * alpha_mult)

    # Obsidian glass body + glowing Championship Gold border
    draw.rounded_rectangle(
        [0, 0, W - 1, H - 1],
        radius=int(14 * scale),
        fill=(12, 18, 32, a_bg),
        outline=(255, 199, 44, a_fg),
        width=max(2, int(2 * scale)),
    )
    # Left Championship Gold accent strip
    draw.rounded_rectangle(
        [int(8 * scale), int(10 * scale), int(14 * scale), H - int(10 * scale)],
        radius=int(3 * scale),
        fill=(255, 199, 44, a_fg),
    )

    f_badge = _get_font(max(11, int(12 * scale)), bold=True)
    f_title = _get_font(max(16, int(20 * scale)), bold=True)
    f_sub = _get_font(max(11, int(12 * scale)), bold=False)

    # Top badge row: "● 進球入網！執行戰術" + probability
    draw.rounded_rectangle(
        [int(24 * scale), int(11 * scale), int(172 * scale), int(33 * scale)],
        radius=int(10 * scale),
        fill=(255, 199, 44, int(45 * alpha_mult)),
        outline=(255, 199, 44, a_sub),
        width=1,
    )
    draw.text((int(34 * scale), int(14 * scale)), "● 進球入網！執行戰術", font=f_badge, fill=(255, 212, 76, a_fg))

    prob_txt = f"信心 {score_event.probability * 100:.0f}%"
    draw.text((W - int(84 * scale), int(14 * scale)), prob_txt, font=f_badge, fill=(74, 238, 152, a_fg))

    # Main bold Traditional Chinese play name
    name_zh = score_event.play_name_zh or score_event.play_name_en or score_event.play_id
    if len(name_zh) > 26:
        name_zh = name_zh[:25] + "…"
    draw.text((int(24 * scale), int(40 * scale)), name_zh, font=f_title, fill=(255, 255, 255, a_fg))

    # Subtitle (English play name)
    sub_txt = score_event.play_name_en or score_event.play_id
    draw.text((int(24 * scale), int(71 * scale)), sub_txt, font=f_sub, fill=(176, 196, 226, a_sub))
    return img


def _draw_net_swish_ripple(frame_bgr: np.ndarray, score_event, age_sec: float) -> None:
    """Draw a subtle expanding Championship Gold halo ring at the rim/net on the scoring instant."""
    if age_sec < 0.0 or age_sec > 1.25 or score_event.rim_px is None:
        return
    ru, rv = int(score_event.rim_px[0]), int(score_event.rim_px[1])
    base_r = max(12.0, float(score_event.rim_r))
    prog = age_sec / 1.25
    alpha = max(0.0, 1.0 - prog)

    overlay = frame_bgr.copy()
    r1 = int(base_r * (1.1 + 1.8 * prog))
    r2 = int(base_r * (0.7 + 1.1 * prog))
    cv2.circle(overlay, (ru, rv), r1, (44, 199, 255), 3, cv2.LINE_AA)
    cv2.circle(overlay, (ru, rv), r2, (120, 240, 160), 2, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.72 * alpha, frame_bgr, 1.0 - 0.72 * alpha, 0, frame_bgr)


def _render_feedback_toast(toast_msg: str, alpha_mult: float, scale: float) -> Image.Image:
    """Render a crisp emerald confirmation toast when the user saves a [1-4] label correction."""
    W = int(460 * scale)
    H = int(46 * scale)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [0, 0, W - 1, H - 1],
        radius=int(12 * scale),
        fill=(12, 34, 26, int(230 * alpha_mult)),
        outline=(74, 238, 152, int(255 * alpha_mult)),
        width=max(1, int(2 * scale)),
    )
    f = _get_font(max(12, int(13 * scale)), bold=True)
    draw.text((int(16 * scale), int(13 * scale)), toast_msg, font=f, fill=(215, 255, 230, int(255 * alpha_mult)))
    return img


def _render_bottom_hotkey_bar(scale: float) -> Image.Image:
    W = int(760 * scale)
    H = int(32 * scale)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(15 * scale), fill=(11, 17, 29, 195), outline=(58, 78, 112, 175), width=1)
    f = _get_font(max(10, int(11 * scale)), bold=False)
    txt = "[1-4] 糾正答案  ·  [R] 重置  ·  [S] 球衣  ·  [B] 進球顯示  ·  [A] 箭頭  ·  [P] 暫停  ·  [Q] 離開"
    draw.text((int(18 * scale), int(8 * scale)), txt, font=f, fill=(200, 212, 232, 240))
    return img


def render_broadcast_ui(
    frame_bgr: np.ndarray,
    out,
    playbook_by_id,
    tracker_state: str,
    fps: float,
    gpu_label: str,
    paused: bool,
    model_tag: str = "NN",
    play_diagrams: Optional[Dict] = None,
    show_floor_arrows: bool = False,
    score_event=None,
    now_clock: float = 0.0,
    score_banner_sec: float = 3.8,
    feedback_toast: Optional[Tuple[str, float]] = None,
) -> None:
    """Render complete broadcast-grade AR overlay + Glassmorphic HUD + 2D Tactical Clipboard."""
    h_img, w_img = frame_bgr.shape[:2]
    scale = max(0.72, min(1.15, w_img / 1280.0))

    step = out.step if out else None
    H_inv = out.homography_ft_to_px if out else None

    # Check if made-shot callout banner is active
    active_score = None
    score_age = 999.0
    score_alpha = 0.0
    if score_event is not None:
        score_age = now_clock - float(score_event.t_sec)
        if 0.0 <= score_age <= score_banner_sec:
            active_score = score_event
            fade_start = max(0.5, score_banner_sec - 0.6)
            score_alpha = 1.0 if score_age <= fade_start else max(0.0, 1.0 - (score_age - fade_start) / 0.6)

    # 1. Soft 3D court paint wireframe & optional AR floor arrows (toggleable with 'a')
    if tracker_state == "LOCKED" and H_inv is not None:
        draw_soft_court_wireframe(frame_bgr, H_inv)
        if show_floor_arrows and step and step.status == "CONFIRMED" and step.confirmed_play_id:
            _draw_ar_floor_arrows(frame_bgr, step, H_inv, playbook_by_id, play_diagrams)

    # 1b. Golden net-swish ripple right on the hoop at the moment of scoring
    if active_score is not None:
        _draw_net_swish_ripple(frame_bgr, active_score, score_age)

    # 2. Top-Left Glassmorphic Play Card
    margin = int(16 * scale)
    left_panel = _render_left_hud_panel(out, tracker_state, fps, gpu_label, paused, model_tag, scale)
    _alpha_paste(frame_bgr, left_panel, margin, margin)

    # 3. Top-Right NBA 2D Tactical Clipboard (if frame is wide enough)
    court_panel = _render_tactical_court_panel(out, playbook_by_id, play_diagrams, scale, score_event=active_score)
    show_right = (w_img - court_panel.size[0] - margin > left_panel.size[0] + margin + 12)
    if show_right:
        _alpha_paste(frame_bgr, court_panel, w_img - court_panel.size[0] - margin, margin)

    # 3b. Made-Shot Play Name Callout Banner (appears the instant the ball drops through the net!)
    if active_score is not None and score_alpha > 0.02:
        banner = _render_score_callout_banner(active_score, score_alpha, scale)
        gap_left = margin + left_panel.size[0] + int(12 * scale)
        gap_right = (w_img - court_panel.size[0] - margin - int(12 * scale)) if show_right else (w_img - margin)
        if (gap_right - gap_left) >= banner.size[0]:
            bx_s = gap_left + (gap_right - gap_left - banner.size[0]) // 2
            by_s = margin
        else:
            bx_s = max(margin, (w_img - banner.size[0]) // 2)
            by_s = margin + left_panel.size[1] + int(10 * scale)
        _alpha_paste(frame_bgr, banner, bx_s, by_s)

    # 4. Bottom Floating Hotkey Pill Bar + optional [1-4] Feedback Saved Toast
    bar = _render_bottom_hotkey_bar(scale)
    bx = max(margin, (w_img - bar.size[0]) // 2)
    by = h_img - bar.size[1] - int(12 * scale)
    if by > left_panel.size[1] + margin + 10:
        _alpha_paste(frame_bgr, bar, bx, by)

    if feedback_toast is not None:
        t_msg, t_until = feedback_toast
        rem = t_until - now_clock
        if rem > 0.0:
            t_alpha = min(1.0, rem / 0.5)
            toast_img = _render_feedback_toast(t_msg, t_alpha, scale)
            tx = max(margin, (w_img - toast_img.size[0]) // 2)
            ty = max(margin, by - toast_img.size[1] - int(10 * scale))
            _alpha_paste(frame_bgr, toast_img, tx, ty)

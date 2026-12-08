#!/usr/bin/env python3
"""Astral Age — One Minute of Star Magic.

Renders a 60-second vertical (1080x1920, 24fps) 80s New Age space-magic
fantasy video with an original hooded star-traveller, plus an original
synthesised ambient soundtrack, then assembles video.mp4 and the
8-still sheet keyframes.jpg (exact commands from the kit RULES.txt).

Everything is drawn/synthesised by this program: no borrowed footage,
art, music or characters. Frames are piped to ffmpeg as raw video
(nothing huge is written to disk).

Usage:
    python3 make_video.py                 # full render (60s, 1080x1920)
    python3 make_video.py --smoke         # 6s, 360x640 smoke test
"""
import argparse
import math
import os
import random
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- palette
INDIGO = (11, 16, 53)
DEEP_PURPLE = (38, 16, 84)
MAGENTA = (255, 46, 136)
PINK = (255, 120, 180)
ORANGE = (255, 158, 44)
GOLD = (255, 214, 110)
TEAL = (25, 227, 214)
CYAN = (120, 220, 255)
WHITE = (255, 255, 255)
CLOAK = (16, 12, 44)
RIDGE = (10, 8, 30)


def title_font(w, size):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    return ImageFont.load_default()


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def vgrad(w, h, stops):
    """Vertical gradient through colour stops -> PIL RGB image."""
    ys = np.linspace(0.0, 1.0, h)
    cols = np.zeros((h, 3), dtype=np.float64)
    pos = [s[0] for s in stops]
    for ch in range(3):
        vals = [s[1][ch] for s in stops]
        cols[:, ch] = np.interp(ys, pos, vals)
    arr = np.repeat(cols[:, None, :], w, axis=1).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def glow_sprite(size, colour, power=2.2):
    """Soft radial glow, RGBA, white-hot core fading to transparent."""
    y, x = np.mgrid[0:size, 0:size]
    d = np.sqrt((x - size / 2.0) ** 2 + (y - size / 2.0) ** 2) / (size / 2.0)
    a = np.clip(1.0 - d, 0.0, 1.0) ** power
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    for i in range(3):
        rgba[:, :, i] = colour[i]
    rgba[:, :, 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


class Scene:
    def __init__(self, w, h, seed=7):
        self.w, self.h = w, h
        self.rng = random.Random(seed)
        self.stars = []
        for _ in range(340):
            self.stars.append((
                self.rng.uniform(0, w), self.rng.uniform(0, h * 0.82),
                self.rng.uniform(0.6, 2.4),
                self.rng.uniform(0.4, 2.2),
                self.rng.uniform(0, 6.28),
                self.rng.choice([WHITE, CYAN, GOLD, (255, 220, 240)]),
            ))
        self.dust = []
        for _ in range(90):
            self.dust.append((
                self.rng.uniform(0, w), self.rng.uniform(0, h),
                self.rng.uniform(1.0, 3.0),
                self.rng.uniform(0.05, 0.25),
                self.rng.uniform(0, 6.28),
            ))
        self.glow_gold = glow_sprite(320, GOLD)
        self.glow_teal = glow_sprite(320, TEAL)
        self.glow_mag = glow_sprite(420, MAGENTA)
        self.glow_white = glow_sprite(200, WHITE)
        # Precompute the per-shot sky gradients once (never per frame).
        self.bases = [self._base(s) for s in range(8)]
        # Precompute one vignette mask + black frame (never per frame).
        vig = Image.new("L", (w, h), 0)
        vd = ImageDraw.Draw(vig)
        vd.ellipse((-w * 0.25, -h * 0.2, w * 1.25, h * 1.2), fill=255)
        self.vig = vig.filter(ImageFilter.GaussianBlur(180))
        self.black = Image.new("RGB", (w, h), (0, 0, 0))
        self._ridge_cache = {}
        self.font_title = title_font(w, max(28, w // 13))
        self.font_sub = title_font(w, max(18, w // 30))

    def _base(self, shot):
        w, h = self.w, self.h
        stops = [
            [(0.0, INDIGO), (0.45, DEEP_PURPLE),
             (0.72, (120, 30, 90)), (1.0, (30, 10, 50))],
            [(0.0, (8, 10, 40)), (0.5, (40, 14, 90)),
             (1.0, (90, 20, 110))],
            [(0.0, (6, 12, 46)), (0.55, (24, 40, 110)),
             (1.0, (120, 40, 90))],
            [(0.0, (10, 14, 50)), (0.5, (30, 60, 120)),
             (1.0, (16, 20, 60))],
            [(0.0, (8, 20, 60)), (0.5, (20, 70, 110)),
             (1.0, (60, 20, 90))],
            [(0.0, (20, 10, 50)), (0.5, (90, 30, 80)),
             (1.0, (140, 90, 30))],
            [(0.0, (16, 20, 70)), (0.45, (70, 40, 120)),
             (0.70, (200, 90, 90)), (1.0, (40, 30, 80))],
            [(0.0, INDIGO), (0.45, DEEP_PURPLE),
             (0.72, (120, 30, 90)), (1.0, (30, 10, 50))],
        ][shot]
        return vgrad(w, h, stops)

    # -- shared pieces -------------------------------------------------
    def paste_glow(self, img, sprite, cx, cy, scale, alpha=255):
        s = int(sprite.width * scale)
        if s < 4:
            return
        sp = sprite.resize((s, s))
        if alpha < 255:
            a = sp.split()[3].point(lambda v: v * alpha // 255)
            sp.putalpha(a)
        img.paste(sp, (int(cx - s / 2), int(cy - s / 2)), sp)

    def draw_stars(self, dr, t, ymax=None):
        ymax = ymax if ymax is not None else self.h
        for (x, y, r, sp, ph, col) in self.stars:
            if y > ymax:
                continue
            tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * sp + ph))
            a = int(255 * tw)
            c = (col[0], col[1], col[2])
            if r < 1.2:
                dr.point((x, y), fill=c)
            else:
                dr.ellipse((x - r, y - r, x + r, y + r), fill=c)
                if r > 1.9:
                    dr.line((x - r * 2.2, y, x + r * 2.2, y), fill=c, width=1)
                    dr.line((x, y - r * 2.2, x, y + r * 2.2), fill=c, width=1)

    def draw_dust(self, dr, t, tint=GOLD):
        for (x, y, r, sp, ph) in self.dust:
            yy = (y + t * 14 * sp) % self.h
            xx = x + 18 * math.sin(t * 0.3 + ph)
            tw = 0.25 + 0.55 * (0.5 + 0.5 * math.sin(t * sp * 2 + ph))
            c = (int(tint[0] * tw), int(tint[1] * tw), int(tint[2] * tw))
            dr.ellipse((xx - r, yy - r, xx + r, yy + r), fill=c)

    def draw_ridge(self, dr, y0, peak=90):
        # Deterministic ridge: cached points, so the ridge never jitters
        # between frames (a fresh RNG per frame would make it flicker).
        key = (y0, peak)
        if key not in self._ridge_cache:
            rr = random.Random(f"ridge-{y0}-{peak}")
            w, h = self.w, self.h
            pts = [(0, h), (0, y0 + rr.uniform(-8, 8))]
            x = 0
            while x < w:
                x += rr.uniform(90, 220)
                pts.append((min(x, w), y0 - rr.uniform(0, peak)))
            pts.append((w, y0 + 10))
            pts.append((w, h))
            self._ridge_cache[key] = pts
        dr.polygon(self._ridge_cache[key], fill=RIDGE)

    def draw_traveller(self, dr, img, x, ybase, s, t, lantern=True,
                       rim=TEAL):
        """Original hooded star-traveller, standing on ybase, height ~s."""
        bob = 3 * math.sin(t * 1.4)
        y = ybase + bob
        # cloak: flowing hooded silhouette
        sway = 6 * math.sin(t * 0.9)
        pts = [
            (x - 0.20 * s, y - 0.58 * s),
            (x + 0.20 * s, y - 0.58 * s),
            (x + 0.30 * s + sway, y - 0.10 * s),
            (x + 0.36 * s + sway, y),
            (x - 0.36 * s - sway, y),
            (x - 0.30 * s - sway, y - 0.10 * s),
        ]
        dr.polygon(pts, fill=CLOAK)
        # rim light along the cloak's lit edge
        dr.line([(x + 0.20 * s, y - 0.58 * s),
                 (x + 0.30 * s + sway, y - 0.10 * s),
                 (x + 0.36 * s + sway, y)], fill=rim, width=3)
        # hood
        dr.ellipse((x - 0.17 * s, y - 0.86 * s, x + 0.17 * s, y - 0.52 * s),
                   fill=CLOAK)
        # face shadow with warm lantern light inside the hood
        dr.ellipse((x - 0.10 * s, y - 0.78 * s, x + 0.10 * s, y - 0.58 * s),
                   fill=(8, 6, 22))
        self.paste_glow(img, self.glow_gold, x, y - 0.68 * s, 0.28)
        # staff + lantern orb
        if lantern:
            sx = x + 0.30 * s
            dr.line([(sx, y - 0.02 * s), (sx + 0.05 * s, y - 0.98 * s)],
                    fill=(60, 44, 90), width=5)
            self.paste_glow(img, self.glow_gold, sx + 0.05 * s,
                            y - 1.02 * s, 0.55)
            dr.ellipse((sx - 0.05 * s, y - 1.08 * s, sx + 0.15 * s,
                        y - 0.94 * s), fill=GOLD)
        return y

    def draw_sun(self, dr, img, cx, cy, r, t):
        """Striped 80s synthwave sun."""
        n = 48
        sun = Image.new("RGB", (r * 2, r * 2), (0, 0, 0))
        arr = np.zeros((r * 2, r * 2, 3), dtype=np.uint8)
        yy = np.linspace(0, 1, r * 2)
        for ch in range(3):
            arr[:, :, ch] = np.interp(
                yy, [0, 0.55, 1], [ORANGE[ch], MAGENTA[ch], PINK[ch]]
            )[:, None]
        sun = Image.fromarray(arr, "RGB")
        mask = Image.new("L", (r * 2, r * 2), 0)
        md = ImageDraw.Draw(mask)
        md.ellipse((0, 0, r * 2, r * 2), fill=255)
        img.paste(sun, (int(cx - r), int(cy - r)), mask)
        # slits, widening toward the bottom
        gap = 4
        y = cy + r * 0.05
        k = 0
        while y < cy + r:
            th = 3 + k * 3
            dr.rectangle((cx - r, y, cx + r, y + th), fill=INDIGO)
            y += th + gap + k * 2
            k += 1
        self.paste_glow(img, self.glow_mag, cx, cy, r / 130.0, alpha=120)

    def draw_planet(self, dr, img, cx, cy, r, t):
        """Ringed planet, slowly turning bands."""
        # ring behind
        dr.ellipse((cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42),
                   outline=(200, 170, 255), width=10)
        dr.ellipse((cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42),
                   outline=GOLD, width=3)
        # body with bands
        dr.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(64, 32, 110))
        for i, col in enumerate([(96, 52, 150), (150, 80, 190),
                                 (52, 24, 96), (190, 120, 220)]):
            yy = cy - r * 0.6 + i * r * 0.38 + 6 * math.sin(t * 0.5 + i)
            dr.chord((cx - r, cy - r, cx + r, cy + r),
                     200 + i * 8, 340 - i * 8, fill=col)
        # ring in front (lower arc)
        dr.arc((cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42),
               15, 165, fill=(220, 200, 255), width=10)
        dr.arc((cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42),
               15, 165, fill=GOLD, width=3)

    def draw_whale(self, dr, img, cx, cy, s, t):
        """Great star-whale: a constellation beast made of light."""
        self.paste_glow(img, self.glow_teal, cx, cy, s / 90.0, alpha=170)
        # body
        body = [(cx - 1.0 * s, cy), (cx - 0.7 * s, cy - 0.34 * s),
                (cx + 0.1 * s, cy - 0.42 * s), (cx + 0.8 * s, cy - 0.22 * s),
                (cx + 1.0 * s, cy), (cx + 0.8 * s, cy + 0.24 * s),
                (cx + 0.1 * s, cy + 0.38 * s), (cx - 0.7 * s, cy + 0.30 * s)]
        dr.polygon(body, fill=(28, 44, 110))
        # bright teal rim so the beast reads against the dark sky
        dr.line(body + [body[0]], fill=TEAL, width=4)
        # tail flukes
        tail = [(cx - 1.0 * s, cy), (cx - 1.45 * s, cy - 0.5 * s),
                (cx - 1.25 * s, cy), (cx - 1.45 * s, cy + 0.5 * s)]
        dr.polygon(tail, fill=(28, 44, 110))
        dr.line(tail + [tail[0]], fill=TEAL, width=4)
        # star-spots along the body
        for i in range(26):
            a = i / 26.0
            px = cx - 0.9 * s + a * 1.8 * s
            py = cy + 0.28 * s * math.sin(a * 5.0 + t * 0.6)
            tw = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(t * 2 + i * 1.7))
            r = 3.5 + 3 * tw
            dr.ellipse((px - r, py - r, px + r, py + r),
                       fill=(255, 240, 200))
            if i % 3 == 0:
                dr.line((px - r * 2.4, py, px + r * 2.4, py),
                        fill=(255, 240, 200), width=1)
                dr.line((px, py - r * 2.4, px, py + r * 2.4),
                        fill=(255, 240, 200), width=1)
        # eye
        dr.ellipse((cx + 0.72 * s, cy - 0.10 * s, cx + 0.80 * s, cy - 0.02 * s),
                   fill=CYAN)

    def draw_portal(self, dr, img, cx, cy, r, t):
        self.paste_glow(img, self.glow_mag, cx, cy, r / 110.0, alpha=150)
        for i in range(150):
            a = i * 0.42 + t * 1.1
            rr = r * (0.12 + 0.88 * i / 150.0)
            px = cx + rr * math.cos(a)
            py = cy + rr * math.sin(a) * 0.9
            col = lerp(MAGENTA, TEAL, i / 150.0)
            rad = 2 + 4 * (i / 150.0)
            dr.ellipse((px - rad, py - rad, px + rad, py + rad), fill=col)
        dr.ellipse((cx - r * 0.10, cy - r * 0.10, cx + r * 0.10, cy + r * 0.10),
                   fill=WHITE)

    def draw_islands(self, dr, img, t):
        w, h = self.w, self.h
        for i, (bx, by, s, hue) in enumerate([
                (0.18, 0.30, 120, TEAL), (0.68, 0.22, 150, MAGENTA),
                (0.45, 0.48, 100, CYAN), (0.82, 0.55, 90, GOLD)]):
            bob = 14 * math.sin(t * 0.7 + i * 1.9)
            x, y = w * bx, h * by + bob
            pts = [(x, y - s), (x + s * 0.55, y - s * 0.2), (x + s * 0.3, y + s),
                   (x - s * 0.3, y + s * 0.6), (x - s * 0.55, y - s * 0.1)]
            dr.polygon(pts, fill=(24, 20, 70))
            dr.line([pts[0], pts[1], pts[2]], fill=hue, width=3)
            self.paste_glow(img, self.glow_teal if hue == TEAL else
                            self.glow_gold, x, y + s * 0.7, 0.5, alpha=90)

    def draw_comet(self, dr, t, x0, y0, vx, vy, life):
        p = (t % life) / life
        x = x0 + vx * p
        y = y0 + vy * p
        for k in range(14):
            q = k / 14.0
            px = x - vx * 0.02 * k
            py = y - vy * 0.02 * k
            a = int(220 * (1 - q))
            dr.line((px, py, px + vx * 0.012, py + vy * 0.012),
                    fill=(255, 240, 200), width=max(1, 4 - k // 4))
        dr.ellipse((x - 5, y - 5, x + 5, y + 5), fill=WHITE)

    def draw_sea(self, dr, t, y0, y1, col_top, col_bot):
        w = self.w
        for yy in range(y0, y1, 9):
            f = (yy - y0) / max(1, (y1 - y0))
            col = lerp(col_top, col_bot, f)
            for k in range(7):
                x = ((k * 173 + int(t * 30)) % (w + 200)) - 100
                ln = 40 + 90 * ((k * 37) % 10) / 10.0
                dr.line((x, yy, x + ln, yy), fill=col, width=2)

    # -- the eight shots ------------------------------------------------
    def frame(self, shot, lt, gt):
        """lt: seconds inside the shot (0..7.5); gt: seconds in the video."""
        w, h = self.w, self.h
        if shot == 0:
            img = self.bases[0].copy()
            dr = ImageDraw.Draw(img, "RGBA")
            self.draw_stars(dr, gt)
            self.draw_planet(dr, img, w * 0.72, h * 0.22, 150, gt)
            self.draw_sun(dr, img, w * 0.30, h * 0.62, 190, gt)
            self.draw_ridge(dr, h * 0.86, 70)
            self.draw_traveller(dr, img, w * 0.50, h * 0.88, 300, gt)
            dr.text((w * 0.5, h * 0.10), "ASTRAL AGE",
                    fill=(255, 220, 150), anchor="mm",
                    font=self.font_title)
            self.paste_glow(img, self.glow_gold, w * 0.5, h * 0.88, 0.9,
                            alpha=80)
        elif shot == 1:
            img = self.bases[1].copy()
            dr = ImageDraw.Draw(img, "RGBA")
            self.draw_stars(dr, gt)
            self.draw_portal(dr, img, w * 0.5, h * 0.42, 260, gt)
            self.draw_ridge(dr, h * 0.88, 60)
            self.draw_traveller(dr, img, w * 0.50, h * 0.90, 280, gt)
            self.draw_dust(dr, gt, tint=MAGENTA)
        elif shot == 2:
            img = self.bases[2].copy()
            dr = ImageDraw.Draw(img, "RGBA")
            self.draw_stars(dr, gt)
            self.draw_islands(dr, img, gt)
            self.draw_comet(dr, gt, w * 0.1, h * 0.12, 900, 260, 4.0)
            self.draw_comet(dr, gt + 2.0, w * 0.7, h * 0.05, -700, 300, 5.0)
            # traveller drifting between islands, small
            self.draw_traveller(dr, img, w * 0.5 + 40 * math.sin(gt * 0.5),
                                h * 0.72, 170, gt)
            self.draw_dust(dr, gt, tint=CYAN)
        elif shot == 3:
            img = self.bases[3].copy()
            dr = ImageDraw.Draw(img, "RGBA")
            self.draw_stars(dr, gt)
            # light bridge: converging lines to the horizon
            hx, hy = w * 0.5, h * 0.42
            for k in range(-4, 5):
                dr.line([(w * 0.5 + k * 26, h), (hx + k * 130, hy)],
                        fill=(90, 200, 220), width=3)
            for k in range(6):
                yy = hy + (h - hy) * (k / 6.0) ** 1.6
                dr.line((w * 0.18, yy, w * 0.82, yy), fill=(60, 140, 180),
                        width=2)
            self.draw_whale(dr, img, w * 0.5 + 60 * math.sin(gt * 0.25),
                            h * 0.24, 210, gt)
            self.draw_traveller(dr, img, w * 0.5, h * 0.86, 260, gt)
        elif shot == 4:
            img = self.bases[4].copy()
            dr = ImageDraw.Draw(img, "RGBA")
            self.draw_stars(dr, gt)
            wx = w * 0.5 + (lt - 3.75) * 26  # whale glides across
            self.draw_whale(dr, img, wx, h * 0.38, 300, gt)
            self.paste_glow(img, self.glow_gold, w * 0.5, h * 0.78, 1.1,
                            alpha=120)
            # traveller reaching out toward the whale
            self.draw_traveller(dr, img, w * 0.5, h * 0.86, 280, gt)
            dr.line([(w * 0.5 + 60, h * 0.86 - 150),
                     (w * 0.5 + 150, h * 0.86 - 260)], fill=GOLD, width=4)
            self.draw_dust(dr, gt, tint=TEAL)
        elif shot == 5:
            img = self.bases[5].copy()
            dr = ImageDraw.Draw(img, "RGBA")
            self.draw_stars(dr, gt)
            # stardust storm: dense gold motes
            for _ in range(60):
                rr = random.Random(int(gt * 24) * 7 + _)
                x = rr.uniform(0, w)
                y = (rr.uniform(0, h) + gt * 260) % h
                r = rr.uniform(1, 3.5)
                dr.ellipse((x - r, y - r, x + r, y + r), fill=GOLD)
            self.draw_traveller(dr, img, w * 0.5, h * 0.88, 320, gt)
            self.paste_glow(img, self.glow_gold, w * 0.5, h * 0.62, 1.6,
                            alpha=170)
            self.draw_ridge(dr, h * 0.90, 60)
        elif shot == 6:
            img = self.bases[6].copy()
            dr = ImageDraw.Draw(img, "RGBA")
            self.draw_stars(dr, gt, ymax=h * 0.5)
            self.draw_sun(dr, img, w * 0.5, h * 0.66, 230, gt)
            self.draw_sea(dr, gt, int(h * 0.70), int(h * 0.92),
                          (255, 150, 90), (40, 30, 90))
            self.draw_ridge(dr, h * 0.94, 50)
            self.draw_traveller(dr, img, w * 0.5, h * 0.95, 300, gt,
                                rim=GOLD)
            self.draw_dust(dr, gt, tint=GOLD)
        else:  # shot 7: bookend — back on the ridge, lantern raised
            img = self.bases[7].copy()
            dr = ImageDraw.Draw(img, "RGBA")
            self.draw_stars(dr, gt)
            self.draw_planet(dr, img, w * 0.72, h * 0.22, 150, gt)
            self.draw_sun(dr, img, w * 0.30, h * 0.62, 190, gt)
            self.draw_ridge(dr, h * 0.86, 70)
            self.draw_traveller(dr, img, w * 0.50, h * 0.88, 300, gt,
                                rim=GOLD)
            self.paste_glow(img, self.glow_gold, w * 0.5, h * 0.55, 1.4,
                            alpha=130)
            dr.text((w * 0.5, h * 0.10), "ASTRAL AGE",
                    fill=(255, 220, 150), anchor="mm",
                    font=self.font_title)
            dr.text((w * 0.5, h * 0.14), "to be continued",
                    fill=(200, 200, 255), anchor="mm",
                    font=self.font_sub)
        # gentle vignette (precomputed mask)
        return Image.composite(img, self.black, self.vig)


# ---------------------------------------------------------------- audio
def synth_audio(path, seconds=60.0, sr=44100):
    """Original ambient New Age pad: slow chord wash + pentatonic sparkles
    + soft wind. Pure synthesis, no samples, no borrowed music."""
    n = int(seconds * sr)
    t = np.arange(n) / sr
    # chord progression: Am9 -> Fmaj7 -> Cmaj7 -> Gadd9, 15s each
    chords = [
        [110.00, 130.81, 164.81, 196.00, 246.94],   # A2 C3 E3 G3 B3
        [87.31, 110.00, 130.81, 164.81, 220.00],   # F2 A2 C3 E3 A3
        [130.81, 164.81, 196.00, 246.94, 261.63],  # C3 E3 G3 B3 C4
        [98.00, 123.47, 146.83, 196.00, 220.00],   # G2 B2 D3 G3 A3
    ]
    sig = np.zeros(n)
    for ci, freqs in enumerate(chords):
        a, b = int(ci * 15 * sr), int(min((ci + 1) * 15, seconds) * sr)
        seg = np.arange(b - a) / sr
        env = np.minimum(1.0, seg / 4.0) * np.minimum(
            1.0, (b - a) / sr - seg) ** 0.5
        # crossfade 2s at the edges
        env *= np.clip(np.minimum(seg, (b - a) / sr - seg) / 2.0, 0, 1) ** 0.5
        for fi, f in enumerate(freqs):
            amp = 0.05 / (1 + fi * 0.7)
            sig[a:b] += amp * env * np.sin(2 * np.pi * f * seg)
            sig[a:b] += amp * 0.35 * env * np.sin(2 * np.pi * f * 2 * seg)
            sig[a:b] += amp * 0.15 * env * np.sin(2 * np.pi * f * 3.01 * seg)
    # slow shimmer tremolo
    sig *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.07 * t)
    # pentatonic sparkles, deterministic
    rng = random.Random(42)
    penta = [523.25, 587.33, 659.25, 783.99, 880.00, 1046.50]
    for k in range(46):
        st = rng.uniform(1.0, seconds - 2.0)
        f = rng.choice(penta) * rng.choice([1.0, 1.0, 2.0])
        ln = rng.uniform(0.9, 2.2)
        a = int(st * sr)
        b = min(n, a + int(ln * sr))
        seg = np.arange(b - a) / sr
        pluck = 0.10 * np.exp(-seg * 2.2) * np.sin(2 * np.pi * f * seg)
        sig[a:b] += pluck
    # soft wind: smoothed noise, very quiet
    noise = np.cumsum(rng_random_noise(n)) * 0.002
    noise = noise - np.mean(noise)
    sig += 0.05 * noise / (np.max(np.abs(noise)) + 1e-9)
    # normalise to -3 dBFS peak
    sig = sig / (np.max(np.abs(sig)) + 1e-9) * 0.7
    stereo = np.stack([sig, sig * 0.94], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


def rng_random_noise(n):
    rng = np.random.default_rng(11)
    return rng.standard_normal(n)


# ---------------------------------------------------------------- sheet
def make_sheet(video, out_jpg, workdir):
    """Exact commands from the kit RULES.txt (8 stills, tile 4x2)."""
    import subprocess as sp
    d = sp.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", video], text=True).strip()
    dur = float(d)
    for i in range(8):
        tt = (i + 0.5) * dur / 8
        sp.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{tt:.3f}",
                "-i", video, "-frames:v", "1", "-vf",
                "scale=248:441:force_original_aspect_ratio=decrease,"
                "pad=248:441:(ow-iw)/2:(oh-ih)/2:black",
                os.path.join(workdir, f"still-{i}.png")],
               check=True)
    sp.run(["ffmpeg", "-v", "error", "-y",
            "-i", os.path.join(workdir, "still-%d.png"),
            "-vf", "tile=4x2:padding=4:color=black", "-frames:v", "1",
            "-q:v", "3", out_jpg], check=True)
    return out_jpg


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true",
                    help="6s, 360x640 smoke test")
    ap.add_argument("--outdir", default=HERE)
    args = ap.parse_args()

    if args.smoke:
        w, h, fps, dur = 360, 640, 12, 6.0
        tag = "smoke"
    else:
        w, h, fps, dur = 1080, 1920, 24, 60.0
        tag = "full"
    shot_len = dur / 8.0
    n_frames = int(dur * fps)
    outdir = args.outdir
    os.makedirs(outdir, exist_ok=True)
    video = os.path.join(outdir, "video.mp4")
    audio = os.path.join(outdir, "audio.wav")
    sheet = os.path.join(outdir, "keyframes.jpg")

    print(f"[{tag}] rendering {n_frames} frames {w}x{h} @ {fps}fps ...",
          flush=True)
    synth_audio(audio, seconds=dur)
    ff = ["ffmpeg", "-v", "error", "-y",
          "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
          "-r", str(fps), "-i", "-",
          "-i", audio,
          "-map", "0:v", "-map", "1:a",
          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
          "-preset", "medium",
          "-c:a", "aac", "-b:a", "128k",
          "-shortest", "-movflags", "+faststart", video]
    proc = subprocess.Popen(ff, stdin=subprocess.PIPE)
    # gentle camera drift: render on a slightly larger canvas, crop moving
    pad_x, pad_y = 40, 70
    big = Scene(w + pad_x * 2, h + pad_y * 2)
    for f in range(n_frames):
        gt = f / fps
        shot = min(7, int(gt / shot_len))
        lt = gt - shot * shot_len
        # drift the crop box slowly (sinusoidal pan)
        ox = int(pad_x + pad_x * 0.8 * math.sin(gt * 0.11))
        oy = int(pad_y + pad_y * 0.8 * math.sin(gt * 0.07 + 1.3))
        frame = big.frame(shot, lt, gt)
        frame = frame.crop((ox, oy, ox + w, oy + h))
        proc.stdin.write(frame.tobytes())
        if f % 240 == 0:
            print(f"  frame {f}/{n_frames} (shot {shot + 1}/8)",
                  flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        print("ffmpeg failed", file=sys.stderr)
        sys.exit(1)
    print(f"[{tag}] video written: {video} "
          f"({os.path.getsize(video)} bytes)", flush=True)

    make_sheet(video, sheet, outdir)
    size = os.path.getsize(sheet)
    print(f"[{tag}] sheet written: {sheet} ({size} bytes)", flush=True)
    if size > 1_048_576:
        print("sheet over 1 MiB, re-encoding at -q:v 8", flush=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y",
                        "-i", os.path.join(outdir, "still-%d.png"),
                        "-vf", "tile=4x2:padding=4:color=black",
                        "-frames:v", "1", "-q:v", "8", sheet], check=True)
        print(f"sheet now {os.path.getsize(sheet)} bytes", flush=True)
    # save a mid-shot preview frame for eyeballing
    prev = big.frame(0, 3.75, 3.75)
    prev.save(os.path.join(outdir, "preview-shot1.png"))
    print("done", flush=True)


if __name__ == "__main__":
    main()

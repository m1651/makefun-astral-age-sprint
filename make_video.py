#!/usr/bin/env python3
"""Astral Age Sprint — procedural 80s New Age space-magic fantasy pilot.

Renders a 45s vertical (1080x1920) video from scratch with PIL + numpy and
encodes it with ffmpeg, plus a synthesized synth-pad soundtrack.

Everything is original: nebula fields, chrome geometry, glowing sigils and
the hooded traveller are all drawn procedurally. No borrowed art, no text.
"""
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

W, H = 540, 960          # render resolution; ffmpeg upscales to 1080x1920
FPS = 24
DUR = 45.0
NFRAMES = int(FPS * DUR)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "video.mp4")
AUD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio.wav")
SEED = 20261207

rng = np.random.default_rng(SEED)


# ---------------------------------------------------------------- utilities
def clamp(a):
    return np.clip(a, 0, 255).astype(np.uint8)


def screen(base, glow, strength=1.0):
    """Screen-blend a glow layer onto base (both uint8 RGB arrays)."""
    b = base.astype(np.float32)
    g = glow.astype(np.float32) * strength
    out = 255.0 - (255.0 - b) * (255.0 - g) / 255.0
    return clamp(out)


def add(base, glow, strength=1.0):
    return clamp(base.astype(np.float32) + glow.astype(np.float32) * strength)


def smooth_field(seed, w, h, octaves=(4, 8, 16), weights=(0.55, 0.3, 0.15)):
    """Smooth cloudy noise field in [0,1], low-res upscaled + blurred."""
    r = np.random.default_rng(seed)
    field = np.zeros((h, w), dtype=np.float32)
    for oct_, wt in zip(octaves, weights):
        small = r.random((max(2, h // oct_), max(2, w // oct_))).astype(np.float32)
        img = Image.fromarray((small * 255).astype(np.uint8)).resize(
            (w, h), Image.BICUBIC)
        field += np.asarray(img, dtype=np.float32) / 255.0 * wt
    return field / field.max()


def nebula(seed, palette, w=W, h=H, brightness=1.0):
    """Airbrushed nebula sky: large soft clouds tinted through a palette.

    palette: list of (position, (r,g,b)) stops from dark to bright.
    """
    # very low-res cloudy fields, upscaled + heavily blurred => soft airbrush
    f1 = smooth_field(seed, w // 9, h // 9)
    f1 = np.asarray(Image.fromarray((f1 * 255).astype(np.uint8))
                    .resize((w, h), Image.BICUBIC)
                    .filter(ImageFilter.GaussianBlur(26)),
                    dtype=np.float32) / 255.0
    f2 = smooth_field(seed + 77, w // 5, h // 5)
    f2 = np.asarray(Image.fromarray((f2 * 255).astype(np.uint8))
                    .resize((w, h), Image.BICUBIC)
                    .filter(ImageFilter.GaussianBlur(14)),
                    dtype=np.float32) / 255.0
    f = np.clip(f1 * 0.8 + f2 * 0.35, 0, 1)
    pos = np.array([p[0] for p in palette], dtype=np.float32)
    cols = np.array([p[1] for p in palette], dtype=np.float32)
    img = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        img[..., c] = np.interp(f, pos, cols[:, c])
    # large soft colour clouds (pink / cyan / violet) for airbrushed depth
    r = np.random.default_rng(seed + 5)
    clouds = Image.new("RGB", (w, h), (0, 0, 0))
    dc = ImageDraw.Draw(clouds)
    accents = [(255, 90, 170), (80, 200, 255), (170, 90, 255), (255, 150, 120)]
    for k in range(5):
        cx, cy = r.uniform(0, w), r.uniform(0, h)
        rw, rh = r.uniform(90, 260), r.uniform(60, 170)
        dc.ellipse([cx - rw, cy - rh, cx + rw, cy + rh],
                   fill=accents[k % len(accents)])
    clouds = clouds.filter(ImageFilter.GaussianBlur(70))
    img = screen(img, np.asarray(clouds, dtype=np.float32), 0.5).astype(np.float32)
    # gentle vignette to ground the frame
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = (xx / w - 0.5) * 2
    dy = (yy / h - 0.5) * 2
    vig = np.clip(1.0 - 0.35 * (dx ** 2 + dy ** 2), 0.55, 1.0)
    img *= vig[..., None]
    return Image.fromarray(clamp(img * brightness))


def star_layer(seed, n, w=W, h=H, ymax=None):
    """Precomputed star positions + sizes + phases for twinkling."""
    r = np.random.default_rng(seed)
    xs = r.uniform(0, w, n)
    ys = r.uniform(0, (ymax or h), n)
    sz = r.choice([1, 1, 1, 2, 2, 3], n)
    ph = r.uniform(0, 2 * math.pi, n)
    sp = r.uniform(0.5, 2.0, n)
    return xs, ys, sz, ph, sp


def draw_stars(img, stars, t, alpha=1.0):
    d = ImageDraw.Draw(img, "RGBA")
    xs, ys, sz, ph, sp = stars
    for x, y, s, p, v in zip(xs, ys, sz, ph, sp):
        tw = 0.55 + 0.45 * math.sin(t * v * 2.0 + p)
        a = int(255 * tw * alpha)
        col = (255, 255, 255, a) if s < 3 else (190, 220, 255, a)
        d.ellipse([x - s / 2, y - s / 2, x + s / 2, y + s / 2], fill=col)
        if s >= 3:  # cross sparkle on the brightest stars
            d.line([x - s * 2, y, x + s * 2, y], fill=(200, 230, 255, a // 2), width=1)
            d.line([x, y - s * 2, x, y + s * 2], fill=(200, 230, 255, a // 2), width=1)
    return img


def glow_layer(draw_fn, blur=18):
    """Draw shapes on black, blur, return RGB array (the glow)."""
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(layer)
    draw_fn(d)
    return np.asarray(layer.filter(ImageFilter.GaussianBlur(blur)),
                      dtype=np.float32)


def sigil_points(cx, cy, r, n=12):
    pts = []
    for k in range(n):
        a = 2 * math.pi * k / n - math.pi / 2
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def draw_sigil(d, cx, cy, r, rot, col, width=3, alpha=255):
    """Glowing rune circle: rings, spokes, tick runes, inner triangle."""
    c = col + (alpha,)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=c, width=width)
    d.ellipse([cx - r * 0.78, cy - r * 0.78, cx + r * 0.78, cy + r * 0.78],
              outline=c, width=max(1, width - 1))
    for k in range(12):
        a = rot + 2 * math.pi * k / 12
        x1, y1 = cx + r * 0.72 * math.cos(a), cy + r * 0.72 * math.sin(a)
        x2, y2 = cx + r * 0.98 * math.cos(a), cy + r * 0.98 * math.sin(a)
        d.line([x1, y1, x2, y2], fill=c, width=2)
        # rune tick just outside the ring
        x3, y3 = cx + r * 1.06 * math.cos(a), cy + r * 1.06 * math.sin(a)
        x4, y4 = cx + r * 1.14 * math.cos(a + 0.25), cy + r * 1.14 * math.sin(a + 0.25)
        d.line([x3, y3, x4, y4], fill=c, width=2)
    # inner triangle
    tri = []
    for k in range(3):
        a = rot * 1.5 + 2 * math.pi * k / 3 - math.pi / 2
        tri.append((cx + r * 0.5 * math.cos(a), cy + r * 0.5 * math.sin(a)))
    d.polygon(tri, outline=c, width=2)
    d.ellipse([cx - r * 0.10, cy - r * 0.10, cx + r * 0.10, cy + r * 0.10],
              fill=c)


def draw_traveller(d, cx, base_y, scale, rim=(120, 220, 255), sway=0.0,
                   arm_raise=0.0, staff=True):
    """Hooded traveller silhouette, dark with a neon rim light.

    cx: centre x, base_y: hem y, scale: height in px. arm_raise 0..1 lifts
    both arms (finale pose). sway: small horizontal lean.
    """
    s = scale
    lean = sway * s * 0.06
    # cloak: flared hooded robe
    cloak = [
        (cx - s * 0.15 + lean, base_y - s * 0.62),
        (cx + s * 0.15 + lean, base_y - s * 0.62),
        (cx + s * 0.24 + lean, base_y),
        (cx + s * 0.08 + lean, base_y - s * 0.02),
        (cx - s * 0.08 + lean, base_y - s * 0.02),
        (cx - s * 0.24 + lean, base_y),
    ]
    d.polygon(cloak, fill=(8, 6, 18))
    # centre fold line down the cloak
    d.line([(cx + lean, base_y - s * 0.60), (cx + lean, base_y - s * 0.03)],
           fill=(40, 30, 70), width=2)
    # hood
    hx, hy = cx + lean, base_y - s * 0.72
    d.ellipse([hx - s * 0.13, hy - s * 0.14, hx + s * 0.13, hy + s * 0.10],
              fill=(8, 6, 18))
    # face shadow with two faint glowing eyes
    d.ellipse([hx - s * 0.075, hy - s * 0.06, hx + s * 0.075, hy + s * 0.02],
              fill=(2, 1, 6))
    d.ellipse([hx - s * 0.045, hy - s * 0.035, hx - s * 0.015, hy - s * 0.005],
              fill=(150, 240, 255))
    d.ellipse([hx + s * 0.015, hy - s * 0.035, hx + s * 0.045, hy - s * 0.005],
              fill=(150, 240, 255))
    # rim light on the cloak edge facing the light
    d.line([(cx - s * 0.15 + lean, base_y - s * 0.62),
            (cx - s * 0.24 + lean, base_y)], fill=rim, width=3)
    d.arc([hx - s * 0.13, hy - s * 0.14, hx + s * 0.13, hy + s * 0.10],
          start=140, end=260, fill=rim, width=3)
    if staff:
        sx = cx + s * 0.30 + lean
        d.line([sx, base_y - s * 0.95, sx, base_y - s * 0.05],
               fill=(30, 22, 48), width=5)
    # arms
    if arm_raise > 0.01:
        for side in (-1, 1):
            ax0 = cx + side * s * 0.15 + lean
            ay0 = base_y - s * 0.58
            ax1 = cx + side * s * (0.15 + 0.28 * arm_raise) + lean
            ay1 = base_y - s * (0.58 + 0.30 * arm_raise)
            d.line([ax0, ay0, ax1, ay1], fill=(8, 6, 18), width=max(4, int(s * 0.05)))
            d.line([ax0, ay0, ax1, ay1], fill=rim, width=2)
    return (cx + s * 0.30 + lean, base_y - s * 0.95)  # staff tip


def orb_glow(cx, cy, r, col, t):
    """Pulsing glowing orb as a blurred-disc glow layer."""
    def fn(d):
        rr = r * (1.0 + 0.08 * math.sin(t * 2.2))
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=col)
        d.ellipse([cx - rr * 0.45, cy - rr * 0.45, cx + rr * 0.45, cy + rr * 0.45],
                  fill=(255, 255, 255))
    return glow_layer(fn, blur=14)


def planet(img, cx, cy, r, col_hi, col_lo, ring=True):
    """Banded ringed planet, drawn with PIL gradients."""
    d = ImageDraw.Draw(img, "RGBA")
    for k in range(r, 0, -1):
        f = k / r
        col = tuple(int(col_lo[i] + (col_hi[i] - col_lo[i]) * (1 - f))
                    for i in range(3))
        d.ellipse([cx - k, cy - k * 0.92, cx + k, cy + k * 0.92],
                  fill=col + (255,))
    # band stripes
    for b in range(5):
        y = cy - r * 0.6 + b * r * 0.3
        d.arc([cx - r, cy - r * 0.92, cx + r, cy + r * 0.92],
              start=200 + b * 8, end=340 - b * 8,
              fill=(255, 200, 230, 60), width=3)
    if ring:
        d.ellipse([cx - r * 1.7, cy - r * 0.28, cx + r * 1.7, cy + r * 0.28],
                  outline=(255, 190, 220, 170), width=4)
        d.ellipse([cx - r * 1.45, cy - r * 0.20, cx + r * 1.45, cy + r * 0.20],
                  outline=(180, 230, 255, 120), width=2)
    return img


# ------------------------------------------------------------------- shots
# Palette stops: deep space -> violet -> magenta -> cyan highlights
PAL_NIGHT = [(0.0, (6, 4, 20)), (0.35, (26, 10, 58)), (0.6, (72, 22, 96)),
             (0.8, (150, 48, 120)), (1.0, (255, 150, 200))]
PAL_DUSK = [(0.0, (8, 5, 26)), (0.4, (40, 16, 74)), (0.65, (110, 40, 110)),
            (0.85, (220, 90, 140)), (1.0, (255, 190, 150))]
PAL_DEEP = [(0.0, (3, 3, 14)), (0.4, (14, 8, 44)), (0.7, (48, 18, 88)),
            (0.9, (120, 50, 130)), (1.0, (200, 120, 190))]

# Precomputed static layers per shot
NEB1 = nebula(11, PAL_NIGHT)
NEB2 = nebula(23, PAL_DUSK, brightness=0.85)
NEB3 = nebula(37, PAL_DEEP)
NEB4 = nebula(51, PAL_NIGHT, brightness=0.9)
NEB5 = nebula(67, PAL_DUSK)
NEB6 = nebula(83, PAL_DEEP, brightness=0.8)
NEB7 = nebula(97, PAL_DUSK, brightness=0.9)
NEB8 = nebula(113, PAL_NIGHT, brightness=1.1)

STARS1 = star_layer(201, 260)
STARS2 = star_layer(202, 180)
STARS3 = star_layer(203, 300)
STARS4 = star_layer(204, 220)
STARS5 = star_layer(205, 240)
STARS6 = star_layer(206, 320)
STARS7 = star_layer(207, 260)
STARS8 = star_layer(208, 300)


def ridge(d, y0, amp=26, seed=5, col=(10, 7, 22)):
    """Jagged mountain ridge silhouette across the lower frame."""
    r = np.random.default_rng(seed)
    pts = [(0, H)]
    x = 0
    while x < W:
        pts.append((x, y0 + r.uniform(-amp, amp)))
        x += r.uniform(28, 70)
    pts.append((W, y0 + r.uniform(-amp, amp)))
    pts.append((W, H))
    d.polygon(pts, fill=col)


def frame_shot1(u, t):
    """Opening: traveller on a ridge under a huge nebula sky + ringed planet."""
    img = NEB1.copy()
    # slow push-in
    img = img.resize((int(W * 1.06), int(H * 1.06))).crop(
        (int(W * 0.03 * (1 - u)) + 8, int(H * 0.03 * (1 - u)) + 8,
         int(W * 0.03 * (1 - u)) + 8 + W, int(H * 0.03 * (1 - u)) + 8 + H))
    img = draw_stars(img, STARS1, t)
    img = planet(img, W * 0.76, H * 0.19, 96, (255, 170, 210), (90, 40, 120))
    arr = np.asarray(img, dtype=np.float32)
    # horizon glow
    g = glow_layer(lambda d: d.ellipse(
        [W * 0.1, H * 0.58, W * 0.9, H * 0.78], fill=(255, 90, 160)), blur=40)
    arr = screen(arr, g, 0.55)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    ridge(d, H * 0.78, amp=30, seed=5)
    ridge(d, H * 0.86, amp=18, seed=9, col=(6, 4, 14))
    sway = math.sin(t * 0.9)
    tip = draw_traveller(d, W * 0.5, H * 0.86, 340, sway=sway)
    arr = np.asarray(out, dtype=np.float32)
    arr = add(arr, orb_glow(tip[0], tip[1], 26, (120, 230, 255), t), 0.9)
    # staff orb core
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    d.ellipse([tip[0] - 7, tip[1] - 7, tip[0] + 7, tip[1] + 7],
              fill=(220, 250, 255, 255))
    return out


def frame_shot2(u, t):
    """Sigil ignition: traveller close, hand raised, rune circle igniting."""
    img = NEB2.copy()
    img = img.filter(ImageFilter.GaussianBlur(3))
    img = draw_stars(img, STARS2, t, alpha=0.8)
    arr = np.asarray(img, dtype=np.float32)
    # sigil glow grows in over the shot
    glow_a = min(1.0, u * 1.6)
    cx, cy, r = W * 0.52, H * 0.42, 150
    g = glow_layer(lambda d: draw_sigil(d, cx, cy, r, t * 0.25,
                                        (120, 230, 255), width=5), blur=16)
    arr = screen(arr, g, 0.9 * glow_a)
    g2 = glow_layer(lambda d: draw_sigil(d, cx, cy, r * 0.62, -t * 0.4,
                                         (255, 120, 210), width=4), blur=12)
    arr = screen(arr, g2, 0.8 * glow_a)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    # traveller large, seen from behind-left, hand raised toward sigil
    tip = draw_traveller(d, W * 0.34, H * 0.92, 360, sway=math.sin(t * 0.7),
                         arm_raise=0.0, staff=False)
    # raised arm toward the sigil
    d.line([W * 0.40, H * 0.52, W * 0.47, H * 0.44], fill=(8, 6, 18), width=16)
    d.line([W * 0.40, H * 0.52, W * 0.47, H * 0.44], fill=(120, 220, 255), width=3)
    # crisp sigil lines on top
    draw_sigil(d, cx, cy, r, t * 0.25, (170, 240, 255), width=3,
               alpha=int(255 * glow_a))
    draw_sigil(d, cx, cy, r * 0.62, -t * 0.4, (255, 150, 220), width=2,
               alpha=int(230 * glow_a))
    # rising sparks
    for k in range(26):
        rr = np.random.default_rng(300 + k)
        x = cx + rr.uniform(-r, r)
        y = cy + rr.uniform(-r * 0.4, r * 1.2) - (t * 30 + k * 7) % 260
        a = int(200 * (1 - ((t * 30 + k * 7) % 260) / 260))
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(200, 240, 255, max(0, a)))
    return out


def chrome_octa(cx, cy, R, t):
    """Rotating chrome octahedron: faceted diamond with gradient faces."""
    rot = math.sin(t * 0.5) * 0.35
    top = (cx, cy - R)
    bot = (cx, cy + R)
    left = (cx - R * 0.72, cy + R * rot * 0.4)
    right = (cx + R * 0.72, cy - R * rot * 0.4)
    mid_l = (cx - R * 0.30, cy)
    mid_r = (cx + R * 0.30, cy)
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(layer)
    # faces: upper-left silver, upper-right cyan, lower-left magenta, lower-right deep
    d.polygon([top, mid_l, left], fill=(235, 240, 250))
    d.polygon([top, right, mid_r], fill=(120, 220, 255))
    d.polygon([top, mid_l, mid_r], fill=(200, 210, 235))
    d.polygon([bot, mid_l, left], fill=(255, 110, 190))
    d.polygon([bot, right, mid_r], fill=(90, 60, 160))
    d.polygon([bot, mid_l, mid_r], fill=(160, 90, 200))
    # facet sheen: diagonal bright band sweeping across, clipped to the
    # octahedron silhouette so it never spills outside the shape
    band = Image.new("RGB", (W, H), (0, 0, 0))
    ds = ImageDraw.Draw(band)
    sheen_x = cx - R + ((t * 60) % (2 * R))
    ds.polygon([(sheen_x - 26, cy - R * 0.9), (sheen_x + 26, cy - R * 0.9),
                (sheen_x + 10, cy + R * 0.9), (sheen_x - 42, cy + R * 0.9)],
               fill=(255, 255, 255))
    mask = Image.new("L", (W, H), 0)
    dm = ImageDraw.Draw(mask)
    for poly in ([top, mid_l, left], [top, right, mid_r], [top, mid_l, mid_r],
                 [bot, mid_l, left], [bot, right, mid_r], [bot, mid_l, mid_r]):
        dm.polygon(poly, fill=255)
    band = Image.composite(band, Image.new("RGB", (W, H), (0, 0, 0)), mask)
    layer = Image.fromarray(np.maximum(np.asarray(layer, dtype=np.uint8),
                                       np.asarray(band, dtype=np.uint8)))
    # neon edges
    d = ImageDraw.Draw(layer)
    for poly in ([top, mid_l, left], [top, right, mid_r], [bot, mid_l, left],
                 [bot, right, mid_r]):
        d.line(poly + [poly[0]], fill=(255, 255, 255), width=2)
    return layer


def frame_shot3(u, t):
    """Chrome geometry: a huge rotating octahedron, orbiting neon rings."""
    img = NEB3.copy()
    img = draw_stars(img, STARS3, t)
    arr = np.asarray(img, dtype=np.float32)
    cx, cy, R = W * 0.5, H * 0.44, 165 + 14 * math.sin(t * 0.8)
    oct_layer = chrome_octa(cx, cy, R, t)
    # soft glow behind the octahedron
    g = glow_layer(lambda d: d.ellipse(
        [cx - R * 0.9, cy - R * 0.9, cx + R * 0.9, cy + R * 0.9],
        fill=(90, 180, 255)), blur=40)
    arr = screen(arr, g, 0.5)
    arr = screen(arr, np.asarray(oct_layer, dtype=np.float32), 0.95)
    # orbiting rings
    for k, (rr, tilt, col) in enumerate(
            [(R * 1.55, 0.35, (255, 120, 210)), (R * 1.85, -0.3, (120, 230, 255))]):
        a0 = t * (0.5 if k == 0 else -0.35) + k * 2
        d2 = ImageDraw.Draw(Image.new("RGB", (W, H)))
        g2 = glow_layer(lambda d, rr=rr, tilt=tilt, col=col, a0=a0: d.ellipse(
            [cx - rr, cy - rr * abs(tilt), cx + rr, cy + rr * abs(tilt)],
            outline=col, width=4), blur=6)
        arr = screen(arr, g2, 0.8)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    # crisp orbit rings on top of the glow
    for k, (rr, tilt, col) in enumerate(
            [(R * 1.55, 0.35, (255, 150, 220)), (R * 1.85, -0.3, (150, 235, 255))]):
        d.ellipse([cx - rr, cy - rr * abs(tilt), cx + rr, cy + rr * abs(tilt)],
                  outline=col + (255,), width=2)
    a = t * 0.6
    ox, oy = cx + R * 1.55 * math.cos(a), cy + R * 0.35 * 1.55 * math.sin(a)
    d.polygon([(ox, oy - 14), (ox + 10, oy), (ox, oy + 14), (ox - 10, oy)],
              fill=(230, 240, 255))
    d.polygon([(ox, oy - 14), (ox + 10, oy), (ox, oy + 14), (ox - 10, oy)],
              outline=(120, 220, 255), width=2)
    # floor reflection shimmer
    for k in range(6):
        yy = H * 0.80 + k * 14
        d.line([W * 0.2, yy, W * 0.8, yy],
               fill=(120, 200, 255, 40 - k * 5), width=2)
    return out


def frame_shot4(u, t):
    """Star gate: concentric portal rings, traveller walking toward it."""
    img = NEB4.copy()
    img = draw_stars(img, STARS4, t)
    arr = np.asarray(img, dtype=np.float32)
    cx, cy = W * 0.5, H * 0.42
    # swirling portal core, masked to a circle with radial falloff
    core = smooth_field(401, 120, 120)
    core_img = Image.fromarray((core * 255).astype(np.uint8)).resize(
        (int(W * 0.62), int(W * 0.62)), Image.BICUBIC)
    core_arr = np.asarray(core_img, dtype=np.float32)
    shift = int((t * 8) % core_arr.shape[0])
    core_arr = np.roll(core_arr, shift, axis=0)
    n = core_arr.shape[0]
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    rr = np.sqrt((xx - n / 2) ** 2 + (yy - n / 2) ** 2) / (n / 2)
    fall = np.clip(1.0 - rr ** 2, 0, 1) ** 1.2
    tint = np.zeros((n, n, 3), dtype=np.float32)
    tint[..., 0] = core_arr * fall * 1.0
    tint[..., 1] = core_arr * fall * 0.45
    tint[..., 2] = core_arr * fall * 0.95
    # spiral arms + dark vortex centre so the gate reads as swirling
    arms = Image.new("RGB", (n, n), (0, 0, 0))
    da = ImageDraw.Draw(arms)
    for k in range(3):
        a0 = k * 2 * math.pi / 3 + t * 0.25
        pts = []
        for s in np.linspace(0.12, 0.95, 40):
            a = a0 + s * 3.2
            r_ = s * n * 0.5
            pts.append((n / 2 + r_ * math.cos(a), n / 2 + r_ * math.sin(a)))
        da.line(pts, fill=(255, 190, 235), width=7)
    arms = arms.filter(ImageFilter.GaussianBlur(6))
    tint = np.clip(tint + np.asarray(arms, dtype=np.float32) * fall[..., None]
                   * 0.55, 0, 255)
    # dark pupil at the centre
    tint *= (0.25 + 0.75 * np.clip(rr * 2.2, 0, 1))[..., None]
    x0, y0 = int(cx - W * 0.31), int(cy - W * 0.31)
    region = arr[y0:y0 + n, x0:x0 + n]
    arr[y0:y0 + n, x0:x0 + n] = screen(region, tint * 0.95, 1.0)
    # portal rings: glow + crisp outlines drawn on top
    for rr_, col, wd in [(W * 0.33, (140, 230, 255), 6),
                         (W * 0.27, (255, 130, 210), 4),
                         (W * 0.40, (200, 160, 255), 3)]:
        g = glow_layer(lambda d, rr_=rr_, col=col, wd=wd: d.ellipse(
            [cx - rr_, cy - rr_, cx + rr_, cy + rr_], outline=col, width=wd),
            blur=10)
        arr = screen(arr, g, 0.9)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    for rr_, col, wd in [(W * 0.33, (170, 240, 255), 3),
                         (W * 0.27, (255, 160, 220), 2)]:
        d.ellipse([cx - rr_, cy - rr_, cx + rr_, cy + rr_],
                  outline=col + (255,), width=wd)
    # light beams from the gate
    g = glow_layer(lambda d: d.polygon(
        [(cx - 26, cy), (cx + 26, cy), (W * 0.72, H), (W * 0.28, H)],
        fill=(150, 200, 255)), blur=30)
    arr = np.asarray(out, dtype=np.float32)
    arr = screen(arr, g, 0.35)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    ridge(d, H * 0.88, amp=16, seed=21, col=(8, 5, 18))
    # traveller walks toward the gate, growing slightly
    tx = W * 0.5 + math.sin(t * 0.5) * 6
    draw_traveller(d, tx, H * 0.90, 150 + u * 26, sway=math.sin(t * 1.4))
    return out


def crystal(d, cx, cy, w, h, tilt, col_hi, col_lo, glow_col):
    """One faceted crystal shard."""
    pts = [(cx - w * tilt, cy - h), (cx + w * 0.5, cy - h * 0.25),
           (cx + w * 0.35, cy + h * 0.6), (cx - w * 0.35, cy + h * 0.6),
           (cx - w * 0.55, cy - h * 0.2)]
    d.polygon(pts, fill=col_lo)
    d.polygon([(cx - w * tilt, cy - h), (cx + w * 0.5, cy - h * 0.25),
               (cx, cy + h * 0.55)], fill=col_hi)
    d.line(pts + [pts[0]], fill=(255, 255, 255), width=2)
    d.line([(cx - w * tilt, cy - h), (cx, cy + h * 0.55)],
           fill=(255, 255, 255), width=1)


def frame_shot5(u, t):
    """Crystal garden: floating pink/cyan shards in a nebula dusk."""
    img = NEB5.copy()
    img = draw_stars(img, STARS5, t)
    arr = np.asarray(img, dtype=np.float32)
    shards = [
        (0.30, 0.34, 52, 150, 0.35, (255, 170, 220), (150, 40, 110)),
        (0.68, 0.28, 44, 120, -0.3, (170, 240, 255), (40, 90, 160)),
        (0.50, 0.58, 66, 190, 0.15, (255, 200, 240), (170, 60, 140)),
        (0.16, 0.62, 34, 100, -0.5, (190, 220, 255), (60, 70, 150)),
        (0.85, 0.66, 38, 110, 0.45, (255, 150, 200), (140, 50, 120)),
    ]
    for (fx, fy, w, h, tilt, hi, lo) in shards:
        bob = math.sin(t * 0.8 + fx * 9) * 8
        g = glow_layer(lambda d, fx=fx, fy=fy, w=w, h=h, tilt=tilt, hi=hi: crystal(
            d, W * fx, H * fy + bob, w, h, tilt, hi, hi, hi), blur=14)
        arr = screen(arr, g, 0.45)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    for (fx, fy, w, h, tilt, hi, lo) in shards:
        bob = math.sin(t * 0.8 + fx * 9) * 8
        crystal(d, W * fx, H * fy + bob, w, h, tilt, hi, lo, hi)
    # light rays between shards
    for k in range(4):
        x = W * (0.2 + k * 0.2)
        d.line([x, H * 0.15, x + 30, H * 0.9],
               fill=(255, 180, 230, 26), width=6)
    return out


def frame_shot6(u, t):
    """Warp dive: star streaks and sigils rushing past the camera."""
    img = NEB6.copy()
    img = img.filter(ImageFilter.GaussianBlur(2))
    arr = np.asarray(img, dtype=np.float32)
    cx, cy = W * 0.5, H * 0.46
    # radial streaks
    streak = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(streak)
    r = np.random.default_rng(777)
    for k in range(90):
        a = r.uniform(0, 2 * math.pi)
        r0 = r.uniform(20, 120)
        r1 = r0 + r.uniform(30, 130) * (0.6 + u)
        col = (int(r.uniform(150, 255)), int(r.uniform(180, 255)), 255)
        x0, y0 = cx + r0 * math.cos(a), cy + r0 * math.sin(a) * 1.7
        x1, y1 = cx + r1 * math.cos(a), cy + r1 * math.sin(a) * 1.7
        d.line([x0, y0, x1, y1], fill=col, width=2)
    arr = screen(arr, np.asarray(streak, dtype=np.float32), 0.9)
    # sigils rushing past: scale grows with u, crisp outlines on top
    for k, s0 in enumerate([0.25, 0.55, 0.85]):
        s = (s0 + u * 0.9) % 1.0
        rr = 40 + s * 320
        alpha = int(255 * (1 - s) * 0.9)
        g = glow_layer(lambda d, rr=rr: draw_sigil(
            d, cx, cy, rr, t * 0.3 + k, (150, 220, 255), width=4), blur=8)
        arr = screen(arr, g, alpha / 255.0)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    for k, s0 in enumerate([0.25, 0.55, 0.85]):
        s = (s0 + u * 0.9) % 1.0
        rr = 40 + s * 320
        alpha = int(200 * (1 - s))
        if alpha > 20:
            draw_sigil(d, cx, cy, rr, t * 0.3 + k, (190, 235, 255),
                       width=2, alpha=alpha)
    # small bright centre flash
    d.ellipse([cx - 13, cy - 13, cx + 13, cy + 13], fill=(255, 255, 255, 220))
    return out


def frame_shot7(u, t):
    """Chrome skyline: floating geometric towers under a dusk nebula."""
    img = NEB7.copy()
    img = draw_stars(img, STARS7, t)
    arr = np.asarray(img, dtype=np.float32)
    g = glow_layer(lambda d: d.ellipse(
        [W * 0.15, H * 0.60, W * 0.85, H * 0.80], fill=(255, 120, 170)),
        blur=50)
    arr = screen(arr, g, 0.5)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    # floating towers: pyramids + slabs with neon edges
    towers = [
        (0.18, 0.62, 90, 300, (200, 210, 235)),
        (0.38, 0.55, 70, 380, (150, 220, 255)),
        (0.58, 0.60, 100, 330, (255, 170, 220)),
        (0.78, 0.57, 76, 360, (190, 200, 240)),
    ]
    for (fx, fy, w, h, col) in towers:
        x, y = W * fx, H * fy
        bob = math.sin(t * 0.6 + fx * 8) * 5
        d.polygon([(x - w, y + h * 0.5 + bob), (x + w, y + h * 0.5 + bob),
                   (x + w * 0.4, y - h * 0.5 + bob),
                   (x - w * 0.4, y - h * 0.5 + bob)], fill=(16, 12, 34))
        d.polygon([(x, y - h * 0.5 + bob), (x + w, y + h * 0.5 + bob),
                   (x - w, y + h * 0.5 + bob)], fill=col)
        d.line([(x, y - h * 0.5 + bob), (x + w, y + h * 0.5 + bob)],
               fill=(255, 255, 255), width=2)
        d.line([(x, y - h * 0.5 + bob), (x - w, y + h * 0.5 + bob)],
               fill=(255, 255, 255), width=2)
        # glowing windows
        for k in range(5):
            wy = y - h * 0.3 + k * h * 0.16 + bob
            d.ellipse([x - 4, wy - 3, x + 4, wy + 3],
                      fill=(255, 220, 150, 220))
    # reflective floor: translucent dark wash + shimmer lines, no solid bar
    floor = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    df = ImageDraw.Draw(floor)
    df.rectangle([0, H * 0.86, W, H], fill=(14, 8, 30, 110))
    out = Image.alpha_composite(out.convert("RGBA"), floor).convert("RGB")
    d = ImageDraw.Draw(out, "RGBA")
    for k in range(8):
        yy = H * 0.88 + k * 12
        d.line([W * 0.1, yy, W * 0.9, yy], fill=(140, 200, 255, 60 - k * 6),
               width=2)
    # tiny traveller silhouette on a tower ledge, looking out
    draw_traveller(d, W * 0.58, H * 0.62, 90, sway=math.sin(t * 0.8),
                   staff=False)
    return out


def frame_shot8(u, t):
    """Finale: the traveller returns, arms raised, giant sigil in the sky."""
    img = NEB8.copy()
    img = draw_stars(img, STARS8, t)
    arr = np.asarray(img, dtype=np.float32)
    cx, cy, r = W * 0.5, H * 0.34, 190
    bright = 0.7 + 0.3 * u
    g = glow_layer(lambda d: draw_sigil(d, cx, cy, r, t * 0.2,
                                        (150, 230, 255), width=6), blur=18)
    arr = screen(arr, g, 0.95 * bright)
    g2 = glow_layer(lambda d: draw_sigil(d, cx, cy, r * 0.66, -t * 0.35,
                                         (255, 130, 210), width=5), blur=14)
    arr = screen(arr, g2, 0.9 * bright)
    # god rays from the sigil
    g3 = glow_layer(lambda d: d.polygon(
        [(cx - 30, cy + r * 0.5), (cx + 30, cy + r * 0.5),
         (W * 0.9, H), (W * 0.1, H)], fill=(180, 210, 255)), blur=34)
    arr = screen(arr, g3, 0.4 * bright)
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    draw_sigil(d, cx, cy, r, t * 0.2, (190, 245, 255), width=3)
    draw_sigil(d, cx, cy, r * 0.66, -t * 0.35, (255, 170, 225), width=2)
    ridge(d, H * 0.82, amp=24, seed=31)
    ridge(d, H * 0.90, amp=14, seed=33, col=(6, 4, 14))
    # traveller, arms raised in triumph
    raise_ = min(1.0, u * 1.4)
    tip = draw_traveller(d, W * 0.5, H * 0.90, 280, sway=math.sin(t * 0.8),
                         arm_raise=raise_, staff=True)
    arr = np.asarray(out, dtype=np.float32)
    arr = add(arr, orb_glow(tip[0], tip[1], 30, (140, 235, 255), t), 1.0)
    # rising light motes
    out = Image.fromarray(clamp(arr))
    d = ImageDraw.Draw(out, "RGBA")
    for k in range(30):
        rr = np.random.default_rng(900 + k)
        x = W * rr.uniform(0.1, 0.9)
        y = H * 0.85 - ((t * 26 + k * 11) % (H * 0.6))
        a = int(180 * (1 - y / H))
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(200, 240, 255, max(0, a)))
    d.ellipse([tip[0] - 7, tip[1] - 7, tip[0] + 7, tip[1] + 7],
              fill=(225, 250, 255, 255))
    return out


SHOTS = [frame_shot1, frame_shot2, frame_shot3, frame_shot4,
         frame_shot5, frame_shot6, frame_shot7, frame_shot8]
SHOT_LEN = DUR / len(SHOTS)


# ------------------------------------------------------------------- audio
def midi_to_freq(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def synth_audio(path, dur=DUR, sr=44100):
    """Original synth-pad soundtrack: slow chords, tremolo + shimmer."""
    # Cmaj9 -> Am9 -> Fmaj9 -> G (each ~11.25s), MIDI note numbers
    chords = [
        [48, 55, 59, 62, 64],   # C2 G2 B3 D4 E4  (Cmaj9)
        [45, 52, 57, 60, 64],   # A2 E3 A3 C4 E4  (Am9)
        [41, 48, 53, 57, 60],   # F2 C3 F3 A3 C4  (Fmaj9)
        [43, 50, 55, 59, 62],   # G2 D3 G3 B3 D4  (G)
    ]
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / sr
    sig = np.zeros(n, dtype=np.float32)
    seg = dur / len(chords)
    for ci, notes in enumerate(chords):
        start = int(ci * seg * sr)
        end = int(min((ci + 1) * seg, dur) * sr)
        tt = t[start:end] - ci * seg
        env = np.ones(end - start, dtype=np.float32)
        # slow attack + release, crossfade-ish
        atk = int(1.8 * sr)
        rel = int(2.2 * sr)
        env[:atk] = np.linspace(0, 1, atk) ** 2
        env[-rel:] = np.linspace(1, 0, rel) ** 2
        pad = np.zeros(end - start, dtype=np.float32)
        for m in notes:
            f = midi_to_freq(m)
            pad += np.sin(2 * np.pi * f * tt) * 0.5
            pad += np.sin(2 * np.pi * f * 2 * tt) * 0.16
            pad += np.sin(2 * np.pi * f * 0.5 * tt) * 0.28
        # gentle tremolo
        trem = 0.82 + 0.18 * np.sin(2 * np.pi * 0.22 * tt + ci)
        # shimmer: high octave sine with slow vibrato
        shim = np.sin(2 * np.pi * midi_to_freq(notes[-1] + 24) *
                      (tt + 0.002 * np.sin(2 * np.pi * 0.11 * tt))) * 0.05
        sig[start:end] += (pad * trem + shim) * env
    # soft airy noise bed (filtered-ish by averaging)
    noise = rng.standard_normal(n).astype(np.float32)
    kernel = np.ones(64, dtype=np.float32) / 64.0
    noise = np.convolve(noise, kernel, mode="same") * 0.05
    sig += noise * np.linspace(0.4, 1.0, n)
    # fade the whole track out at the end
    sig *= np.concatenate([np.ones(n - int(2 * sr)),
                           np.linspace(1, 0, int(2 * sr))])
    sig /= np.max(np.abs(sig)) * 1.05
    pcm = (sig * 32767).astype(np.int16)
    stereo = np.stack([pcm, pcm], axis=1)
    import wave
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())
    return path


# ------------------------------------------------------------------- render
def render():
    synth_audio(AUD)
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
        "-r", str(FPS), "-i", "-",
        "-i", AUD,
        "-vf", "scale=1080:1920:flags=lanczos",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
        "-preset", "medium",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", "-movflags", "+faststart", OUT,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(NFRAMES):
            t = i / FPS
            shot = min(int(t / SHOT_LEN), len(SHOTS) - 1)
            u = (t - shot * SHOT_LEN) / SHOT_LEN
            frame = SHOTS[shot](u, t)
            proc.stdin.write(np.asarray(frame, dtype=np.uint8).tobytes())
            if i % 120 == 0:
                print(f"frame {i}/{NFRAMES} shot {shot + 1}", flush=True)
    finally:
        proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise SystemExit(f"ffmpeg failed with code {rc}")
    print("wrote", OUT)


if __name__ == "__main__":
    render()

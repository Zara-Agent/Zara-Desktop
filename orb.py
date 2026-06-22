"""orb.py — a rotating 3D particle-sphere orb (Cairo), matching the mareen repo.

400 crisp single-colour dots sit on a sphere surface; each frame they are
perspective-projected and depth-faded (front bright, back dim), and the sphere
rotates. No fuzzy halos, no white cores — just distinct glowing dots on a dark
backdrop, exactly like mareen's canvas orb.

Palette (mareen): amber/gold idle, bright yellow listening, light blue speaking.
State also drives spin speed, a gentle pulse, and (on talking) a level-reactive
vibration so the sphere visibly "speaks".

Render entrypoint: ``draw(cr, size, t, state, level)``
  cr    : cairo context (origin top-left, device pixels)
  size  : square edge length in px
  t     : monotonic seconds (animation clock)
  state : "idle" | "listening" | "talking"
  level : 0..1 audio/intensity level
"""
from __future__ import annotations

import math
import random

import cairo

# mareen state colours (r,g,b in 0..1):
#   idle      #FFB347 amber/gold
#   listening #FFDE03 bright yellow
#   talking   #03A9F4 light blue
_COLORS = {
    "idle":      (1.00, 0.702, 0.278),
    "listening": (1.00, 0.871, 0.012),
    "talking":   (0.012, 0.663, 0.957),
}

_N_PARTICLES = 400
_BASE_R = 0.30        # sphere radius as a fraction of `size`
_PERSP_K = 2.5        # perspective depth = radius * this (matches mareen 300/120)


class _Particle:
    __slots__ = ("theta", "phi", "size")

    def __init__(self) -> None:
        # Uniform-on-sphere sampling: phi = acos(2u-1) avoids pole clustering.
        self.theta = random.random() * math.tau
        self.phi = math.acos(random.random() * 2 - 1)
        self.size = random.random() * 2 + 1   # base dot radius (px, pre-scale)


# Built once; rotation is derived from `t` so this stays render-stateless.
_PARTICLES: list[_Particle] = [_Particle() for _ in range(_N_PARTICLES)]


def _state_params(state: str, t: float, level: float):
    """(spin, pulse, vibration) for the given state. Vibration is kept at 0 —
    per-frame random jitter scattered the dots all over the window ("roaming");
    we convey state with colour + spin + a gentle coherent pulse instead."""
    if state == "listening":
        return 0.95, 0.03 * math.sin(t * 5.0), 0.0   # alert: faster spin
    if state == "talking":
        return 0.60, 0.05 * math.sin(t * 3.0), 0.0   # gentle "speaking" pulse
    return 0.30, 0.02 * math.sin(t * 1.3), 0.0       # idle: faint breathing


def draw(cr, size: float, t: float, state: str = "idle", level: float = 0.0) -> None:
    cx = cy = size / 2.0
    r, g, b = _COLORS.get(state, _COLORS["idle"])
    spin, pulse, vib = _state_params(state, t, level)

    radius = size * _BASE_R * (1.0 + pulse)
    persp = radius * _PERSP_K
    ry = t * spin                 # rotation about Y
    rx = t * spin * 0.5           # gentle tumble about X
    cos_ry, sin_ry = math.cos(ry), math.sin(ry)
    cos_rx, sin_rx = math.cos(rx), math.sin(rx)
    vibration = vib * size
    # mareen's dots are 1-3px on a 400px canvas → keep that proportion so they
    # stay distinct (not merged into a solid disc) at any window size.
    dot_scale = size / 360.0

    cr.set_operator(cairo.OPERATOR_OVER)  # composite over the cleared surface

    # ── faint ambient halo for floating-window presence (very subtle) ──────
    bg = cairo_radial(cr, cx, cy, radius * 0.4, cx, cy, radius * 1.6)
    bg.add_color_stop_rgba(0.0, r, g, b, 0.08)
    bg.add_color_stop_rgba(1.0, r, g, b, 0.0)
    cr.set_source(bg)
    cr.arc(cx, cy, radius * 1.6, 0, math.tau)
    cr.fill()

    # ── the particle sphere: crisp solid dots, depth-faded ─────────────────
    for p in _PARTICLES:
        sp, cp = math.sin(p.phi), math.cos(p.phi)
        x = radius * sp * math.cos(p.theta)
        y = radius * sp * math.sin(p.theta)
        z = radius * cp
        if vibration:
            x += (random.random() - 0.5) * vibration
            y += (random.random() - 0.5) * vibration
            z += (random.random() - 0.5) * vibration
        # rotate Y
        x, z = x * cos_ry - z * sin_ry, x * sin_ry + z * cos_ry
        # rotate X
        y, z = y * cos_rx - z * sin_rx, y * sin_rx + z * cos_rx
        # perspective project
        scale = persp / (persp + z)
        px = x * scale + cx
        py = y * scale + cy
        prad = p.size * dot_scale * scale
        depth = (z + radius) / (2 * radius)          # 0 (back) .. 1 (front)
        alpha = max(0.2, min(1.0, depth))
        cr.set_source_rgba(r, g, b, alpha)
        cr.arc(px, py, max(prad, 0.4), 0, math.tau)
        cr.fill()


def cairo_radial(cr, x0, y0, r0, x1, y1, r1):
    """Small import-free helper so callers don't need cairo directly."""
    import cairo
    return cairo.RadialGradient(x0, y0, r0, x1, y1, r1)

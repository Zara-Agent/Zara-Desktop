# `orb.py`

*122 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
orb.py — a rotating 3D particle-sphere orb (Cairo), matching the mareen repo.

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
```

## What it uses

Other code this file pulls in:

`__future__`, `cairo`, `math`, `random`

## Settings it defines

`_COLORS`, `_N_PARTICLES`, `_BASE_R`, `_PERSP_K`

## Things (classes) it defines

### `_Particle`

What it can do:

- `__init__(self)`

## Jobs (functions) it defines

- `_state_params(state: str, t: float, level: float)` — (spin, pulse, vibration) for the given state.
- `draw(cr, size: float, t: float, state: str='idle', level: float=0.0)`
- `cairo_radial(cr, x0, y0, r0, x1, y1, r1)` — Small import-free helper so callers don't need cairo directly.

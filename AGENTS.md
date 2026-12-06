# PythonASCIIVolcanoTerminal Repository Instructions

## Scope

PythonASCIIVolcanoTerminal is a single Python 3 script, `volcano.py`, that draws an erupting volcano at night in the terminal with 24-bit ANSI colour. It uses the standard library only and has no build step. Do not add third-party packages, a framework, a backend or analytics unless the project owner explicitly asks.

## Behavior contracts

- Standard library only. `termios` and `tty` are optional: without them (non-POSIX) the volcano plays without keyboard or mouse controls.
- The simulation (from `TAU` down to `emit_dynamic`) is a line-for-line port of the `SIM-START` ... `SIM-END` block in the three.js page (`ThreeJSASCIIVolcano/index.html`): same constants, same mulberry32 `Rng`, same `hash2` and `vnoise`, same step order, the same order of random draws and the same emitters, so the same seed gives the same bombs, lava, ash, steam and lightning in both. Keep the two in step.
- The view is `WORLD_H` = 60 units tall with y up from the bottom edge, and as wide as the terminal's shape allows; a terminal cell counts as twice as tall as it is wide. Everything in `layout(W)` stands at a fraction of the width, so a resize starts the night again.
- Activity: `calm`, `active` (default) or `paroxysm` (`ACT` = bombs per second, lava flow, plume size, lightning per second, falling ash, crater glow, seconds between bursts). Flow, plume and glow ease toward the new mode.
- Four lava channels run from the crater down the face of the cone; the first two reach the sea and make steam there. Bombs fly on arcs, cool, and land as glowing spots that fade over `SPOT_LIFE` = 9 s. A left click is `poke`: within `CRATER_HIT` = 6 units of the crater it erupts (`BURST_BOMBS` = 40 bombs, a brighter crater for 4 s); anywhere else it puts a lightning bolt in the plume near that spot. `E` erupts and `L` strikes at a random spot in the plume. Bursts and lightning also come on their own.
- Rendering ports the page's land shader (`land` for the fixed parts above the sea). Everything that never moves is computed once per terminal size in `Canvas`: each cell's base colour and its colour per unit of crater heat, its stars, whether the plume can reach it, the sea cells' fixed reflection terms, and the village lights, rocks and dead tree stamped into cells. Each frame adds the heat, the plume (three octaves of value noise moving upward, lit red from below), the stars it leaves uncovered, the lightning flash and the sea ripples with their reflections, then layers 0 (lava), 1 (bombs), 2 (static stamp), 3 (ash, embers and steam, blended by the share of the cell they cover) and 4 (additive glow; glows about a cell wide or smaller, such as lightning strokes, light the cell they are in).
- The glyph comes from the brightest channel over the 17-glyph ramp ` .,:-~=+*vxo%#&W@`, the same rule as the ASCII snowy night.
- `--at T` runs the night from 0 to T seconds in 1/30 s steps and prints one plain-text frame (no escape codes) plus the status line, sized to the terminal (`COLUMNS` and `LINES` win), and exits 0. `--activity` sets the start.
- The live view needs at least 40 × 16; below that it shows "Make the terminal at least 40x16." instead of drawing.
- On every exit (`Q`, `Esc`, Ctrl+C or an error) the terminal is restored: input mode, mouse reporting off, cursor shown, alternate screen left.
- Change the look only when the project owner asks, one part at a time.

## Verification

Byte-compile the script and print snapshots before committing:

```sh
python3 -m py_compile volcano.py
COLUMNS=100 LINES=34 python3 volcano.py --at 20                       # exit 0: 33 rows of 100 characters, then "volcano · active · N bombs in the air · lava flow 75% · N lightning strikes · next burst in N s ..."
COLUMNS=100 LINES=34 python3 volcano.py --activity paroxysm --at 14   # exit 0: "volcano · paroxysm · ..."
COLUMNS=30 LINES=10 python3 volcano.py --at 1                         # exit 0: "Make the terminal at least 40x16."
```

`py_compile` writes `__pycache__/`, which Git ignores. If the simulation changes, make the same change in the three.js page and compare the two: build `make_sim(aspect, seed, mode)` here and `makeSim(aspect, seed, mode)` there for each activity and a few aspects and seeds, step both at 1/30 s with a crater click, a click in the sky, an activity change, an eruption and a lightning strike on the way, and compare the bombs, spots, lava, ash, steam, bolts, the eased levels, the emitted points (static and moving) and the status text: the numbers must agree to about 1e-12 and the strings exactly.

A frame must render well under 100 ms at 160 × 48. The live view, colours, keys and mouse only show in a real terminal, so ask the owner to run `python3 volcano.py` and confirm. Do not use screenshots or recordings unless the project owner explicitly authorizes that exact action in the current request.

## Repository safety

- Use `SUDARSHANCHAUDHARI <sunny.sudarshan@gmail.com>` for Git operations.
- Stage files explicitly; do not use `git add .`.
- Never commit `.env*`, credentials, private keys, host-local state, or generated caches.
- This repository is **public**: the project owner approved public visibility on 2026-12-05. Everything committed here is world-readable, so never add anything that should not be.
- Do not add GitHub Actions workflows.

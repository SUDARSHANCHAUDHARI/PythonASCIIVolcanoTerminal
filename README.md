# PythonASCIIVolcanoTerminal

**Web version:** https://volcano.three.sudarshantechlabs.com

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3](https://img.shields.io/badge/python-3-blue) ![Terminal](https://img.shields.io/badge/platform-terminal-lightgrey)

> A volcano erupting at night, drawn in coloured ASCII letters right in your terminal. The crater throws glowing lava bombs, rivers of lava run down the cone into a dark sea, and lightning flickers inside a tall ash cloud lit red from below.

PythonASCIIVolcanoTerminal is the terminal version of the ASCII volcano. A volcano stands over a dark sea under a starry sky, its crater throwing lava bombs that cool as they fly and land as glowing spots. Four rivers of lava run down the flanks, two of them into the sea in clouds of steam, and an ash cloud lit red from below leans with the wind while ash and embers fall. Click the crater for an eruption, or click the sky for a lightning strike in the plume. It is a single Python file with no dependencies, for anyone who wants an eruption in a terminal window.

## Screenshots

![PythonASCIIVolcanoTerminal screenshot 1](screenshots/screenshot-1.jpg)
![PythonASCIIVolcanoTerminal screenshot 2](screenshots/screenshot-2.jpg)
![PythonASCIIVolcanoTerminal screenshot 3](screenshots/screenshot-3.jpg)
![PythonASCIIVolcanoTerminal screenshot 4](screenshots/screenshot-4.jpg)
![PythonASCIIVolcanoTerminal screenshot 5](screenshots/screenshot-5.jpg)

## Overview

`volcano.py` runs the same seeded simulation as the three.js twin, [ThreeJSASCIIVolcano](https://github.com/SUDARSHANCHAUDHARI/ThreeJSASCIIVolcano), ported line for line, so the bombs, the lava, the ash, the steam and every lightning bolt come out the same in both. It paints the scene with the same maths as the page's shader, one character per terminal cell, in 24-bit colour. The scene does not scroll, so everything that never moves is worked out once per terminal size; each frame only adds the crater glow, the ash cloud, the lightning flash, the sea ripples and the moving things.

## Features

- **Activity** in three modes: calm, active (the default) and paroxysm, from a slow lava flow and a small plume to a fountain of bombs, full lava rivers, a towering plume and frequent lightning. The flow, plume and glow ease into the new mode.
- **Lava bombs** leave the crater on arcs, cool from yellow-white to dark red as they fly, and land on the cone as glowing spots that fade.
- **Lava rivers**: four channels run down the cone, the lava darkening as it cools; two reach the sea and send up steam.
- **Eruptions**: click the crater or press `E` for forty bombs at once and a flaring crater. Bursts also come on their own, every few seconds in a paroxysm and every half minute when calm.
- **The ash cloud** rises and leans downwind, lit red from below, with ash and glowing embers falling out of it.
- **Lightning**: click anywhere off the crater, or press `L`, for a jagged bolt with branches in the plume that flashes the cloud and the sea. Bolts also come on their own.
- A dark sea that mirrors the glow, far hills, stars dimmed by the plume, village lights along the shore, and rocky outcrops with a dead tree in the foreground.
- A status line such as `volcano · active · 75 bombs in the air · lava flow 75% · 7 lightning strikes · next burst in 20 s`.
- Follows the terminal size and starts the night again on resize, down to a 40 × 16 minimum.
- A snapshot mode (`--at`) that prints one plain-text frame and exits, with the size settable through `COLUMNS` and `LINES`.

## Usage

```sh
git clone https://github.com/SUDARSHANCHAUDHARI/PythonASCIIVolcanoTerminal.git
cd PythonASCIIVolcanoTerminal
python3 volcano.py
```

The volcano fills the terminal and follows it when you resize the window. Shrink the terminal font (`Cmd -`) for a more detailed scene. Quit with `Q`, `Esc` or `Ctrl-C`; the terminal is restored on the way out.

## Keys

- Mouse click: on the crater for an eruption, anywhere else for lightning
- `A` calm / active / paroxysm
- `E` erupt
- `L` lightning
- `Space` pause and resume
- `R` restart the night
- `Q` or `Esc` quit

## Options

- `--activity {calm,active,paroxysm}`: the starting activity (default `active`).
- `--at T` prints one plain-text frame (no colour codes) at `T` seconds and exits. Handy for a quick look or a test:

  ```sh
  python3 volcano.py --at 20
  python3 volcano.py --activity paroxysm --at 14
  ```

- The frame size follows the terminal. Set `COLUMNS` and `LINES` to pick a size, for example `COLUMNS=100 LINES=34 python3 volcano.py --at 20`. The smallest size is 40 × 16.

## Requirements

- Python 3, standard library only. Nothing to install.
- A terminal with truecolor (24-bit) support, such as iTerm2, Kitty, WezTerm or Windows Terminal.
- The keys and the mouse need a POSIX terminal (macOS or Linux). Elsewhere the volcano plays without controls.

## How It Works

- **Simulation.** `make_sim`, `step_sim` and `poke` are a line-for-line port of the three.js page's simulation: the same mulberry32 generator, integer hash and value noise, the same constants, the same order of steps and random draws, and the same drawing code. The view is 60 units tall and every part of the scene stands at a fraction of its width; a terminal cell is treated as twice as tall as it is wide.
- **Static cells.** For each terminal size, `Canvas` works out once what the page's shader paints in every cell that never changes: the sky, stars, far hills and cone, how much each cell takes from the crater's glow, where the ash cloud can reach, and the sea's fixed reflection terms. The village lights, rocks and dead tree are stamped into their cells once too.
- **Each frame.** `render()` adds the crater glow at its current heat, the ash cloud (three octaves of value noise moving upward, lit red from below), the stars it leaves uncovered, the lightning flash and the sea ripples with their reflections; then draws the lava, the bombs, the static stamp, the ash, embers and steam (blended by how much of the cell they cover) and the additive glow, where a stroke a cell wide or thinner lights the cell it is in. Each cell's letter is picked by its brightest channel from ` .,:-~=+*vxo%#&W@`. At 160 × 48 a frame takes about 15 ms.
- **Timings.** The first burst comes after 4 to 8 seconds, then every 5 to 9 seconds in a paroxysm, 12 to 22 when active and 26 to 40 when calm. Landed spots fade over 9 seconds and a lightning bolt over a third of a second.

## Tech Stack

- **Language**: Python 3, standard library only — no `pip install`, no `requirements.txt`
- **Rendering**: 24-bit ANSI escape codes, one character per terminal cell, chosen by brightness from ` .,:-~=+*vxo%#&W@`
- **Input**: `termios` and `tty` for cbreak-mode keys and SGR mouse reports, both optional — without them (Windows) the volcano plays without controls
- **Maths**: hash, value noise, cone and plume shading and drawing ported from the three.js twin's simulation and shader
- **Build**: none

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)

<p align="center">
  <a href="README.md">简体中文</a> &nbsp;·&nbsp; <strong>English</strong>
</p>

# ClawPCB

![Hardware CLAW · Two-layer routing on the LQ14F-B10 competition board](docs/assets/hardware-claw.png)

<p align="center">
  <b>Design PCBs with AI agents. See what changed and why.</b>
</p>
<p align="center">
  <a href="claw6/START.md"><b>PCB design</b></a> &nbsp; / &nbsp;
  <a href="docs/pcb-gallery.en.md"><b>Board gallery</b></a> &nbsp; / &nbsp;
  <a href="FIRMWARE.md"><b>Firmware</b></a> &nbsp; / &nbsp;
  <a href="claw6/workflow/vision/DISPATCH.md"><b>Agent roles</b></a>
</p>

ClawPCB compares two ways to design a board. [Claw5](claw5/README.md) automates placement and routing. [Claw6](claw6/START.md) gives agents control of placement and individual routes, then checks the result with scripts and independent review.

On B10, the Claw5 router passed **28 of 28** checks with a fixed layout. When the workflow also chose component positions, it passed **15 of 28** despite connecting every net. That gap motivated the move to agent-led layout and routing.

[Experiment results](experiments/README.md) · [Shared dataset](datasets/README.md) · [Skill updates](claw6/workflow/fullopt2/global_skill.py)

## All 28 checks passed. Why change the board?

By revision R4, the LQ14F-B10 competition board had no unrouted connections, no design rule errors and a clean sweep of all 28 numerical checks. Then an independent reviewer followed the USB2 data pair from the connector to the chip.

The length check covered only the section from the series resistors to the chip. **Between the connector and the resistors, one trace switched layers twice while the other stayed on top.**

The designers rotated both resistors so the entire pair could run on the top layer. That freed up two vias for ground connections.

[![R5 routing view. Teal traces are on top, blue traces on the bottom, and pads and vias are gold. Open the board gallery.](docs/assets/b10-routing.png)](docs/pcb-gallery.en.md)

<p align="center"><sub>LQ14F-B10 · 100 × 60 mm · 2 layers · 125 components · 108 nets · Copper pours hidden</sub></p>

| Measurement | R4 · Before independent review | R5 · After revisions |
| :-- | --: | --: |
| Vias on just one USB2 trace before the series resistors | 2 | **0** |
| Copper path from C50’s ground pad to the main ground plane | 13.22 mm | **3.31 mm** |
| Longest gap in the camera clock’s ground reference | 15.21 mm | **8.44 mm** |
| Total trace length | 2,850.52 mm | 2,864.02 mm |

The changes added 13.50 mm of routing. Silkscreen overlaps remain, and relay isolation, assembly and hardware performance still need verification. **R5 is an experimental design and has no production approval.**

[Explore the crystal guard traces and compare the P096 layouts →](docs/pcb-gallery.en.md)

## Get started

| Goal | Resources |
| :-- | :-- |
| **Design a PCB with agents** | [Claw6 guide](claw6/START.md) · [Compare layouts](claw6/workflow/fullopt2/README.md) · [Review board regions](claw6/workflow/vision/README.md) |
| **Explore multi-agent collaboration** | [Roles and review checklist](claw6/workflow/vision/DISPATCH.md) · [Team selection code](claw6/workflow/vision/dispatch.py) |
| **Develop ESP32 firmware in VS Code** | [Setup and usage](FIRMWARE.md) · [Component catalog](configs/hardware_catalog.json) · [Codex plugin](docs/codex-plugin.md) |

The homepage and gallery are available in English and Simplified Chinese. The detailed guides are in Chinese.

### PCB design · Claw6

For simpler boards, **1 + 1** pairs one designer with an independent reviewer. When a board splits naturally into four regions, **1 + 4 + 1** assigns shared routing to a lead designer while four agents work in parallel. A reviewer with a fresh context then examines a frozen copy of the design.

In a fresh clone, run the team selection test with Python 3.11 or later. It requires no benchmark data or EDA tools.

~~~powershell
python -B claw6/workflow/vision/test_dispatch.py
~~~

### Firmware · Hardware-CLAW 2

Describe your project in VS Code. Confirm the hardware list first and the wiring second. The agent then generates and compiles the firmware. After setup, press <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>P</kbd> and run **Hardware-CLAW 2: 打开 Agent 页面** (Open Agent Page). The official Wokwi extension launches the simulation so you can check the display and behavior yourself.

[Firmware guide](FIRMWARE.md) · [Project roadmap](docs/planning/Hardware_CLAW2_Roadmap.md) · [Developer docs](docs/README.md)

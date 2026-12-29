<p align="center">
  <a href="README.md">简体中文</a> &nbsp;·&nbsp; <strong>English</strong>
</p>

# ClawPCB · Claw6

**AI agents read the schematic, place components and route the board. An independent reviewer then checks the entire design.**

[#嘉立创EDA AI生态热身赛](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

[Claw6 workflow](claw6/START.md) · [Board gallery](docs/pcb-gallery.en.md) · [Experiments](experiments/README.md) · [Dataset](datasets/README.md)

**[Download Claw6 Designer v1 (ZIP)](https://github.com/404-RlO/ClawPCB/raw/refs/heads/main/claw6/editions/Claw6-Designer-v1.zip)** · [Setup and source (Chinese)](claw6/editions/Designer/README.md)

**[Try Designer 1.1 RC1 (ZIP)](https://github.com/404-RlO/ClawPCB/raw/refs/heads/main/claw6/editions/Claw6-Designer-v1.1.0-rc.1.zip)** · [Candidate source](claw6/editions/v1.1.0-rc.1/Designer/README.md) · [Verification and release notes (Chinese)](claw6/START.md#designer-rc1)

Design two- or four-layer boards with Codex and KiCad 10 on Windows. Start with a schematic and an unrouted project with the footprints, nets and board outline in place. The standalone kit works on one project at a time, without a benchmark dataset or cross-project learning.

The 1.1 release candidate rejects image acknowledgements recorded before an image was offered and checks that the final review covers both board faces. Try it in a fresh working directory. Existing v1 projects can stay on v1.

[![Claw6 routing on the LQ14F-B10 R5. Teal shows the top layer, blue the bottom layer, and gold the pads and vias. Open the board gallery.](docs/assets/b10-routing.png)](docs/pcb-gallery.en.md)

<p align="center"><sub>Claw6 · LQ14F-B10 R5 &nbsp;|&nbsp; 100 × 60 mm &nbsp;|&nbsp; 2 layers &nbsp;|&nbsp; 125 components &nbsp;|&nbsp; 108 nets &nbsp;|&nbsp; Copper pours hidden</sub></p>

## All 28 checks passed. Why reroute the board?

B10 is a routing and review case study. It is excluded from the new schematic-first training count. The board above is revision R5. The previous revision had **zero unrouted connections and zero DRC errors** and passed all 28 numerical checks. But when the reviewer traced USB2 from the connector to the chip, they found a gap in the length check. It covered only the traces after the series resistors. Before the resistors, just one line of the differential pair changed layers.

The designers rotated both resistors to keep the pair on the top layer and put the two freed vias to work on ground connections. Total trace length increased by 13.50 mm.

| B10 measurement | R4 · Self-review | R5 · After independent review |
| :-- | --: | --: |
| Vias on one USB2 line before the resistors | 2 | **0** |
| Copper path from C50 ground pad to main ground | 13.22 mm | **3.31 mm** |
| Longest gap in reference ground under the camera clock | 15.21 mm | **8.44 mm** |

**R5 remains an experimental board.** Silkscreen overlaps remain open. Relay isolation, assembly and physical performance still need verification. [Inspect the crystal guards and copper layers →](docs/pcb-gallery.en.md)

## How Claw6 designs a board

The lead designer maps power, interfaces, critical nets and return paths from the schematic, then compares [alternative floorplans](claw6/workflow/fullopt2/README.md) before placing parts, routing traces and pouring copper. Tools record geometry, render views and take measurements. A separate reviewer examines a frozen design, its constraints and check results, then reviews the revisions.

### One designer or four parallel regions?

The [dispatch script](claw6/workflow/vision/dispatch.py) recommends a team when the design meets at least two thresholds of **100 components, 300 pads and 80 named nets with multiple pads**. Before routing, the lead checks whether four regions can work independently and records the decision.

| [Mode](claw6/workflow/vision/DISPATCH.md) | Design | Review |
| :-- | :-- | :-- |
| **1 + 1** | One agent owns the entire board when regions are tightly coupled. | One independent reviewer |
| **1 + 4 + 1** | The lead routes shared corridors and connections between regions. Four agents handle the regions in parallel. | One independent reviewer |

### Do local views save tokens?

Claw6 [compares two renders](claw6/workflow/vision/README.md) and shows changed regions with surrounding traces during revisions. Final review still covers the entire board. On P096, the regional approach returned more images but fewer pixels. Uncached input plus output dropped from 639,647 to 579,177 tokens **(9.45%)** and runtime increased by 6.8 minutes. Each approach completed one run. Including a cancelled attempt put the regional approach above baseline in tokens. [See the measurements](experiments/vision.csv)

### What carries over to the next batch?

The [Skill updater](claw6/workflow/fullopt2/global_skill.py) extracts recurring issues from frozen development records. Repeated clearance errors count once per board. A recurrence on another board with the same layer count can promote the lesson to an active reminder. Each new task gets at most two hints in 240 characters. Unused lessons decay and expire. [Update rules and validation scope](claw6/START.md#skill)

## Try the dispatcher

Run this synthetic check from the repository root with Python 3.11 or later. It requires no EDA software or private data and launches no design agents.

~~~sh
python -B claw6/workflow/vision/test_dispatch.py
~~~

[Offline checks and full-board prerequisites](claw6/START.md) · [Dataset splits](datasets/README.md)

## Baseline · Claw5

On B10, the [Claw5 autorouter](claw5/README.md) passed **28/28** checks with fixed placement and **15/28** after automatic placement. Claw6 R5 passed **28/28** with shorter traces but more bends than the fixed-placement baseline. Starting conditions and iteration counts varied, so this comparison is specific to B10. [Compare all four submissions](experiments/b10.csv)

## Contributors

- **[404-RlO](https://github.com/404-RlO)** leads project design, plans experiments and maintains ClawPCB.
- **GPT ([OpenAI Codex](https://github.com/codex))** contributes as an AI assistant to workflow development, PCB placement and routing, independent reviews and documentation.

## License

ClawPCB code, documentation and experimental material authored by 404-RlO are available under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). This custom source-available license permits modification, redistribution and commercial use, subject to its terms. It excludes Anthropic and the other parties defined in Section 2. Redistributions must retain the copyright notice, permission notice and Section 2 restrictions.

Upstream Claw5 code remains under its [original MIT license](claw5/LICENSE). Materials listed in [Claw5’s third-party notices](claw5/NOTICE) and other third-party content retain their respective terms.

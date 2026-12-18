<p align="center">
  <a href="pcb-gallery.md">简体中文</a> &nbsp;·&nbsp; <strong>English</strong>
</p>

# Board gallery

[Back to the English homepage](../README.en.md) · [Claw6 workflow](https://github.com/404-RlO/project_claw2/blob/codex/claw6-auto-pcb/claw6/START.md)

## 01　LQ14F-B10 · Two-layer routing

The cover and the view below use the actual R5 coordinates for components, pads, vias and traces. Teal shows the top layer, blue the bottom layer, and gold the pads and vias. Copper pours are hidden to make individual traces easier to follow. Open the full image to read the component labels.

[![Full routing view of both LQ14F-B10 layers](assets/b10-routing.png)](assets/b10-routing.png)

Start at the two USB connectors on the left. Moving right, look for the microcontroller, the camera connector along the bottom edge and the four relays on the right. After saving and reopening the native project, the team found no unrouted connections or design rule errors. CAM verification confirmed connectivity across all 108 nets.

For either USB2 plug orientation, the traces between the connector and the series resistors still differ in length by about 0.93 mm. End-to-end signal integrity remains unverified.

## 02　Two crystals · Ground planes and guard traces

[![R5 ground copper near X1 on the left and U12 on the right](assets/b10-clock.png)](assets/b10-clock.png)

The yellow traces on the left serve X1. The pink traces on the right serve U12. Dark teal shows the actual top-layer ground copper, and bright green marks routed ground traces. Follow the long traces above X1 toward the microcontroller and look for the gap in the guard along their outer edge.

All four crystal traces have a continuous ground reference on the bottom layer. A separate check is needed to see whether a guard trace runs alongside them on the top layer. Both team configurations now require the independent reviewer to inspect the crystal traces, openings in the guards and keepout areas on both layers.

[B10 crystal rules](https://github.com/404-RlO/project_claw2/blob/codex/claw6-auto-pcb/claw6/rules/LQ14F-B10.electrical.json) · [Review checklist](https://github.com/404-RlO/project_claw2/blob/codex/claw6-auto-pcb/claw6/workflow/vision/DISPATCH.md)

## 03　P096 · Two layouts from the same KiCad input

Two teams independently laid out the same board. Compare the position of the microcontroller relative to the pin header on the right, then follow the eight signals as they fan out from the chip.

<table>
<tr><th width="50%">Assembly previews</th><th width="50%">Top and bottom copper</th></tr>
<tr>
<td><a href="assets/p096-assembly.png"><img src="assets/p096-assembly.png" width="100%" alt="Two P096 assembly renders, front views above and back views below"></a></td>
<td><a href="assets/p096-copper.png"><img src="assets/p096-copper.png" width="100%" alt="Two P096 copper layouts, top layers above and bottom layers below"></a></td>
</tr>
</table>

The team reviewing selected regions received 223 images, compared with 117 in the original run. Total image size fell from 106 million pixels to 60 million. Uncached input plus output tokens dropped by about 9.45%, while the run took 6.8 minutes longer. Each team ran once, and the layouts and revision counts also differed.

The assembly previews are renders. The preview copy used a substitute model for U1 with the same outline but a different exposed pad. R21 may appear even though it is marked do not populate (DNP). The renders alone cannot verify assembly.

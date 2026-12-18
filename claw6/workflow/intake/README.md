# 新题输入检查

双层 K 开发集派生实验从此入口开始。必须明确记录原始题目、成功标准和所有被拦截的题目。只读取空白输入，禁止使用参考或 heldout。此入口在 blind06 锁定后添加，未追改本批工具。

从 claw6 根目录执行 `node workflow/intake/start.cjs --inspect 题目.json`。核验来源和输入哈希，检查 KiCad 走线、过孔和顶底铜层上的板级图形。报告不输出导线位置。安装孔、原生区和封装内部几何仍保留。板级铜图形未必是已布线，但需先核对来源，不能直接作为空白输入使用。含独立规则文件的板需保留原规则，目前需要单独复核。

正常开题用 `node workflow/intake/start.cjs 新批次名 题目.json 初始角.json`。检查通过才进入 [派发前检查流程](../preflight/README.md)。出现残余铜时返回 2，不建实验、不改输入。开发集诊断副本与正式盲测必须分开计数。

若有 board.kicad_dru，基础流程中的 KiCad 调用默认仅带 board.kicad_pro。在根目录执行 `node workflow/intake/check-rules.cjs runs/批次/work/板号R`，用原始 pro、dru 在独立 rule-check 目录双查候选，出错或缺报告一律不计通过。打开复查选择该目录中的 board.kicad_pro。与原报告一并查看，禁止将复查当成新首稿。

## 交稿前检查地铜

本入口为新任务安装的工具在生成 protocol.sha256 之前加入本区铺铜检查。仍执行原有的 `node ../../adapter/check.cjs 角色 check`、看图、`seal`。当计划允许 GND 或 Earth 依靠原铜区连通时，此检查从自己的模块、公共锚点、固定件和已封存的公共走线生成隔离板，使用 KiCad 重铺并导出 Gerber 与镀孔。检查所有分配给本区的地焊盘及交接点是否属于同一铜岛。找不到采样点或有多个岛时返回 split plane 并禁止正常封存，保留失败回执入口。复验回执时重新计算。

覆盖范围仅限当前分区。整板其他器件可能切开此处铜区，未分配给模块的安装孔仍需在整板复查。反过来，若刻意设计成借邻区接地，局检可能保守拦截，需要在规划中明确交接点与公共地线。此检查没有自动添加任何过孔。

可在已验收工作目录用基准环境的 Python 执行 `-B ../../../../workflow/intake/plane.py @final` 读取最终铜面分组，用 KiCad Python 执行 `-B ../../../../workflow/intake/ties.py` 对照原始二端 Net-Tie 封装和跨网铜组。后者仅注释原本设计的桥接关系，不自动豁免跨网连接。实测见[第六批](../../runs/blind06/README.md)。

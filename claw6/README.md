> **当前入口**　[Claw6 整板设计与 Skill](START.md) · [实验对照](../experiments/README.md)。下文保留第一次分模块实验的历史记录，文中原始工程与运行附件仅在本地保存。

# Claw6 · 国赛板分模块手绘实验 01

**结论　能由子 Agent 直接画出可原生重开的板，整板尚未通过。** 7 个子 Agent 分别接手电源、USB、继电器、双晶振、传感器、摄像头和 SPI/显示。主 Agent 画主控外围与跨区供电，处理冲突并复验。所有布局和走线决定都来自 Agent，未调用 Python 布局、自动布线器或 Claw5 成品走线。

- [打开交互板图](index.html) 可选模块、网络、铜层、飞线、器件间距问题。静态图在 [board.svg](board.svg)。
- [嘉立创专业版实验工程](review/board/LQ14F-B10.eprj3) 必须和旁边的 pcb 文件夹一起使用。为保留核验依据，请另存副本继续修改。
- [可复用提示词与分工](prompts.md) · [逐模块手绘数据](modules/) · [未接网络及间距问题](gaps.json) · [最终原生回执](review/reopen.json)

## 输入及边界

2026-12-16。输入为同级 claw5/benchmark/cases/LQ14F-B10 的国赛 PCB 空铜基准，保留既有电路、封装、层叠、规则和锁定位置。没有重画符号或原理图。源板 125 件中 10 件锁定，其余 115 件由本轮放置。原生 NET 表有 109 行，包含空名称，实际有焊盘的非空网 108 个。固定件为 U17、DC1、CN5、CN11、H2、FPC1、TP1–4。两层，100 × 60 mm。

## 结果与复盘

| 原生保存再重开 | 飞线 | 器件间距 | 未连接报错 | 证据 |
|---|---:|---:|---:|---|
| 第一轮，局部模块及部分跨区线 | 33 | 77 | 62 | [回执](trial/reopen.json) |
| 第二轮，补电源干线、传感控制、视频和显示部分信号 | 13 | 77 | 25 | [回执](native/reopen.json) |
| 第三轮，补 5 个接地孔及引线 | 9 | 77 | 18 | [回执](review/reopen.json) |

最后一轮重建两层地铜。保存和重开各查询两次，飞线均为 9，hasMore 为 false。重开前后文件哈希一致。95 条 DRC 明细包含 77 条 Other Spacing 与 18 条 No Connection。飞线和端点报错分别计数。GND、VDD、DC、LOAD 及独立的 0 网未报飞线。无飞线不能证明回流、载流和隔离性能。

| 未接分支 | 网络 |
|---|---|
| 摄像头数据与同步 | C_PCLK、D_DATA6、D_DATA7、C_HSYNC、C_VSYNC |
| I²C 至 FPC1 | M_SDA、M_SCL |
| 显示接口 | LCD_BLK、LCD_RST |

共 815 段、108 个过孔，中心线总长约 2278.03 mm，426 个弯。几何检查未发现直角、锐角或变宽。USB 第一对 28.3947 / 28.3989 mm，偏差 0.1639 mil，第二对各 4.5542 mm，偏差 0 mil。题面限值为 10 mil，仅统计串阻到芯片的命名段。连接器侧支路、阻抗、差分耦合和时序未验收。八条 CIN/COUT 均顶层无孔，两个晶振的四条信号均顶层无孔。

本地预筛只覆盖焊盘、线、孔，不能发现全部器件外形冲突。原生报错示例有 TP1 与 LED5、C4 与 U21、FPC1 与 CN10、相邻接线端子。重复单元沿用同样的局部布置，会同时复制间距问题。位号仅随器件粗定位，丝印尚未整理。原生格式检查无错误，另有 106 条必填字段警告，见 [format.json](review/format.json)。未通过 Claw5 全部 28 项门槛，未做制造铜面、丝印、装配 3D 及实物验证。不得投板。

**下一轮优先做两件事。** 先单独验证一个继电器单元的完整外形间距并解决电源、相机密集区间距，原生布局过检后再复制。随后让总线 Agent 优先占用 U17 到 FPC1、CN11 的跨区通道，各模块再画内部线。本轮后接 LCD_CD 已经需要挪动 IO_CTRL 和 D_DATA3 的孔，说明接口应包含通道和换层空间。

## 文件与复现

- input 是未布线输入。read.cjs 读取封装相对原点与焊盘，生成 parts.json。modules 中 16 份 JSON 是最后合并的坐标，后续整合会调整个别模块的拐点或孔位。每个文件中的备注描述提交时情况。
- 在独立工作副本内用 Node.js 18 运行 `node read.cjs`、`node check.cjs`、`node export.cjs`。导出器按规则映射线宽及板坐标、写入固定全板地铜边界。它不生成路径，不移动冲突器件。draft 为铺铜前工程。preflight.json 中的 98 是未铺铜的连通网数，remaining 是焊盘铜岛估计，最终飞线看原生回执。
- `node native.cjs new_run` 用同级 claw5 的本机嘉立创 CLI 重新打开独立副本，重建铜面、保存、复开检查。输出目录必须为新目录。可用 LCEDA_EXE 指定可执行文件。仅查询和重建铜面使用 EDA，未使用界面自动操作。
- Python 只用于对生成物执行 Claw5 的 benchmark/evaluator/lq14_quality.py 几何验收。命令参数为板文件路径和 `--out 新文件名.json`。铺铜前与复开后分别见 [quality5.json](quality5.json) 和 [reopened-quality.json](reopened-quality.json)。几何通过不替代原生 DRC。
- `node verify.cjs` 对比源文件、导出和重开的工程。详见 [identity.json](identity.json)。`node view.cjs` 从当前 modules 与 review 的原生回执构建离线板图，使用哈希核对。查看其它版本前需同步对应的板、预检与质量记录。
- initial 保存先前两处直角失败样本，trial 和 native 是原生复验的前两轮，review 为本次交付。保留的规则及验收目标见 rules。

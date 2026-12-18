# 主 Agent 先画公共走线的首次合板流程

适用于 Claw5 题库中的双层 K 组开发集派生重排。沿用 [lead-v1 一次规划](../first/lead.md)，只从未布线输入提取当前板的网表、封装和规则。主 Agent 与真实子 Agent 直接写坐标，程序仅做输入转换、局部检查、合并、铺铜和验收。J 组和 B10 仍走各自入口。

**首轮按第一次完整合并计。** 提交前可以查看本区错误并手工调整。合并后即使只改一根线也算返修。历史回放仅验证工具。若缺少完整回执或不能合板，保留该次失败，统计时注明未完成，不能跳过。

## 先看结论

| 首轮 | 当时采用的检查 | 交接点 | 飞线 | 重开错误 | CAM 短路 | 结果 |
|---|---|---:|---:|---:|---:|---|
| [K16R](../../runs/mcu01/README.md) | 旧版模块检查 | 8/8 | 0 | 2 | 0 | 两处庭院重叠 |
| [K13R](../../runs/mcu02/README.md) | 增加真实庭院、局部连通与距离 | 8/8 | 0 | 2 | 0 | 声孔净距不足 |
| [K05R](../../runs/mcu03/README.md) | 增加单模块原生 DRC | 6/6 | 0 | 1 | 1 | GPIO 与主 Agent 的地线相交 |
| [K10R](../../runs/mcu04/README.md) | 主干先锁定、分区约束、原板尺寸 | 10/10 | 0 | 0 | 0 | 基础检查通过，29 条警告 |

每行题目不同。最后一种模式只完成一块新板，不能估计跨板成功率。三次失败在冻结数据上都能提前复现，回放不增加成功数。下一批先固定本版协议与样本名单，按题库难度、地铜有无及模块数分组。逐题报计划数、无法派单、未交稿、首次整板通过和交稿前局改数，记录所有失败。不要拿已见过的首稿、修板或参考解参与新题。

## 在 Claw6 根目录准备

本机用 Node.js、PowerShell、同级 claw5 的 KiCad 10 命令行及其 Python，另用已有虚拟环境中的 Shapely、Gerber 复算工具。可设置 CLAW5_HOME、KICAD_PYTHON、KICAD_CLI。没有安装新依赖。运行前先执行 `node workflow/flow.cjs audit`。

1. 只取 K.lock.json 中 split 为 dev、mode 为 A 的两层空白题。先核板框、安装孔、锁定接口和层。按输入给出 case.json 和 frames.json。前者填写 case、name、origin_mm、size_mil（宽、高、圆角）、fixed（含永久件）、permanent（非信号机械件）、via_mil（外径、钻径，默认 24、12）。别名可用 aliases。后者给活动件局部基准方向字典，缺省 0°，允许 0、90、-90、180。所有设计者用局部 0 或 180°。参见 [K10 输入字段](../../runs/mcu04/work/K10R/case.json)。不要把历史坐标发给新板设计者。
2. 执行 `node workflow/checked/start.cjs 新实验名 case.json frames.json`，实验名用小写英文字母开头。脚本只创建新目录，复制并锁定本版工具，提取输入、正反面庭院、规则与规划草稿。后续命令均在 runs/实验名/work/题号R 内执行。不要在历史实验中重启。
3. 主 Agent 读 survey.json、input/task.json、plan.template.json，写 plan.json。保留 lead-v1 的引脚、回流、网络目的、交接点和通道。每组 roles 内 boxes 为放件范围，copper 为独占布线矩形并集，格式均为 [左,上,右,下]。把完整庭院、线宽、孔径、主件引脚和交接点算进去。两组之间至少留原板净距，所有跨组连接都由主 Agent 通过具名端点承担。near 填 [位号,脚号,位号,脚号,最大中心距毫米]，两端必须能在本区同时看到。allow_pour 仅允许原板确有地铜的 GND。没有铺铜就显式接地。
4. 执行 `node ../../adapter/dispatch.cjs plan`。看 plan.svg 和原生锚点报告，确认区域可达、回流方向、叠层和工程疑点，再执行 `node ../../adapter/dispatch.cjs brief` 锁定计划、输入与任务。此时仅生成提示文件，子 Agent 等待主干发布。
5. 主 Agent 先执行 `node ../../adapter/view.cjs lead before` 并读图，亲手写 modules/lead.json。执行 `node ../../adapter/check.cjs lead check`，看 panels/lead-after.png，检查通过后执行 `node ../../adapter/check.cjs lead seal`。主干冻结为 public.json。更改公共铜会使子模块回执失效。公共干线画不通要保留规划失败，未封存不得开始子任务。
6. 按 tasks/ 各文件发给独立 Codex 子 Agent，记录 owners.json。只发本题输入、本区任务、固定件、公共干线和局部工具。每组用自己的角色名代替上面的 lead，依次看 before、手写模块、check、看 after、seal。不得读其他子模块。记录所有不同版本的检查历史。确实无法解决时用 record-failure，不能伪造通过。原板无庭院的对象和警告单列。局部工程因缺少别区而有的飞线不计为整板数，本地端点另查。约束看 [模块说明](adapter/instructions.md)。
7. 所有回执齐全后只执行一次 `node ../../adapter/finish.cjs freeze`。看 panels/first.png。执行 `node ../../adapter/finish.cjs measure` 生成 KiCad、重铺和重开报告、完整飞线、Gerber、钻孔检查及交互页。返回码 2 表示已计分且 BLOCK。需要核验时执行 `node ../../adapter/finish.cjs audit`，它核对证据一致性，失败板也可以通过一致性审计。以 score.json 的 status 判读首稿，不从命令退出码推断量产状态。

## 复核与限制

在根目录运行 `..\claw5\.venv\Scripts\python.exe -B workflow/checked/test.py`。在临时目录独立加载 K16 电源、K13 话筒和 K05 GPIO，最后一项分别测试有无公共干线。运行 `node workflow/checked/verify.cjs runs/mcu04` 核对交互图的四个视图、距离条目和链接。三次实验保存各自当时工具，mcu04 后的新入口还会保存局检警告明细、锁定历史回执、核对封存前后图像。

适配范围限正面活动器件、两层、矩形或简单圆角边界和当前支持的 KiCad 输入。复杂板框、背面活动件、随件移动的铜区、复杂孔型或多层板需另适配。局部检查用真实正反面庭院和实际 KiCad 工程，仍不能保证所有特殊焊盘、板边开槽、缺失庭院或相邻铜区的工程可用性。镀孔按中心核对跨层连通，直槽保留端点与孔径。最终基础门槛含局部交稿、交接点、几何、原板 DRC、完整飞线、铜面开短路与漏探针。所有结果均为 release=false。丝印、装配、3D、信号和电源完整性、实物功能需另验。保留 B10 原有 28 项标准。

**开发实验**　[跨板学习与同题对照](iterate/README.md#跨板学习与对照) · [v1.1 对照快照](versions/claw6-iterate-v1.1.zip)

**当前评测入口**　[Claw6 多轮评测冻结版](iterate/README.md) · [主 Agent 操作提示](iterate/lead.md) · [锁定清单](iterate/release.json)。下文为原 B10 工作流。

# Claw6 v1　分模块设计、看图返修、整板复验

2026-12-16 固化。**主 Agent 定架构和接口，子 Agent 直接画器件与走线，程序负责测量、转换、合并和复核。** 这版固化了工作方法和国赛 LQ14F-B10 的可执行入口。跨板能力尚未验证。

[第一轮实验](../README.md) · [第二轮实验](../round2/README.md) · [两轮板图](../round2/index.html) · [原电气复核](evidence/review.md) · [本次复跑](replay/result.json) · [后续对照计划](next.md)

## 下次直接给主 Agent 的任务

> 在 claw6 按 workflow/README.md 新建一次 B10 实验，使用空板模式。根据电路定分区和通道，实际派发各模块给 Codex 子 Agent，按资源分批。让各 Agent 亲自决定坐标，整板合并后根据图和检查结果返修。每次记录分工、问题与交接，保留失败快照。验收给出原生、铜面、丝印与未验证项，和第二轮分项对比。不得读取历史成品走线指导空板设计。

延续现有设计时将“空板模式”改为“从第二轮续改”，并写明要解决的问题。仅复现时用下一节的续改模式，保持模块不动。重放验证工具和历史输出，不能证明 Agent 从头再画能得到同一块板。

## 命令入口

在 claw6 根目录用 PowerShell 运行。本机已验证 Node.js 18.18、PowerShell 7、嘉立创专业版 CLI。审计、初始化、预筛和导出草稿不需要启动 EDA。完整复验默认使用同级 claw5 的 .local/lceda-pro/lceda-pro.exe、.venv/Scripts/python.exe 和 benchmark/evaluator。可通过 CLAW5_HOME 和 LCEDA_EXE 设置路径。Python 仅用于既有几何和 CAM 检查。程序不会启动或冒充子 Agent。

```powershell
node workflow/flow.cjs audit
node workflow/test.cjs

# 两种起点选一种，名称每次另取
node workflow/flow.cjs init design01 blank
node workflow/flow.cjs init improve01 round2

# 以下以续改为例。先由 Agent 编辑 runs/improve01/modules
node workflow/flow.cjs check improve01
node workflow/flow.cjs freeze improve01 draft01
node workflow/flow.cjs review improve01 pass01
node workflow/flow.cjs audit improve01 pass01
```

| 命令 | 行为和证据 |
|---|---|
| audit 无参数 | 核对基准清单、两轮源文件和原生记录、两份独立 CAM 回执。离线读档，不调用 EDA。 |
| init | 从锁定输入提取 parts.json，生成 19 份模块、两套分工任务和 handoff.md。blank 只有 10 个锁定件，模块无布局及走线。round2 只继承第二轮模块坐标，不沿用旧回执。 |
| check | 检查输入、模块归属、几何、器件间距和未铺铜网络。检查尚未放完的板会报告缺件。 |
| freeze | 在 attempts/快照名复制输入、模块、交接记录，再重新生成 draft 和 preflight.json。只导出草稿，不验收。 |
| review | 从当前模块另取新快照，自动执行 freeze 的步骤、几何、原生复验、比对、板图和 CAM。无需先跑 freeze。主 Agent 在取快照期间暂停模块写入。 |
| audit 实验名 快照名 | 重算当次结果和证据关联，校验板、模块、Gerber 与回执哈希。不会拿活动工作区的最新模块覆盖历史快照。 |
| test.cjs | 离线回归。检查草稿重现、原生记录、铺铜几何、截断飞线、错误版本和路径约束。 |

实验名与快照名以英文字母开头，可用字母、数字、短横线、下划线，最多 48 字符。失败目录保留，下一次换新名字。退出码 1 表示执行、证据或校验失败，2 表示预筛缺件或几何冲突、或原生检查待返修。review 成功退出仅代表本轮基础连通复核完成，仍须单看 result.json 的 cam.ink 和 release。报告缺失、过期或命令报错均不得判通过。

## 每轮怎么做

1. **冻结输入。** 主 Agent 记录电路版本、不可改项、模块和接口，核对器件供电域。遇到选型或隔离疑点，记录到 handoff.md，继续在原网表上做布线实验。原电路变更要另立版本。
2. **定全板分工。** 主 Agent 标出接口方向、允许区域、层、预留宽度、入口、换层位置和共享电源责任。公共线分段定义交接端点。职责映射见 [b10.json](b10.json)，设计目标见 [scope.json](scope.json)。分工模板沿用两轮经验，具体区域由主 Agent 当轮决定。
3. **派发任务。** 首轮给电源、USB、继电器、晶振、传感、摄像头、存储显示七个角色发 tasks/roles-角色.md。主 Agent 按 roles-lead 处理公共资源。用完一套分工后再切换到五个返修角色和 repair-lead，不同时开启两套。先前的 [初画提示](../prompts.md) 与 [返修提示](../round2/prompts.md) 含旧位置和图，限历史回看。空板模式只发新生成的任务文件。主 Agent 把实际负责人、交接端点、完成情况和图路径写入 handoff.md。
4. **独立画图和合并。** 子 Agent 按 [模块约定](agent.md) 操作。进入 runs/实验名 后可用 `node panel.cjs cam_pre 30 0 64 32 both`，按需把 both 换成 1 或 2 再附网名。打开 PNG 检查，修改后换图名再读图。局部工作图不继承第一轮黄线。完整的当次原生飞线见快照 index.html 和 gaps.json。合并时核对移动器件的所有出线，跨模块冲突交回负责人。主 Agent 统一处理交界。依次处理外形冲突、关键通道、模块内连接、跨区电源及接地、剩余断网。
5. **复核和派回。** review 中先检查草稿，再重建双面地铜、保存、关闭、重开，各查两次飞线，核对 DRC 明细及源板映射。若有断网或冲突，按快照内网名、端点、层和区域重新分派，再生成新快照。若失败早于出图阶段，查控制台、preflight 或已写入的质量报告。局部图无法替代原生复验。
6. **独立复查铜面。** 原生通过后从复开副本导出 Gerber，按实际铜和镀孔查缺失、开路、短路、地铜连通及丝印。每一份报告只对本次导出有效。完整快照中 cam/gerber.zip 仅作检查输入，不作生产交付。检查 3D、工程规则、性能和实物时另记证据。
7. **比较和留档。** 打开 attempts/快照名/index.html 原位切换第二轮和新板。result.json 给出与 R2 的线长、过孔、转折、阶梯和线段差值。记录返修轮数、实耗、各项退步及待查风险。首版只固定验收与数据记录，未加入新的自动优化。

## B10 基准与复验边界

| 版本 | 飞线 | DRC | 走线长度 mm | 过孔 | 转折 | 阶梯 |
|---|---:|---:|---:|---:|---:|---:|
| 第一轮 | 9 | 95 | 2278.03 | 108 | 426 | 41 |
| 第二轮 | 0 | 0 | 2738.52 | 126 | 524 | 53 |
| v1 重放第二轮 | 0 | 0 | 2738.52 | 126 | 524 | 53 |

- 当前 125 件，444 条 PAD_NET，108 个有焊盘网络。重放草稿 SHA-256 与原稿相同。重铺后的文件哈希改变，逐条比对只见文档客户端、时间、版本和铺铜填充对象 ID 不同，铜面路径一致。[复开报告](replay/review/reopen.json) 和 [铜面复核](replay/cam/cam.json) 显示 0 飞线、0 DRC、108 网无缺失开短路、GND 一个分量。预筛 remaining 为 42 是未铺铜的分组估计。
- [丝印仍为 BLOCK](replay/cam/ink.json)。格式校验 106 条 SCHEMA_REQUIRED 警告，钻孔解析出现 G90 文件头顺序警告。完整 28 项未验收通过，3D、实物、阻抗和时序未验证。默认 release 为 false。
- [基准清单](baseline.json) 固定原始输入、规则、两轮模块、关键工具、报告和复核证据。历史回执只做存档核对，本次重放独立生成了新证据。evidence 的 Python 文件是外部分析原稿，有原机路径和缓存依赖，未接入工作流。归档不含生产包。
- 当前仅支持 B10。换板前需重新验证输入格式、板框坐标、锁定件识别、封装层与器件外形、线宽和间距、过孔、网络、差分范围、板文档 ID、铺铜、检查程序及可视化。B10 指标不直接套用到其他板。

# B10 摄像头总线的铜面复核

[国赛板实验记录](../../runs/camera01/README.md) · [分网交互对照](../../runs/camera01/report/trunk01-merged01-fixed01-select01.html) · [原工作流程](../README.md)

此步骤接在 Claw6 原生 review 之后。板子由 Agent 在模块文件里画。Claw5 提供 Gerber 地铜、地脚路径和 B10 原有的 28 项阈值检查。代码只读取现成线段和孔，不产生改线方案。

## 复看已有结果

在 claw6 根目录运行。audit 复查原生回执、Gerber 哈希、报告摘要、几何数据和 28 项阈值。test 另查每个地脚、非目标接口、选定模块和交互页。

~~~powershell
node workflow/flow.cjs audit
node workflow/camera/run.cjs audit camera01 trunk01 merged01 fixed01 select01
node workflow/camera/test.cjs
~~~

## 新建同一组对照

固定父板为 gnd01/bridge01，复用其 125 个器件和 29 个接地孔。已有的两轮原件和历史快照都不动。以下使用新实验名 camera02。执行前确认该目录尚不存在。

~~~powershell
node workflow/flow.cjs init camera02 round2
if ($LASTEXITCODE -ne 0) { throw 'init failed' }
Copy-Item runs/gnd01/attempts/bridge01/modules/*.json runs/camera02/modules/
node workflow/camera/run.cjs measure camera02 bridge01
node workflow/camera/run.cjs quality camera02 bridge01
~~~

主 Agent 明确分工和界面，附 repair-camera 与 repair-fastbus 的相应任务。子 Agent 查看父板分层图和地铜缺口，分别提交明确的坐标，每个文件同时只由一位 Agent 写入。会合时主 Agent 决定公共通道，保存前后图和 handoff。保留所有过孔的网络、数量和规格，仅允许 C_CLK、C_PCLK、C_HSYNC、C_VSYNC 和 D_DATA0–7 改线或移动本网络的信号过孔。改完后逐步执行，任一步失败需保留失败证据并检查原因。

~~~powershell
node workflow/flow.cjs check camera02
node workflow/flow.cjs review camera02 trial01
node workflow/camera/run.cjs measure camera02 trial01
node workflow/camera/run.cjs quality camera02 trial01
node workflow/camera/run.cjs audit camera02 trial01
node workflow/camera/run.cjs compare camera02 trial01
~~~

measure 和 quality 只写新文件。compare 按传入顺序添加候选，最后一版默认显示。bridge01 自动列入，原报告仍保存在 gnd01。返修换快照名。默认使用同级 claw5 的虚拟环境，可用 CLAW5_HOME 指定位置。普通 ground 命令仍执行原来的严格范围检查。

## 如何读数

- spans.json 以层号和端点连接同一网络，过孔连接两层，分支、孤环、弧线及范围外改动会停止计算。逐段与本次 Gerber 对侧全部 GND 多边形求交，跨拐点和过孔合并相邻缺口。忽略孔纵向长度。组合覆盖率为总覆盖长度除以总线长。用 measurements.json 的逐段结果交叉核对总长和未覆盖长度。
- 相同占比可能对应不同的缺口总长和最长连续缺口。另查过孔到最近接地镀通点的距离、68 个地脚的三种网格结果、独立脚间铜路、去耦、USB 和晶振。coverage 统计包含对侧非主地片区，不能用于推断阻抗、电感、EMI 或时序。
- thresholds.json 使用 Claw5 原始 pcb_accept.metrics、summary、checklist 和 pcb_transfer.compare_verified。几何输入来自复开的 PCB，普通模型用于 28 项数值验收，另按 bridge01 对照三种地铜模型和走线形状。校验原版 B10 阈值文件哈希并记录检查器来源。任何一项失败都保留。完整 Claw5 求解流水线的输入、排名和生成记录不适用于此实验，原始 result.json 的 full28 状态保持不动。丝印、3D、实物与电气问题另验。

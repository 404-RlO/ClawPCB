# Claw6 自动 PCB

由主设计 Agent 读取板框、网络、原理图与约束，规划布局、确定公共通道并组织布线。程序负责量测、渲染、转录既定几何和验收。[查看工程图集](../docs/pcb-gallery.md) · [返回首页](../README.md)

## 用自己的工程画板

[下载 Designer v1 独立包](https://github.com/404-RlO/ClawPCB/raw/refs/heads/main/claw6/editions/Claw6-Designer-v1.zip)，解压到单独的工作区，按[安装说明](editions/Designer/README.md)检查环境。准备同名的 KiCad 工程、原理图和未布线 PCB，再将工程路径及机械、电气要求交给 Codex。该版本已用合成空板验证导入、渲染和 CAM 工具。实际设计仍需独立审查。

<a id="designer-rc1"></a>
### Designer 1.1 候选版（1.1.0-rc.1）

[下载候选包](https://github.com/404-RlO/ClawPCB/raw/refs/heads/main/claw6/editions/Claw6-Designer-v1.1.0-rc.1.zip) · [安装说明和源码](editions/v1.1.0-rc.1/Designer/README.md) · [离线测试](editions/v1.1.0-rc.1/test_designer.py)

请在新目录中解压，打开其中的 Designer 文件夹。已有 v1 交付记录请继续用 v1 复核。原理图图片的实际文件名见工作目录的 `source.json` 中的 `pages`，看图时用该清单里的名称替换示例。

- **看图记录**　工具按顺序核对图片和回执。终审记录必须包括原理图的每一页，以及板子的正反两面。只有双面标签、缺少其中一面图像的记录不能通过。
- **制造文件检查**　核对 CAM 和地网记录是否属于当前 PCB。检查结果区分缺测、测量错误与实际断短路。连接通过后仍需独立复核丝印、装配和机械约束。

可在仓库根目录用 Python 3.11 或更高版本复核 ZIP、源码和合成记录，无需安装 KiCad。此测试不会启动设计。完整的导入和制造文件检查仍需按安装说明配置本机工具，合成测试不能证明实板可投产。

~~~sh
python -B claw6/editions/v1.1.0-rc.1/test_designer.py
~~~

### 下载校验

两个下载包已补充 MITNC-1.0 许可证、说明和包元数据。程序文件与[此前版本](https://github.com/404-RlO/ClawPCB/tree/08fa4ced99d6056d5737a6371f32a3f4eee92eab/claw6/editions)一致。

| 下载包 | SHA-256 |
| --- | --- |
| Designer v1 | `ce0d478e82ca3ef0468313b2d7e81d0adce13ed2c5baa60b59a38337c64a0d58` |
| Designer 1.1 RC1 | `f98c88858b411c740a098e7ed6ac48acb2b0e00e64a3c83833d81f03d1d3d86e` |

## 入口

- [完整 PCB 工作流程](FULLPCB.md) 和 [局部看图](workflow/vision/README.md)
- [两种分工与独立终审](workflow/vision/DISPATCH.md)
- [布局候选比较](workflow/fullopt2/README.md)、[上下文与用量统计](workflow/context/README.md)
- [B10 原生流程](workflow/README.md)、[实际接地](workflow/ground/README.md) 和 [相机回流](workflow/camera/README.md)

新开发题优先采用 Vision 分工规则。1＋1 由主设计师独立画板，1＋4＋1 由主设计师和四名分区设计者协作。两种模式都在自审稿封存后交给新上下文独立终审，修改后再次复核。晶振护地、串阻两侧走线、实际参考地及制造条件分别核查。

## 从原理图到终审

1. 从盲输入核对原理图，梳理功能、电源、接口、关键网络、回流和机械边界。比较多套不同的整体布局后再布线。
2. 分流脚本给出建议，主设计师核实四个区域是否各有明确的端点、层和通道，写下选择理由。无法独立拆分时采用 1＋1。开工后固定分工。
3. 设计者负责摆件、走线、铺铜与丝印。局部改动优先查看带边界的区域图和前后差异，记录看图回执。缺少有效对照时回到完整视图，终审仍检查整板。
4. 封存自审稿，由独立审查员核查。返修后再复核，保留失败和历史最佳稿。检查通过与生产放行分开记录。

<a id="skill"></a>
## Skill 如何进入下一批

[经验更新代码](workflow/fullopt2/global_skill.py) 从冻结记录提取事件，按板层数和问题分类。同一题里的同类问题只计一次，核心题和扩展题可贡献经验，复核题不参与。旧分数乘 0.72，本次每命中一题加 1。连续六次更新没有再出现的记录会退出。

例如同一块板出现两次间距错误，只产生一条候选。下一批另一块同层板也出现该问题，得分变为 1.72，累计命中两次后有资格进入活跃集合。按分数排序，最多保留 16 条记录，其中最多 8 条不同的活跃提示。下一批核验历史文件后，为每题选一条布局提醒和一条施工或审查提醒，合计不超过 240 字符。旧固定摆位训练与整板经验分开计。

[实验数据](../experiments/README.md) · [题库划分](../datasets/README.md)

## 无需题库的检查

在本目录使用 Python 3.11 或更高版本和安装了 sharp 的 Node.js 环境。公开副本默认运行离线测试，依赖真实批次的检查会在缺少记录时跳过。

~~~powershell
python -B workflow/vision/test_dispatch.py
node workflow/vision/test.cjs
python -B -m unittest discover -s workflow/fullopt2
python -B -m unittest discover -s workflow/context
~~~

对本地已有的任务目录执行以下命令，目录应包含 input/task.json 或 B10 的 parts.json。

~~~powershell
python -B workflow/vision/dispatch.py "path/to/case"
~~~

初筛统计器件、焊盘和至少连接两个焊盘的网络。参考线分别为 100、300 和 80，达到两条时建议分区设计。主设计师还要确认能否划分四个有明确交界的任务。脚本给出建议，实际调用独立 Agent 由总控执行。

## 复现范围

本目录发布源码、板级规则、提示词、验证脚本及版本清单。完整实板运行需要另备对应题库、原始板、历史基线与学习记录，以及匹配的 KiCad 或嘉立创专业版、Claw5 验收环境。版本清单保留原校验值，历史文档中部分证据路径仅在完整实验环境可用。缺少这些文件时，完整批次初始化与历史审计不能通过。请勿跳过校验或用空文件替代原始证据。

仓库不含原始题库、参考解、实验工程、会话日志或凭据。DRC、连通、丝印、装配和硬件实测分别记录，数值检查通过不代表可以投产。

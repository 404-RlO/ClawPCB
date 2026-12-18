# Claw6 自动 PCB

由主设计 Agent 读取板框、网络、原理图与约束，规划布局、确定公共通道并组织布线。程序负责量测、渲染、转录既定几何和验收。此目录独立于固件与 Wokwi 工作流。

## 入口

- [完整 PCB 工作流程](FULLPCB.md) 和 [局部看图](workflow/vision/README.md)
- [两种分工与独立终审](workflow/vision/DISPATCH.md)
- [布局候选比较](workflow/fullopt2/README.md)、[上下文与用量统计](workflow/context/README.md)
- [B10 原生流程](workflow/README.md)、[实际接地](workflow/ground/README.md) 和 [相机回流](workflow/camera/README.md)

新开发题优先采用 Vision 分工规则。1＋1 由主设计师独立画板，1＋4＋1 由主设计师和四名分区设计者协作。两种模式都在自审稿封存后交给新上下文独立终审，修改后再次复核。晶振护地、串阻两侧走线、实际参考地及制造条件分别核查。

## 无需题库的检查

在本目录使用 Python 3.11 以上版本和安装了 sharp 的 Node.js 环境。以下命令只运行合成测试。

~~~powershell
python -B workflow/vision/test_dispatch.py
node workflow/vision/test.cjs
python -B workflow/fullopt2/test_layout.py
python -B -m unittest discover -s workflow/context
~~~

对本地已有的任务目录执行以下命令，目录应包含 input/task.json 或 B10 的 parts.json。

~~~powershell
python -B workflow/vision/dispatch.py <case-directory>
~~~

初筛统计器件、焊盘和至少连接两个焊盘的网络。参考线分别为 100、300 和 80，达到两条时建议分区设计。主设计师还要确认能否划分四个有明确交界的任务。脚本给出建议，实际调用独立 Agent 由总控执行。

## 复现范围

本目录发布源码、板级规则、提示词、验证脚本及版本清单。完整实板运行需要另备对应题库、原始板、历史基线与学习记录，以及匹配的 KiCad 或嘉立创专业版、Claw5 验收环境。版本清单保留原校验值，历史文档中部分证据路径仅在完整实验环境可用。缺少这些文件时，完整批次初始化与历史审计不能通过。请勿跳过校验或用空文件替代原始证据。

仓库不含原始题库、参考解、实验工程、会话日志或凭据。DRC、连通、丝印、装配和硬件实测分别记录，数值检查通过不代表可以投产。

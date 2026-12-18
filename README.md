<p align="center">
  <strong>简体中文</strong> &nbsp;·&nbsp; <a href="README.en.md">English</a>
</p>

# ClawPCB

![Hardware CLAW · 国赛 LQ14F-B10 的双层布线](docs/assets/hardware-claw.png)

<p align="center">
  <b>让 AI 参与画板，也让每一次改线都有据可查。</b>
</p>
<p align="center">
  <a href="claw6/START.md"><b>自动 PCB</b></a>　 / 　
  <a href="docs/pcb-gallery.md"><b>工程图集</b></a>　 / 　
  <a href="FIRMWARE.md"><b>固件开发</b></a>　 / 　
  <a href="claw6/workflow/vision/DISPATCH.md"><b>Agent 分工</b></a>
</p>

[Claw5](claw5/README.md) 用算法自动摆件、布线。[Claw6](claw6/START.md) 让 AI 从原理图出发，比较布局方案，决定每段走线，再用程序量测和独立终审检查结果。

为什么换方法？在同一块 B10 上，Claw5 固定摆位后能通过 **28/28** 项检查。让算法连摆位一起决定，飞线仍为零，却只通过 **15/28** 项。我们于是把布局和走线交给 AI 一起考虑，保留原来的验收标准。

[实验结果与 Token 对比](experiments/README.md) · [合并数据集](datasets/README.md) · [Skill 如何更新](claw6/START.md#skill)

## 一块板，28 项全过，还要改吗？

国赛板 LQ14F-B10 第四次返修后，飞线和 DRC 错误都已清零，28 项数值检查也全部通过。独立审查员从 USB2 接口往芯片逐段追线，发现等长检查只覆盖了串联电阻之后的部分。**连接器到电阻之间，一条数据线还在单独换层。**

设计组转动了两颗电阻，让两条数据线都走顶层。省下的两个过孔用在了接地上。

[![国赛板 R5 布线图。青色为顶层，蓝色为底层，金色为焊盘和过孔。点击查看工程图集](docs/assets/b10-routing.png)](docs/pcb-gallery.md)

<p align="center"><sub>LQ14F-B10 · 100 × 60 mm · 双层 · 125 个器件 · 108 个网络 · 隐藏铺铜的走线视图</sub></p>

| 同一块板的两次提交 | 自审稿 R4 | 终审返修稿 R5 |
| :-- | --: | --: |
| USB2 串阻前单边换层过孔 | 2 | **0** |
| C50 地脚到主地的铜面路径 | 13.22 mm | **3.31 mm** |
| 相机时钟最长参考地缺口 | 15.21 mm | **8.44 mm** |
| 全板走线长度 | 2,850.52 mm | 2,864.02 mm |

这次返修多用了 13.50 mm 走线。丝印重叠仍未解决，继电器隔离、装配和实物性能尚待验证。**R5 是实验稿，未放行生产。**

[放大查看双晶振护地与 P096 装配对照 →](docs/pcb-gallery.md)

## 从哪里开始

| 想做什么 | 入口 |
| :-- | :-- |
| **让 Agent 画一块 PCB** | [Claw6 上手指南](claw6/START.md) · [布局候选比较](claw6/workflow/fullopt2/README.md) · [局部看图](claw6/workflow/vision/README.md) |
| **研究多 Agent 协作** | [分工与终审规则](claw6/workflow/vision/DISPATCH.md) · [查看分流代码](claw6/workflow/vision/dispatch.py) |
| **在 VS Code 里开发 ESP32 固件** | [安装与使用](FIRMWARE.md) · [器件目录](configs/hardware_catalog.json) · [Codex 插件](docs/codex-plugin.md) |

### 自动 PCB · Claw6

简单板采用 **1＋1**，一个 Agent 整板设计，另一个独立终审。能划分出四个明确工作区的复杂板采用 **1＋4＋1**，主设计师负责公共走线，四名设计者并行处理各区，最后由新上下文的审查员复核封存稿。

新克隆仓库后，可以用 Python 3.11 或更高版本跑分流测试，无需题库或 EDA 软件。

~~~powershell
python -B claw6/workflow/vision/test_dispatch.py
~~~

### 固件开发 · Hardware-CLAW 2

在 VS Code 里描述需求，分两次确认硬件清单和接线，再由 Agent 生成固件并编译。已配置环境的用户可按 <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>P</kbd>，执行 **Hardware-CLAW 2: 打开 Agent 页面**。仿真通过官方 Wokwi 插件启动，图形和行为由用户核对。

[固件完整使用说明](FIRMWARE.md) · [项目路线图](docs/planning/Hardware_CLAW2_Roadmap.md) · [开发文档](docs/README.md)

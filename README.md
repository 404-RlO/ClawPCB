<p align="center">
  <strong>简体中文</strong> &nbsp;·&nbsp; <a href="README.en.md">English</a>
</p>

# ClawPCB · Claw6

**让 AI 读懂原理图，决定元件放在哪里、每条线怎么走，再由独立的 Agent 审查整板。**

[#嘉立创EDA AI生态热身赛](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

[Claw6 设计流程](claw6/START.md)　·　[工程图集](docs/pcb-gallery.md)　·　[实验结果](experiments/README.md)　·　[数据集](datasets/README.md)

**[下载 Claw6 Designer v1（ZIP）](https://github.com/404-RlO/ClawPCB/raw/refs/heads/main/claw6/editions/Claw6-Designer-v1.zip)**　·　[安装说明与源码](claw6/editions/Designer/README.md)

**[试用 Designer 1.1 RC1（ZIP）](https://github.com/404-RlO/ClawPCB/raw/refs/heads/main/claw6/editions/Claw6-Designer-v1.1.0-rc.1.zip)**　·　[候选版源码](claw6/editions/v1.1.0-rc.1/Designer/README.md)　·　[更新说明与核验](claw6/START.md#designer-rc1)

在 Windows 上用 Codex 和 KiCad 10 设计双层或四层板。请准备原理图和已同步封装、网络与板框的未布线工程。独立包只处理当前工程，无需题库，也不会跨项目学习。

1.1 候选版会拒绝在图片提供前写入的看图回执，并核对终审记录是否覆盖板子正反两面。请用新工作目录试用，已有 v1 工程可以继续使用原版。

[![Claw6 设计的 LQ14F-B10 双层板 R5。青色为顶层，蓝色为底层，金色为焊盘与过孔。点击查看工程图集。](docs/assets/b10-routing.png)](docs/pcb-gallery.md)

<p align="center"><sub>Claw6 · LQ14F-B10 R5　|　100 × 60 mm　|　双层　|　125 个器件　|　108 个网络　|　图中隐藏铺铜</sub></p>

## 28 项检查都通过了，为什么还要改线？

B10 用来对比同一块板的布线和终审效果，不计入从原理图开始的新板训练。上图是终审返修稿 R5。上一稿 R4 已经做到 **零飞线、零 DRC 错误**，28 项数值检查也全部通过。但审查员从 USB2 接口一路追到芯片，发现等长检查只覆盖了串联电阻之后的部分。电阻之前，差分对中只有一条线换了层。

设计组旋转两颗串联电阻，让两条数据线都留在顶层，把省下的两个过孔用在接地上。整板多走了 13.50 mm，换来了以下改善。

| 同一块板 | 自审稿 R4 | 终审返修稿 R5 |
| :-- | --: | --: |
| USB2 接口到串阻的单边换层过孔 | 2 | **0** |
| C50 地脚到主地的铜面路径 | 13.22 mm | **3.31 mm** |
| 相机时钟下方最长参考地缺口 | 15.21 mm | **8.44 mm** |

**R5 仍是实验稿。** 丝印重叠尚未解决，继电器隔离、装配和实物性能仍待验证。[放大查看晶振护地和铜层细节 →](docs/pcb-gallery.md)

## Claw6 怎么画一块板

主设计师从原理图梳理电源、接口、关键网络和回流路径，先比较多套[整体布局](claw6/workflow/fullopt2/README.md)，再决定摆件、走线和铺铜。工具负责转录几何、渲染和量测。设计组封存自审稿后，独立审查员只拿到设计文件、约束和检查结果，返修后再复查。

### 单个 Agent 画整板，还是四区并行？

[分流脚本](claw6/workflow/vision/dispatch.py)统计器件、焊盘和至少连接两个焊盘的命名网络。三条参考线分别是 **100 个器件、300 个焊盘、80 个网络**。达到其中至少两条，脚本就建议分区。主设计师在布线前核对能否划出四个独立工作区，记录选择理由。

| [分工方式](claw6/workflow/vision/DISPATCH.md) | 设计 | 终审 |
| :-- | :-- | :-- |
| **1＋1** | 一名设计师负责整板，适合区域紧密耦合的设计 | 一名独立审查员 |
| **1＋4＋1** | 主设计师负责公共通道和跨区连接，四名设计者并行处理各区 | 一名独立审查员 |

### 局部看图能省多少 Token？

返修时，Claw6 [比较两版渲染图](claw6/workflow/vision/README.md)，截取变化区域并保留周边走线。终审仍看整板。P096 的两次完整运行中，局部看图组回传的图更多，但总像素更少。未缓存输入加输出从 639,647 降到 579,177，**少了 9.45%**，耗时增加 6.8 分钟。每组只完成一次。如果把另一次取消的尝试也算上，局部看图组反而多用了 Token。[查看对照口径](experiments/README.md)

### 上一批的经验怎么用到下一批？

[Skill 更新程序](claw6/workflow/fullopt2/global_skill.py)从冻结的开发记录提取重复问题。同一块板出现多次间距错误，只记一次。如果另一块层数相同的板也遇到这个问题，系统就会把它列为优先提醒的候选。下一批每题最多带两条提示，合计不超过 240 个字符。长期没有重现的问题会逐步退出。[查看更新规则和验证范围](claw6/START.md#skill)

## 在本地试一下分流

在仓库根目录用 Python 3.11 或更高版本运行。测试使用合成输入，无需 EDA 软件或私有题库，也不会启动设计任务。

~~~sh
python -B claw6/workflow/vision/test_dispatch.py
~~~

[更多离线测试与实板运行条件](claw6/START.md) · [题库划分与公开范围](datasets/README.md)

## 对照实验 · Claw5

同一块 B10 上，[Claw5 自动布线](claw5/README.md)在固定摆位时通过 **28/28** 项检查，自动重摆后通过 **15/28** 项。Claw6 R5 通过 **28/28** 项，走线更短，但转折比固定摆位组更多。各次实验的起点与迭代次数不同，结果只代表这块板。[查看同一套规则下的四次提交](experiments/b10.csv)

## 贡献者

- **[404-RlO](https://github.com/404-RlO)** 负责项目设计、实验规划和维护。
- **GPT（[OpenAI Codex](https://github.com/codex)）** 作为 AI 贡献者，参与工作流开发、PCB 布局布线、独立审查和文档编写。

## 许可证

ClawPCB 中由 404-RlO 创作的代码、文档和实验材料采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)。这份自定义源码可用许可证允许修改、再分发和商用，但排除 Anthropic 及条款列明的其他主体。再分发时须保留版权声明、授权声明和第 2 条限制。

Claw5 的上游代码仍适用[原 MIT 许可证](claw5/LICENSE)。[第三方声明](claw5/NOTICE)列出的材料及其他第三方内容保留各自的许可条款。

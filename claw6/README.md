# Claw6 · 从原理图到整板终审

[完整上手指南](START.md) · [工程图集](../docs/pcb-gallery.md) · [实验数据](../experiments/README.md) · [返回 ClawPCB](../README.md)

AI 负责比较布局、决定每个元件的位置和每段走线的路径。程序负责渲染、量测和验收。独立审查员拿到封存稿后，从板上实际连接出发复查。

[#嘉立创EDA AI生态热身赛](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

| 设计阶段 | 关键问题 | 实现 |
| --- | --- | --- |
| 读原理图 | 供电、接口、去耦和机械边界有哪些硬约束？ | [整板设计入口](FULLPCB.md) |
| 比较布局 | 哪种摆位能让关键网络接得更直接，并留出回流路径？ | [候选布局比较](workflow/fullopt2/README.md) |
| 选择分工 | 公共通道之外是否有四个可以独立布线的区域？ | [1＋1 与 1＋4＋1](workflow/vision/DISPATCH.md) · [分流代码](workflow/vision/dispatch.py) |
| 返修 | 改了哪段线，相邻的铜面和丝印是否也变了？ | [区域截图与差分](workflow/vision/README.md) |
| 终审 | 等长检查是否覆盖整条连接，参考地是否连续？ | [接地量测](workflow/ground/README.md) · [相机时钟回流](workflow/camera/README.md) |
| 更新经验 | 哪些问题跨板重复，值得提醒下一批？ | [Skill 规则](START.md#skill) · [更新代码](workflow/fullopt2/global_skill.py) |

## 先试一项离线检查

在本目录用 Python 3.11 或更高版本执行以下命令。测试只检查合成输入下的分流阈值与文件隔离。

~~~sh
python -B workflow/vision/test_dispatch.py
~~~

真实整板实验需要授权输入、历史记录和对应的 EDA 环境。运行前请核对[复现范围](START.md)和[数据集划分](../datasets/README.md)。

早期七分区试验见[首次分模块设计记录](https://github.com/404-RlO/ClawPCB/blob/27a9e3276c5a4619d52b02fde6af60396ef2c120/claw6/README.md)。该记录对应早期版本，当前设计采用上表中的分工规则。

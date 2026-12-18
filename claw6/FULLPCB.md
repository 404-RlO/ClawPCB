# Claw6 完整 PCB 入口

完整 PCB 新开发题默认使用[局部看图入口](workflow/vision/README.md)，在 [fullopt2 布局评审](workflow/fullopt2/README.md) 上启用。用 workflow/vision/prepare.py 初始化，设计者同时阅读本题 brief.md 与 VISION.md。先比较整体布局，再选案布线，保留通过后优化与历史最佳。原锁定入口用于复现。经验见 [布局复盘](runs/_learning/layout-v1/lessons.md)。

## 工程读取与 Token 检测

后续开发使用 [只读精简视图及统计工具](workflow/context/README.md)。设计者统一通过 brief.py 读取本题工程，先看 task.json。按内容自动建包和复用，无需每次重新压缩。原生 PCB 默认复用几何模板，单件用 --ref 查询，完整标识用 --ids，旧格式用 --expanded。按位号、网络查原生细节，保留原理图、规则、看图与整板验收。总控记录开始时间，用 tokens.py 按本次会话与子线程统计，另存新目录。历史冻结复现仍按原流程。


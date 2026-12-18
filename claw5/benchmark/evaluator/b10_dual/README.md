# B10 双模块协同集束实验

使用 order03/J245L 的保存前工程创建独立副本，逐项比对原生重开后的几何。输入是现有 Claw5 本地 B10 归档、人工参考与嘉立创专业版运行环境。运行需要既有的 order03、order-final、phase2 和项目 .venv。新实验目录必须尚不存在。

在 claw5 根目录执行以下命令，示例用 dual02 以保留 dual01。

```powershell
.\.venv\Scripts\python.exe -B benchmark/evaluator/b10_dual/run_dual.py dual02 --native
.\.venv\Scripts\python.exe -B benchmark/evaluator/b10_dual/balanced.py dual02 --native
.\.venv\Scripts\python.exe -B benchmark/evaluator/b10_dual/compare_dual.py dual02
node benchmark/evaluator/b10_dual/check.cjs benchmark/results/LQ14F/dual02
```

1. run_dual.py 搜索五根线共用的水平通道、LCD 竖向通道、扇出与 U13 片选过孔。compact 对应 K245L，joint 对应 J245L。两组优先比较包含三个 SPI 分支的交叉、控制线转弯和共同并行长度。去掉 --native 只做几何预检。
2. balanced.py 对竖向间距、侧移位置和起点进行第二轮扫描。排除对外投影交叉、重叠等超出原版的方案，验收 T245L。screen.py 可单独对 dual01 试算长斜线替代方案，没有原生验收的试算不会加入最终排名。
3. compare_dual.py 要求所有候选的保存、重开、网表、几何、CAM 证据齐备。检查所有非目标线路不变，以及目标几何与搜索结果一致。生成人工参照、整板质量数据和图示。原版和人工组按实际设计重新测量。
4. check.cjs 通过 Node 的虚拟 DOM 检查静态报告与按钮逻辑。

当前搜索以 B10 真实引脚和避障通道为模板。没有调整引脚映射、器件、网络规则、摄像头数据线和三条共享 SPI 网络。没有从人工组提取路由作为候选。平行度和跨层投影仅衡量视觉几何。即使连通检查通过，仍需单独处理原有丝印问题，不能直接投入生产。

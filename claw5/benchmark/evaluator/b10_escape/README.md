# B10 主控端联合扇出

本机归档位于 benchmark/results/LQ14F/escape02。escape01 保留首次原生编辑器未就绪的失败回执。新运行使用独立目录。项目依赖 .venv、嘉立创专业版 CLI、上一轮 order03、dual01、人工参考 phase2 等本机归档。

从 claw5 根目录执行

```powershell
.\.venv\Scripts\python.exe -B benchmark/evaluator/b10_escape/run_escape.py escape03 --native
.\.venv\Scripts\python.exe -B benchmark/evaluator/b10_escape/review_escape.py escape03
node benchmark/evaluator/b10_escape/check.cjs benchmark/results/LQ14F/escape03
```

省略 --native 可单做几何预检。报告必须有完整的原生凭据。F245L 使用短斜角，S245L 作为直接侧移对照。实际推荐的 F245L 只消除本组的长斜线，整板另有 9 段。

- 只在 T245L 工作副本中替换四根 LCD 控制线和 C_VSYNC、C_PWDN、VDD 指定线段。VDD 保持 9 mil，移除原来局部跨层的两颗过孔。保留其余分支、U13 CS、共享 SPI、摄像头数据、USB、器件、网表和规则。验收逐项对照保存前、重开后的几何。
- U17 区域按固定引脚、通道和焊盘生成避障模板。两种侧移策略分别枚举 798 组和 5 组参数，仅在各自组内筛选。未跨题验证，未把这些坐标设为通用路由器默认值。
- 直移版省转弯，但五线有 4 段至少 3 mm 的连续斜线。F245L 是本轮按用户偏好选定的主方案。平行度、斜线、投影交点和重叠为几何指标，不是信号完整性或时序验证。仍需处理原丝印问题及验证供电、回流与 3D 装配。

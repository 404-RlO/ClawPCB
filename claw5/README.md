# Claw5 · 自动布局与布线对照

[Claw6](../claw6/START.md) 是当前设计流程。Claw5 保留自动布线基线，并提供部分共用验收工具。

用相同的验收清单比较候选。先检查连通性、原生 DRC 和机械限制，再看回流、走线长度、转折和过孔。保留固定摆位对照，才能分辨变化来自摆件还是布线。

| 环节 | 实现 |
| --- | --- |
| 约束与范围 | [布局布线 Skill](skills/pcb-layout-routing/SKILL.md) · [电气约束](docs/pcb-electrical.md) |
| 摆件 | [自动布局](scripts/pcb_autoplace.py) · [候选预筛](scripts/pcb_floorplan.py) |
| 布线 | [B10 路由器](benchmark/evaluator/fresh_route/) · [跨板工具](benchmark/evaluator/portable/) |
| 验收 | [布线质量](scripts/pcb_route_quality.py) · [基准检查](scripts/pcb_accept.py) · [回读审查](scripts/pcb_review.py) |

使用 Python 3.11 和装有 NumPy、Shapely 的环境，从此目录运行离线测试。J/K 题库清单未公开，依赖它的测试在缺少清单时跳过。实板流程还需要匹配的 EDA 环境、授权输入和原始验收记录。

~~~powershell
python -B -m unittest discover -s tests
~~~

[实测结果](../experiments/README.md) · [共享题库说明](../datasets/README.md) · [Claw6 整板流程](../claw6/START.md)

部分工作流源自 [John-owo/pcb-agent-workflow](https://github.com/John-owo/pcb-agent-workflow)。保留上游 [MIT 许可](LICENSE) 和 [第三方说明](NOTICE)。本目录仅包含选取的研究代码和文档，未附上游样例板及库文件。

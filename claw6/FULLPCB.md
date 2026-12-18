# Claw6 整板训练主入口

所有新训练从原理图和原始硬件约束开始。固定布局布线仅可作为单独指定的专项对照。不得混入整板成绩。缺原理图的题记录阻塞，禁止回退。新设计不设返修轮数上限，允许整板重排，批量和历史最佳保护另行保留。旧版 AGENTS.md 及 workflow/README.md 为历史审计锁的一部分，当前约定见 [AGENTS.override.md](AGENTS.override.md)。

> 以下操作适用于具备授权题库及全部历史证据的本地环境。公开版提供[题库统计](../datasets/README.md)和[离线检查](START.md)。

## 逐板评价

先查 171 题逐板评价（本地 `benchmarks/audit-171/index.html`） 或 优先训练清单（本地 `benchmarks/audit-171/优先训练.csv`）。每题的评价位于 `benchmarks/audit-171/pair/cases/<ID>/评价.json` 和同目录 Markdown。新批次从已校验的记录读取摘要并写入 batch.json 的 inputReviews，仅限总控。版本不符时重新核对，不把原始审查信息发给盲测设计者。取消未连接豁免后有三道题出现飞线，已从该轮候选中排除。审查清册涵盖诊断题，实际训练还需按开发分组和历史使用情况筛选。

## 总控操作

1. 先在 claw6 根目录核对 合并开发清单（本地 `benchmarks/fullpcb-v2/index.html`） 和来源仓库并去重。运行 node workflow/flow.cjs audit、node workflow/iterate/flow.cjs verify，用同级 claw5/.venv/Scripts/python.exe -B 运行 workflow/fullopt2/learn.py audit、workflow/fullopt2/test_layout.py 和 workflow/fullopt2/test_global.py。
2. 只在授权批次用上述 Python 运行 workflow/vision/prepare.py 批名 题号...。它导出每题盲输入、锁定分工及紧凑经验。核心、扩展、待复核和参考板修复诊断分开，待复核只做诊断。总控环境设置 CLAW6_BATCH 为批名，运行 workflow/fullopt2/watch.py。禁止将题库清单、参考、标签或其他题目录发给设计者。
3. 按 [分工与独立终审](workflow/vision/DISPATCH.md) 分配。按 [视觉流程](workflow/vision/README.md) 和 [题目说明](workflow/fullopt2/brief.md) 执行。先实看全部原理图，绑定原理图摘要和电路分析，默认比较三套候选且至少有两套可行的实质不同方案。禁止代码挑坐标或生成路径，主设计师负责选案、全局与跨区。保留锁定件和原规则。
4. [整板流程](workflow/fullopt2/README.md) 采用 R0、R1 依次递增。首个清零版本后继续质量优化，允许回退，局部无解时评估重新规划。保留单板 60 分钟墙钟保护，按实际收益和证据停止。终审独立，替换候选后须重审。总控运行 workflow/fullopt2/seal.py 核对完整批次，封存最佳、全部回执与整板技能。中断保留在分母，不得伪造优化结果。未能达到封存条件时单列阻塞。
5. [全局经验](workflow/fullopt2/global_skill.py) 只从完整流程的封存数据演化，采用已有六板布局复盘冷启动。保留上限为活跃八条、含候选十六条，单题两条合计最多二百四十字符。历史固定布线经验不混入。读工程时沿用 [上下文工具](workflow/context/README.md)。

## 历史口径

前 44 板与新增 42 板均为固定布局，见 核对表（本地 `runs/evnotes/training-scope.md`）。只有完整题库开发题可作为本入口的新题。旧系列剩余 59 不代表整板可训练题数。


## 补图与新增来源

增量题包（本地 `benchmarks/fullpcb-v2/README.md`） 与原包共用训练入口。新板使用 N 系列号，补图题沿用原号。只有两版开发清单中的盲包可派发。参考板补铜或复开任一阶段有飞线即排除，零飞线但有 DRC 错误的题保留在修复诊断组。待布局空板本身应有飞线。不得向设计者开放 intake-v2、参考档、审计数据或查图包。新题采用相同原理图设计流程，沿用原难度或按焊盘数粗分，分工另按实际板级指标选择。统计时记录同源项目，两道多端连接题使用了相同源板，不可当作两个独立电路。review 和 repair 只诊断，不写入全局技能。旧题追查见补图索引（本地 `benchmarks/fullpcb-v2/original-dev.csv`）。

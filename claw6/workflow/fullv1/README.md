# Claw6 fullv1 · fullstudy01

独立适配，不更改原项目、v2 或测试集。以下路径从 Claw6 根开始。设计者只取得自己的 runs/fullstudy01/板号 盲输入、冻结的提示及分工，绝不能进入 reference 和 evaluation。此批已封存，禁止再分发封存后的整目录。

1. 由总控运行 node workflow/flow.cjs audit、node workflow/iterate/flow.cjs verify，进入 benchmarks/fullpcb-v1 用同级 claw5/.venv/Scripts/python.exe -B tools/bench.py verify。按名单逐题运行 bench.py export 题号 ../../runs/fullstudy01/题号/input。init.cjs 专用于首次初始化这六道开发题，拒绝复用系列，先检查原 main 谱系。当前原始快照与 SHA 在 batch.json。通用经验只迁移双层中已提高优先级的统计，四层从空计数开始。以后续批次需独立新命名，先用 next.cjs 校验前序指纹、源板去重及筛选经验。该检查不启动任何实验。
2. 设计协议见 brief.md。draw.py 用 KiCad 自带 Python。只转录显式几何，位号不改可见性，翻面焊盘层以实际 PCB 的 IsOnLayer 和 Gerber 为准，pads.json 的 GetLayerName 对翻面 SMD 可能返回误导值。局检使用独立标签，R0 至 R5 新目录排他创建，原件不变。单个创作文件只归一个写入者，主 Agent 只在交稿后合板。每次提交前保存检查图。独立问题记录和签收由各一级负责。
3. grade.py 和 watch.py 用同级 claw5 虚拟环境 Python -B。grade.py 参数为 题号/R编号，watch.py 串行排队直到全批 freeze。调用原 bench.py 复开及 v2 cam.py，metrics.py 在 KiCad Python 下提取坐标和中心探针，ground.py 来自既有只读诊断逻辑。未改 v2 判据。缺少完整证据不得判通过。停止和逐轮审查保存为 stop.md 和 R编号-review.md。候选机械与接口人工复查登记在 review.json，接口为可见分区交接，无法从 DRC 可靠判断的电气质量不作为自动通过。
4. freeze.py compare 要求每题 stop.md、交接、回执和原始盲输入可核验，先冻结再提取授权六题参考到隔离复核位置。diagnose.py 仅额外禁用光圈宏重导，不取代默认 CAM。projection.py、render.py 仅用于统计和图示。close.cjs close 调用原 policy.summarize 生成一次性学习库，不学习参考稿。node workflow/fullv1/close.cjs audit 重算并比对。audit.py 复核已冻结文件、图片和独立参考证据。用 tokens.py 仅统计本任务父子线程元数据与用量。report.py 生成报告与本地看板。无生产放行功能。


# Claw6 多轮设计与评测冻结版

2026-12-16 · claw6-iterate-v2 · [主 Agent 提示词](lead.md) · [固定布局子任务](agent.md) · [版本清单](release.json) · [检查记录](validation.md)

每题从空白输入提交 R0，再允许最多 5 轮整板修改。一次真实合板算一次提交。版内局部检查另记，首次提交失败保留原成绩。设计由主 Agent 和真实子 Agent 完成。命令只管理版本、转录已经指定的几何和检验结果。禁止参考解、旧成品起稿、批量脚本选点、自动寻路和调用 Claw5 求解器。

## 跨板学习与对照

[保留的 v1.1](../versions/claw6-iterate-v1.1.zip) 版本锁 SHA-256 为 `91a3ab8b01b52892df0893ac07d536fb655c2dd7157aca0624c0b5405572d74a`。解压至独立目录，设置 CLAW5_HOME 后执行 verify。v2 沿用同一题库、评分和返修上限。开发测试默认采用 learn，每批使用独立名字，系列名默认 main。普通 K 题固定布局，明确要求重排时用 K13R 一类的选择符，后续 begin、stop 等命令仍用 K13，附原有重排申请。每批可混合题型，报告分开。新批次禁止重复使用同一系列见过的源板，包括切换 A 和 R 的情况。

~~~powershell
$flow = (Resolve-Path workflow/iterate/flow.cjs).Path
node $flow init study01 learn J01,J04,K07,K10
# 对每题按下文 begin、设计、submit、返修或 stop
node $flow audit study01
node $flow init study02 learn J03,J05,K05,K12
# 另用独立设计上下文跑同一名单的无提示对照
node $flow init plain02 control J03,J05,K05,K12
# 两批均结束后比较
node $flow compare study02 plain02
~~~

1. 只接受开发题。独立研究系列可在 learn 的题号列表后加一个小写系列名。安排盲测时，控制组与学习组使用相同模型、人数、预算和名单，各自从空板开始。control 不产生经验。full、standard、derived 继续使用冻结模式，均不读写学习系列。保留题和练习题不参加学习。
2. 同批均从批前快照读取。主 Agent 在 begin 后先看本题工作目录内的 experience.md（若有），逐项核对约束，把适用的预防措施落实到分区、通道与检查步骤。三种适配器在 brief 时自动将相同提示写入任务。只向设计者提供本题信息，禁止向其分发学习后台、批次文件或来源板信息。
3. 最后一题 stop 或提交 R5 时自动复核原始证据并生成 final.json；学习组另生成 lessons.md。R0 通过后如不再返修，仍需按原流程 stop。不能提前结束、丢弃失败题或把单纯 submit 当成结案。若发布被中断，用 final 复核并补齐同一份结果。下一批 init 会重新审计此前各批，未结束或证据变动均被拒绝。不要手工维护经验文件。
4. 按任务类型与层数累计。只把已结束且有原生回执的板用于学习。检查完整飞线、铜面开短路和漏探针、地岛、交接、原生错误和丝印警告，也记录通过首稿的交接与局检表现。每轮与实际 base 比较。修复必须消除对应问题、通过、不引入其他问题、最终保留效果且没有通过后退步。每板每种策略仅计一次。净成功数为正时才推荐这种返修方式。
5. 每板最多三条建议，先按电气风险、历次出现和修复情况排序，再按后续首稿结果调整。两块不同后续板均通过且未复发、正向次数占优时提高优先级。复发至少两次且超过正向次数时暂停该提示。计数反映提示下发后的结果，不能证明设计者采纳或因果关系。按固定检查项和动作库学习选择与排序，不从自由文本复制策略，不训练模型或自动改写代码。
6. compare 按同一题序和题型核对，给出首稿胜负、末稿、返修轮次、退步、耗时和未完成项。真实性能提升需要新板配对实验。未完成项保留在分母。系列索引在 runs/_learning 下，按顺序创建批次。板内可并行，切勿并发初始化同一系列。哈希审计用于检测漂移，不能代替文件权限和独立上下文。

## v1.1 输入兼容修订

保留 v1 的题库、计轮、门禁、判据与阈值。新批次用 v1.1 的独立指纹。[v1 快照](../versions/claw6-iterate-v1.zip) 只含原工作流及其版本锁。需要复核旧版时解压到独立目录，设置 CLAW5_HOME 指向原基准目录并在解压根目录执行 verify，不在现有目录覆盖文件。旧失败仍保留。先前验证记录和 controls.json 仅对应 v1。

K 组重排适配器按原始封装 UUID 关联读取、局部导出与重开。多个无焊盘标志共用 REF** 时按 UUID 排序，展开为 LOGO_1、LOGO_2 等独立键。单标志仍为 LOGO，安装孔仍按 MH 编号。原申请 fixed、permanent 中的 LOGO 或其别名代表整组。不要改原板位号。重复 UUID、冲突别名和无法区分的带焊盘占位符会被拒绝。A 类保持原固定布局。Node 18 复制输入、工具与快照时只访问指定树内的普通文件和目录，拒绝链接与覆盖。

在独立初始化的 K19R 工作目录内，设置 CLAW5_HOME 后用 KiCad Python -B 执行 [K19 回归](test_k19.py)，验证原库存、逆序、单标志、别名、冲突拒绝、全板及固定件子集保存重开。测试不计成绩。

## 测试集与分母

| 批次参数 | 数量 | 范围 |
|---|---:|---|
| full | 189 | J 6、K 24、L 8、D 16、P 135。开发 145、保留 42、练习 2 |
| standard | 30 | 原有 J、K 子集。与 full 重叠，不能重复相加 |
| derived | 13 | 双层 K 开发题的独立重排实验，仅用于研究 |

full 中 A 类 183 题锁定布局，仅允许走线和贯穿孔。B 类 6 题是 J 组布局加布线。derived 采用 R 类，允许符合题设的重排。原国赛 B10 和 28 项验收继续维护在[原流程](../README.md)。不同任务、参考质量、练习与保留题不得混成一个盲测通过率。开发题可能已见，不能宣称全部是新题。题库登记覆盖面不等于所有输入都可处理。

## 启动

在 claw6 根目录运行。使用本机 Node、同级 claw5 的 KiCad 10.0.8、基准虚拟环境与评测器。启动检查会复算锁文件关联的工作流、提示词、评测脚本、题库清单、关键工具指纹与运行库版本。原始资料和历史分数只读。新批次名 2 至 18 位小写英数或下划线，以字母开头。以下命令是操作示例，不会自动启动批测。

~~~powershell
$flow = (Resolve-Path workflow/iterate/flow.cjs).Path
node $flow verify
node workflow/iterate/test.cjs
node $flow init eval01 full
node $flow audit eval01
~~~

init 一次锁定分母，仅读清单。评测负责人按 batch.json 顺序维护各题，单题一个独立上下文。不向设计者展示分级、质量、参考、后台文件或其他题历史。开始开发或练习题用 `node $flow begin eval01 题号`。正式测保留题时由评测负责人在隔离的评测阶段把 begin 换为 begin-heldout，后续返修也使用同一个入口。普通 begin 拒绝保留题。版本锁覆盖所有阶段，保留题不能用于调参。

每次 begin 输出工作目录 W。批次记录位于 runs/批次名/题号/R序号，工程位于独立 runs/批次名_小写题号_序号/work/题号。R 类目录名题号后加 r，工作目录题号后加 R。每轮使用独立文件夹。不要在批次账本目录内另存报告或申请文件。KiCad 人工查看请用副本，保持证据原样。

## A · 固定布局

1. 主 Agent 查看 W/input、survey.json、before.svg，在 W/plan.json 填写 purpose、risks 和 roles。每个角色写 task 和 nets。保留一个 lead 和至少一个子角色。给每个有名网唯一负责人，单焊盘和交给原铺铜的网络也要分配。W/plan.template.json 的 netsToAssign 仅提示清单。所有坐标与尺寸用绝对毫米。不得移动器件、改板框、改规则、改文字或修改原铜区。
2. 在根目录执行 `node $flow brief eval01 题号`。主 Agent 先手写 W/modules/lead.json，按[格式](agent.md)交稿。用下列命令检查、看图、封存。把 lead 换成对应角色名即可用于子 Agent。
3. lead 封存后才派发 W/tasks/角色.md、相应输入、public.json 和局部命令。每个角色只编辑自己的模块。每种几何留一份分区检查与 after.svg。局检的缺网可能来自未合入的其他区域，违规需要复核后记录。seal 表示封存，不表示局部或全板通过。交接失败也不要删证据。

~~~powershell
node $flow check eval01 题号 lead
node $flow seal eval01 题号 lead
~~~

## B · J 布局布线

begin 已执行 init。在 W 按[首次布局布线](../first/README.md)填写 plan.json。先在根目录保存 `$first = (Resolve-Path workflow/first/first.cjs).Path`，然后在 W 执行 `node $first plan 题号` 和 `node $first brief 题号`。按原题规则派发、看图和交回角色文件。J 的本区工具不自动记录检查次数，汇总显示 null，人工另记。题目只验收原生允许的摆位、角度和走线。A、B 的丝印警告只记录，禁止越权修饰评分输入。

## R · 双层 K 开发重排

独立建立 derived 批次。首稿用 `node $flow begin 研究批次 题号 首稿申请.json`。首稿申请包含 mode 为 first，board 为[原题配置](../preflight/README.md)完整对象，frames 为可动件初始角映射。原题 case、不可动件、孔、原点和外框固定。由 [intake](../intake/README.md) 核对输入，按原来的 plan、preview、brief、角色 check、看图、seal 或 record-failure 操作。R 类局检含地铜，提交后补做整板地铜复核。带独立规则文件的 R 题强制复查原规则。残余铜输入被拦截时保留原因。

## 三种任务共用的提交与返修

所有角色交回后，主 Agent 在 W/owners.json 中登记实际参与者，键为 lead 和每个角色，值为姓名或运行标识。继承稿标出原负责人。暂停写入，从 claw6 根目录统一提交。不要再单独运行旧适配器的 freeze、grade 或 measure。每版已有一次性提交标记，禁止同一轮再次合板。

~~~powershell
node $flow submit eval01 题号
node $flow status eval01 题号
~~~

检查结果在 W/grade 或 W/grade01，原始规则复查在 W/rule-check，适用时有 plane-final.json 和 tie-notes.json。只把自己版本的必要 DRC 项、接口、铜面和图反馈给设计者，不分发可能含参考指标的 grade.json。评测器用同级 claw5 的 pack、grade、原生读取和铜面分析，未接入布局布线求解器。

按[主 Agent 决策表](lead.md)选择修改范围。在账本外新建申请文件。下面表示从 R0 只重开 bus 角色。要替换成当前板的真实角色、错误和证据。

~~~json
{
  "mode": "local",
  "base": 0,
  "roles": ["bus"],
  "why": "本区端点仍有一项未连接",
  "evidence": "R0 grade/candidate/reopen.json 的 unconnected_items",
  "goal": "接通该端点，保留原公共走线"
}
~~~

- 再次执行 `node $flow begin eval01 题号 申请文件.json`，新目录只继承本题已核验基版的计划与模块，不继承成绩或签收。重新分工、派单、复查全部模块，更新 owners.json 并 submit。local 限单个角色和相同计划。interface 需含 lead 和受影响角色，保留主件与初始角。replan 需含 lead，允许重定分工，列明所有增删改角色。R 类重定初始角可附 frames。A 类即使 replan 仍不能动器件。未授权模块哈希必须相同。
- R 类电气稳定后可以申请 silk，roles 仅填 silk。只适用于没有额外 dru 的派生板。看 labels.json 和前后面 SVG，单个负责人给出 moves.json，键为本版文字 ID，值为新原点 [x,y]，单位绝对毫米。owners.json 仅有 silk。每轮从指定基版改动，未列字段保持原样。保留文字、字号、可见性、锁与层。复核两面铜、阻焊、板框、镀孔和非镀孔的实际流，忽略生成时间。原始跨网铜不会因丝印编辑获豁免。
- 回退必须在下一次申请指定已提交的 base，仍占一个新轮次。转回电气设计应从电气快照开始。提交后不能替换模块。中断、证据不齐或适配器不支持时用 stop 记录原因，保留失败材料，禁止重新起稿替换。未用完预算可主动结束，R5 后禁止继续。

~~~powershell
node $flow stop eval01 题号 "按实际情况填写结束原因"
node $flow audit eval01
node $flow report eval01 runs/eval01-progress01.json
node $flow final eval01
~~~

report 可省略输出文件以打印 JSON。文件名必须是新名字。final 只在所有题均结束后写入唯一 final.json。audit 重新核对版本、全体分母、每轮哈希、分工与验收，已封档时对照 final.json。

## 如何看结果

通过指保守的基础连通复核。核对原规则、题型与提交、完整飞线、原生重铺与重开、排除项、机械及接口检查、实际铜层和钻孔。跨网铜、缺探针、错误与缺证据不计通过。D、P 的原评测器比较结论单列，既有违规不自动豁免。警告分类型记录。原生规则复查、自动结论和人工解释分开，所有结果 release 为 false。

分组报告中的 R0、R1、R3、R5 是对应预算内至少通过一次的题数，final 是最后实际版本通过的题数。除以同组 total 得到比率。firstPass 为首次通过的轮号，regressions 记录从通过转为失败的轮次。PENDING、ACTIVE、REVIEW 仍未结束，INCOMPLETE 为未取得完整提交或中断，保留在分母。未结束批次仅报告进度。时间为 begin 至 submit 完成计量的墙钟时间之和，不代表模型用时、费用或中断时长。局检按有记录的不同几何版本计数。

这是文件哈希和权限约定构成的审计流程，不是外部签名或进程隔离。独立上下文、真实分工、提示词分发与不读答案由评测负责人执行。不能由零飞线推断回流、阻抗、丝印可读性、具体电路功能、3D 装配或生产放行。

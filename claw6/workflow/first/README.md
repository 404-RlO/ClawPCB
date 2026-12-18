# Claw6 首次整板设计

[主 Agent 固定模式与提示词](lead.md) · [模块提示词](principles.md) · [两板规划对照](../../runs/plan01/README.md) · [历史三板](../../runs/blind01/README.md)

## 适用范围

电路理解和全局布局在一次规划中完成。主 Agent 读本板网表、器件、封装和限制，决定全部功能分区、主件和交界。子 Agent 直接画分配的模块，主 Agent 画公共线。程序提取事实、核查选择、转换坐标、合并、渲染和验收。脚本不调用模型，不选择器件位置或路线。

当前命令支持同级 Claw5 的 LQ16 **J 组开发题**。输入为未摆放、未布线的 KiCad 练习板和 task.json。板框左上为原点，x 向右，y 向下，单位 mil。顶面 0° 或 180°，双层或四层，直线和贯穿孔。安装孔锁定、包络、宽度与间距规则属于该题组。不能把 TP 位号规则带到其他来源。

其他来源先接入板级适配，核对焊盘几何、层叠、坐标系、机械锁定、禁布与原生读写。嘉立创 B10 继续使用[原工作流](../README.md)及单独的 28 项验收。已布局去线题与从零布局题分开统计。不得读参考成品、泄露保留题或向外部发送输入。

## 新题入口

在 claw6 根目录用 PowerShell 执行。以下只示范 J 组命令，换题时替换题号与全新实验名。需要 Node.js、PowerShell、同级 claw5 虚拟环境和 KiCad 10。可用 CLAW5_HOME 指定本机工具路径。脚本失败时先检查原始输出。

~~~powershell
node workflow/flow.cjs audit
$flow = (Resolve-Path workflow/first/first.cjs).Path
$id = 'J02'
$case = New-Item -ItemType Directory "runs/plan02/work/$id" -ErrorAction Stop
Set-Location $case.FullName
node $flow init $id
Copy-Item plan.template.json plan.json -ErrorAction Stop
~~~

init 只用空目录。按锁定开发题清单提取输入。graph.json 包含网表、度数和理论连接量，survey.json 提供逐脚网络、局部坐标、封装包络、安装锁定与空脚。plan.template.json 仅预填已知事实。旧版未派单目录缺少这两份文件可用 node $flow survey $id 补提取。已归档实验保持原样。

按 [lead.md](lead.md) 形成 plan.json。以下均为字段格式说明，真实值按本板填写。

| 字段 | 值 |
|---|---|
| method，purpose，strategy，risks | 固定 lead-v1，功能描述，全局布局理由，不确定项字符串数组 |
| nets，stack | 每个有名网络对应 [用途,布线要求]，每个物理层一个职责说明 |
| flows | 关键路径数组。每项含 name、path、return、rule。path 为按顺序排列的“位号.脚号”数组，相邻节点同网或同器件。return 为回流检查点数组 |
| anchor，terminals | 主件位号到 [x,y,角度] 的映射。每个主件有网脚到接线角色名的映射 |
| roles | 英文角色名到 {refs,nets,boxes,task}。依次为独占位号数组、可写网名数组、可放件矩形数组和任务说明。矩形顺序为 [左,上,右,下]。lead 为保留角色 |
| ports | 每个交接点写 [网名,甲方,乙方,层,x,y,最小线宽]，双方在此落同网折线顶点，或以同网贯穿孔连到指定层 |
| corridors | 每条预留通道写 [网名,层,矩形,预留宽度,用途]。进出方向及走线边界另写进 task |

~~~powershell
node $flow plan $id
# 主 Agent 查阅 plan.md、plan.svg，确认后派单
node $flow brief $id
# 真实派发 tasks/*.md，登记 owners.json，完成各自局部设计与检查
node $flow freeze $id
node $flow grade $id
node $flow audit $id
~~~

- plan 核查所有网络、器件与主件焊盘归属，脚号和路径邻接，层、区域、接口冲突以及跨区各方能否通过交接点连成一组。人工仍须检查功能解释、引脚内部关系、通道能否实际通行和回流质量。
- brief 复查计划并绑定任务和输入哈希。owners.json 用 lead 与每个角色名作键，值填实际参与者名称。模块格式见 [principles.md](principles.md)。主 Agent 在 modules/lead.json 写公共铜线与孔，place 为空对象。以各自任务中的路径运行 view.cjs 并实际看图。检查器识别器件越区、网络越权、接口顶点偏移及线宽不足。文字约定的出口方向和全段走线范围仍要看图复核。
- freeze 先建独占 first 目录，封存任务、负责人、输入与首次模块，再合并。阶段性告警保存在 first/submission.json，不得在看到整板后替换首稿。grade 用原始输入回放已提交的几何，执行 KiCad 铺铜、保存与重开，核对 Gerber 和钻孔，再用 BuildConnectivity 和 GetUnconnectedCount(False) 统计完整飞线。工具故障可保留失败目录，用 node $flow grade $id retry01 复测同一首稿。已有 score.json 禁止再计分。
- audit 只读核对已存证据和哈希，并重建首稿比对。CONNECTED_REVIEW 表示题设的机械、基础连通及铜面检查通过，尚未生产放行。分开检查接口、局部提示、完整警告、装配和实测。哈希用于发现漂移，不构成外部签名。

## 复验

在 claw6 根目录执行 node workflow/first/test.cjs 和 node workflow/first/planning.test.cjs。前者覆盖历史首轮，后者覆盖统一规划、异常输入、两板回放和交互页。copper.py 从已核对的 Gerber 与镀孔导出显示数据。report.cjs 对应 blind01，compare.cjs 对应本次 plan01 的两块双层板。对照页为只读快照，不覆盖已有 index.html。通用规划流程不依赖这两个演示页面。


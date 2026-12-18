# Claw6 用量与工程读取

Python 3.11+，主功能只用标准库。工具按需运行，不启动设计、不改工程、不改评测器。不向子 Agent 分发会话记录、其他板信息或后台报告。用完整板既有流程要求的原理图、任务说明、经验提示、看图和检查步骤继续工作。

## 总控统计

从 Claw6 根目录运行。--thread 可以重复，也可显式传一个或多个本地 rollout JSONL 文件。只传当前会话时去掉 --children。自动发现子线程时只查本地会话头部的父子关系，正文限选中线程。--since 和 --until 按 token_count 回执时间截取，区间左闭右开，必须带时区。长会话应在开始前单独记下起点，结束时统计，避免纳入其他任务。--out 只接受新目录，重复快照换名，不会后台轮询。

~~~powershell
$start = (Get-Date).ToUniversalTime().ToString('o')
# 任务结束后，在同一终端使用记录的起点，或显式传入时间字符串
python -B workflow/context/tokens.py --thread $env:CODEX_THREAD_ID --children --since $start --out runs/mybatch_usage01
~~~

- summary.json 包含会话、汇总、按输入来源或本次动作分组的两个独立视角，二者不能相加。agents.csv 每线程一行，requests.csv 每个变化的累计计数一行。只保留计数、标识、时间和分类，不导出代码、聊天原文、图像或推理内容。
- input 包含 cached。uncached_io = input − cached + output，total = input + output。io_ex_first_input 额外扣掉每线程第一次请求的未缓存输入，保留输出。截取时间窗不会把窗口内第一条误作线程第一条。三种口径都不等于账单。
- action 是本次发出的工具类型，incoming 是本次收到的上轮工具反馈。按文件名和命令模式粗分 board、other_read、edit、check、image、coordination 等。混合命令、别名或一条命令既写又检查时分类可能不完整。图像数仅统计可见的 input_image 块。看图后请求的用量包含上下文和生成，不能作为图片单独计费。
- context_delta = 本轮输入 − 前轮输入 − 前轮输出，仅估算上下文净增。首轮、合并回执、压缩或负增长时不硬算。warnings 记录上下文收缩、缺样、末尾未完成事件等。combined 表示一次累计差值与最后单次计数不同，此时 requests 只代表有效采样次数。重复计数跳过，倒退或不自洽则报错。运行中最后一个请求可能尚未落盘。

## 设计者读取

在授权的本板工作目录运行，下面以 runs/批次/题号 为例。只把脚本入口和本题允许访问的文件交给设计者。使用原文件路径即可。每次按当前内容校验 SHA-256，自动复用已经生成的数据，不改原件。

~~~powershell
$b = '../../../workflow/context/brief.py'
python -B $b input/task.json
python -B $b input/task.json --ref U1 --ids
python -B $b input/task.json --net GND
python -B $b R0/pads.json --ref U1 --ref C1
python -B $b input/board.kicad_pcb --stats
python -B $b input/board.kicad_pcb --board
python -B $b input/board.kicad_pcb --ref U1
~~~

用 task.json 中的 pcb 字段替换示例文件名。默认先读任务表，明确器件、网络和限制，再读原生板框、区域、工程规则和涉及的封装。task 的边界框不代表实际切口，临时摆位不代表设计意图，pads.json 只是给定版本的焊盘表。原始 .kicad_pro、.kicad_dru、原理图与完整 DRC 仍是依据。跨区走线或障碍检查不能仅凭局部摘要。不得通过本工具越过盲测和分区隔离。

- fullpcb-v1 默认按列去重，重复封装名使用从 0 开始的表索引。仅将器件和焊盘 UUID 留在原文件按需查，--ids 直接展示。保留字段名、值、单位、坐标、朝向、面、锁定、空网、同名焊盘及原顺序。对旧版位置数组，仅在含引脚号的全部几何数据完全相等时复用模式，网络按原序独立保存。
- --ref 与 --net 精确匹配，可重复，多个条件取并集。器件表返回命中器件的所有焊盘，survey.json 按焊盘匹配。过滤结果标记 scope，不可替代整板检查。未知字段保留，未知结构只允许完整读取。
- .kicad_pcb 默认按实际几何去重，原始工程不变。--board 只列封装之外的所有对象（含线、孔、铜区和板框），--ref 返回整个指定封装，包括封装自带禁布区。两者不能单独代表完整板。
- --stats 显示来源指纹、格式、缓存状态和字节数，不输出设计正文。--tokens 使用可选 tiktoken 的 o200k_base 估算文本，首次使用需本地缓存或下载公开词表，不发送工程。不要把估算当成会话实测。若源文件本身很短，头部开销可能超过节省量。

## 原生 KiCad 几何视图

整板视图是给 AI 阅读的格式，不是可以直接保存进 KiCad 的板文件。除首行 JSON 来源标识之外，板级记录按原顺序保留，封装以定义和实例表达。只读单个封装时用 --ref，直接返回展开的原生表达式。

- @style 定义相同的尺寸、层、钻孔、描边等连续属性。@geometry 存储连续的封装图形及焊盘记录，一件器件可能有多组。@type 保留其余封装结构，包括锁定、层、模型和封装内区域。实际内容完全相同才共用，名称相同也不保证复用。
- @use 对应一件器件。按照 @type 展开，先把 (@G I) 替换为第 I 组几何，再代入 @sN 样式。最后从左到右为每种占位符分别消耗同名列表的下一项。@net 只对实际出现的 net 字段计数，无网络字段的焊盘不消耗值。重复引脚不按脚号合并。引号内文字始终是原文。不要猜位号或网络对应关系，不确定时用 --ref 查看完整实例。
- 默认仅将独立且不重复的封装内 UUID 标成 @id。--ids 在去重格式中附上这些 UUID，可还原完整原生词元。--expanded 输出上一版逐对象展开的文本，仍带来源头。格式使用保留标记，遇到冲突的未加引号标记会回退整板原文词元。
- 首次建包先展开核验，通过才发布。verify.py 另从输出正文重建，检查 --ids 和 --expanded 全词元相等、默认输出仅允许 UUID 占位。回归数据见 [六板对照](../../runs/context02/README.md)。

## 一次生成，多次读取

JSON 沿用 claw6-brief-v1，原生 PCB 自动切换到 claw6-pcb-v2。首次读源文件时自动生成；之后整表、不同位号、不同网络、--ids 与 --board 均查询同一份数据。复制到新批次或改名后，只要文件内容和输入类型相同就能复用。首次只查询一个元件也会在本地构建全文件数据，只输出该元件。主 Agent 与子 Agent 各自仍须拥有本次源文件的读取权限，不能直接浏览或派发缓存目录。开发与保留批次需要物理隔离时，用 CLAW6_BRIEF_CACHE 指定各自可写的独立私有目录。

默认存放在 Claw6 根目录的 .local/brief-cache 下，按格式版本、摘要前缀、源文件 SHA-256 和类型索引。每个 .jsonl 文件只有两行。首行为版本、输入类型、源摘要和载荷摘要，第二行为 JSON 数据。JSON 输入保留完整列和 UUID，原生板存放样式、几何、结构与实例。格式变更时按输入类型升级 brief_cache.py 或 pcb_geometry.py 的 FORMAT。文件包含工程数据，仅供本地使用。旧内容版本保留，可复用；删除缓存不影响原件。

--stats 中 built 表示首次构建或重建，hit 表示直接复用。并发冷读使用进程锁和原子替换，损坏自动重建。目录不可写且未命中时会提示 memory，仅在内存生成。缺失原文件会报错，不能以缓存代替源文件。缓存节约重复解析和构建，模型重新读取同一段输出仍可能消耗 Token。

## 回归

~~~powershell
python -B -m unittest discover -s workflow/context
python -B workflow/context/verify.py runs/fullstudy02/P096/input/task.json runs/fullstudy02/P096/R0/pads.json
~~~

verify.py 只读显式指定文件。JSON 展开后逐字段比较，数组顺序和数值字面量不变，默认版仅允许 fullpcb-v1 的两类 UUID 按需读取，--ids 版本全字段比较。PCB 检查原生词元序列。验证还会复查原文件未改。控制侧历史结果见 ../../runs/context01/README.md。

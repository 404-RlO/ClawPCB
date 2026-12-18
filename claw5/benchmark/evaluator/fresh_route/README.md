# B10 從空白銅層開始佈線

## 晶振接地圍欄

若要把護線、地孔及底層出口的預留提前到佈局，按[佈局與佈線聯合試驗](../../../docs/pcb-crystal-placement.md)先執行 `b10_autoplace.py --regions ... --crystal-fence ... --native`。同一份圍欄設定須傳給佈線器。由 `clock-search.json` 和 `placement.json` 核對入選的晶振組、預留通道與實際佈局。原生重開後可用 `xtal_compare.py` 比較兩個已佈線目錄，用 `crystal_view.py --openings` 檢視護線兩端的實際開口。

使用通過原生重開的未佈線批次。保留 v1 電氣約束和原始整板驗收門檻，另加[圍欄與主地面檢查](../../../docs/pcb-electrical.md)。每次輸出到新目錄。佈線衝突未清零、晶振局部檢查失敗或原生回執不全，均不得當成成功候選。

```powershell
$py = '.venv/Scripts/python.exe'
$fr = 'benchmark/evaluator/fresh_route'
$base = 'benchmark/results/LQ14F'
$cfg = 'benchmark/constraints/LQ14F-B10'
$argsB10 = @('--placement','regions03','--electrical',"$cfg.electrical.json",'--crystal-fence',"$cfg-fence-alt.json",'--return-aware','--co-plan','staged','--rounds',1,'--seeds',246,'--via-cost',2240)
& $py -B "$fr/pipeline.py" crystalTrialA @argsB10
& $py -B "$fr/pipeline.py" crystalTrialB @argsB10 --congestion-ramp 20
```

檢查批次的 `stop.json`。若為 `PAUSED_BUDGET`，整板仍有品質差距。若已有 `strict` 成品，可用下列命令重算驗收與生成三板對照。對照用 H0 僅在實驗後讀取。檢視圖以保護區周邊所有地孔計數，圍欄孔數以 `isolation.json` 在護線上實際量得的數量為準。

```powershell
$batch = 'crystalTrialA'
& $py -B scripts/pcb_accept.py "$base/$batch" "$cfg-acceptance.json"
& $py -B "$fr/crystal_view.py" "$base/crystalCompare" "$base/ground02/H0" "$base/regionsRoute06/strict" "$base/$batch/strict"
```

各批次 `reference-lanes.json` 與 `crystal-rails.json` 記載預留位置。`K246L-fence/` 保留新增圍欄之前的自動走線及孔位規劃。計畫中的 `PARTIAL` 表示未完全符合偏好的 2.2 mm 放孔間距或端點偏好，最終硬限制按重鋪後的實際實體焊盤、孔位與銅面檢查。不得把規劃值當作驗收值。

可用 `--electrical benchmark/constraints/LQ14F-B10.electrical.json` 啟用兩組晶振保護，詳見[電氣約束格式與驗收](../../../docs/pcb-electrical.md)。

## 以自動佈局為輸入

指定 `--placement` 後，輸入為同一 LQ14F 結果目錄下的佈局批次。例如 `regions03` 使用交換 USB 位置的第二版。保留佈局結果的所有座標、方向和鎖定，允許重排位號。每次使用新的批次名。

```powershell
$py = '.venv/Scripts/python.exe'
$fr = 'benchmark/evaluator/fresh_route'
$cfg = 'benchmark/constraints/LQ14F-B10.electrical.json'
$opts = @('--placement','regions03','--electrical',$cfg,'--rounds',1,'--seeds',246,'--via-cost',2240)
& $py -B "$fr/pipeline.py" layoutTrial @opts --return-aware --co-plan staged
& $py -B "$fr/pipeline.py" layoutControl @opts --unguided
```

- 只接受有完整原生儲存與重開記錄的空板。從本批次 `Blank` 讀取封裝庫、網表、座標與規則。佈局試走的路徑不進入網格。共用模組由本板網表重建，對照佈局匯出的定義。
- [重新匯出板框、阻焊和絲印](placement_cam.py)時只在副本隱藏位號。核對板框、全部阻焊開窗、原生網表、工程和各層雜湊。重新執行時，Gerber 時戳與光圈編號可以不同，原生匯出須各自可驗，並比對解析後的幾何。
- `grid-origin.json` 記錄 0.1 mm 網格的水平偏移、受阻器件與網路。依焊盤和晶振保護區選擇第一個可行偏移。先測四個四分之一格的位置，再以 0.001 mm 步長補測其餘位置。僅改採樣原點，所有器件不動。過關仍須實際尋路和原生檢查。
- `--unguided` 關閉回流、通道引導和相應精修，保留線寬、差分與晶振規則。兩組可同加 `--congestion-ramp 20`，將第 25 輪之後的每輪擁塞代價增量由 4 改為 20，仍限制 160 輪。每組的 `stop.json` 各自判定。網格衝突數不可換算為飛線數。
- 有重開資料後可用 `& $py -B "$fr/placement_view.py" benchmark/results/LQ14F/layoutTrial/probe-K246L benchmark/results/LQ14F/layoutTrial/view` 產生獨立檢視頁。頁面以該工程與其 Gerber 為準，診斷用板和未達標批次均不作生產放行。

若 160 輪談判結束仍有衝突，可將同一個自動佈局實驗的失敗網格接續到新批次。限單種子、同一套選項。程式重建空白輸入和模板，核對父批次及所有路由輸入，第一次只重算父批次最佳衝突數，隨後至多 24 次加價重布。只重布仍有衝突的網路，其他網路留作障礙。整板零衝突才進入原流程。這是從原失敗試驗接續，不列為獨立重現。前後輸入、失敗和接續記錄都須保留。

```powershell
& $py -B "$fr/pipeline.py" layoutRepair @opts --return-aware --co-plan staged --continue-grid layoutTrial
& $py -B "$fr/pipeline.py" controlRepair @opts --unguided --continue-grid layoutControl
```

已產生 PCB 但幾何檢查失敗時，可用 `& $py -B "$fr/validate.py" controlRepair --diagnose K246L controlDiagnostic` 在新副本獨立重鋪、重開與量測。該批次固定為 BLOCKED，不參與候選排名。

## 共用模組、全板通道與分組協商

[固定佈局實驗報告](../../reports/Claw5-co-plan.md)比較兩版完成淚滴後的實際銅面。[模組定義](../../../scripts/pcb_modules.py)由佈局與路由共用，只含引腳、模組成員、對外介面、電氣規則與優先級。可用 `--module-contract` 匯入原始定義或含 `module_contract` 的佈局輸出。程式依空板重新編譯核對，資料不符就停止。未提供檔案時依本次空板生成。

以下為獨立批次的重現方式，需要本機 B10 資料和原生工具。第一步只生成輸入，不使用歷史走線。每個批次名均須未使用過。

```powershell
$py = '.venv/Scripts/python.exe'
$fr = 'benchmark/evaluator/fresh_route'
$common = @('--return-aware','--co-plan','staged','--electrical','benchmark/constraints/LQ14F-B10.electrical.json','--seeds','246','--via-cost','2240')
& $py -B "$fr/fresh.py" layoutInputs @common --prepare-only
$graph = 'benchmark/results/LQ14F/layoutInputs/modules.json'
& $py -B "$fr/pipeline.py" negotiated @common --module-contract $graph --rounds 1
```

`staged` 先算全板軟預留，保留相同條件的初次尋路，再按電氣優先級、擁塞和受阻情況進行分組撤線、重布與回退。`early` 從初次尋路的前 12 輪介入，單獨評估。兩者均保留原本的硬障礙與原生驗收。查閱 `corridors.json`、`K*L-dispatch.log` 和 `K*L-exchange/decision.json` 可區分預留、實際重布和後續讓位。

僅當 `negotiated` 的停止記錄允許回流修復時才執行下列第一行。若直接通過，跳過第一行並將後兩個檢查的 `relieved` 改成 `negotiated`。第二行從空板獨立重跑。最後兩行在選定工程後才載入跨版對照，新增檢查不能抵銷原 28 項失敗。

```powershell
& $py -B "$fr/pipeline.py" relieved --resume negotiated --relieve-plane --seeds 246 --rounds 1
& $py -B "$fr/fresh.py" independent @common --module-contract $graph
$policy = 'benchmark/constraints/LQ14F-B10-co-planning.json'
& $py -B "$fr/co_review.py" relieved $policy --reproduction independent
& $py -B "$fr/co_review.py" relieved $policy --reproduction independent --verify
```

結果在 `co-review.json`、`index.html` 與 `teardrops/checklist.json`。請勿在同批次執行會覆寫首頁的舊版 `viewer.py`。保留恢復前的批次和重鋪資料才能重查來源。KiCad 使用[雙層板共用規劃入口](../portable/README.md)，原生檢查與統計口徑另列。

## 固定布局的电气约束与分区修整

同时指定 `--return-aware` 和 `--electrical` 时，程序会先核验晶振及回流区域，再运行 [module_finish.py](module_finish.py)。与普通试验共用空板、差分对、线宽、原生检查与 28 项验收。各轮在 `K<种子>L-modules/` 存档。只读几何报告不代表铺铜通过。用下面的命令从空板开始，批次名应当唯一。

```powershell
$py = '.venv/Scripts/python.exe'
$fr = 'benchmark/evaluator/fresh_route'
& $py -B "$fr/pipeline.py" trialA --seeds 246 --rounds 1 --via-cost 2240 --return-aware --electrical benchmark/constraints/LQ14F-B10.electrical.json
```

`--via-cost` 控制协商寻路的换层成本，未指定时沿用 1640。示例取值和种子仅用于复现实验。新流程保护晶振信号、匹配组、定位不变的护线和手工锁定，在信号通道、两侧过孔出线、焊盘出口和阶梯之间迭代。出现直角、线序倒退等问题时，以网络为单位撤销受影响的编辑。按未满足项数、包含弧线扫角的转折量、短段等选择几何候选。完整验证依然使用原门槛。

当单种子批次在 transfer 被阻断，或耗尽预算且地脚回流未达标，可以另开批次读取该轮原生重铺的铜面。程序核验旧资料，寻找主地铜和次级地铜之间受信号过孔与直线挤压的通道。只调整接近该处的等宽走线，保留过孔与端点。若没有符合要求的候选则停止。新板独立重铺、重开、导出和验收。原生 DRC 或飞线失败的轮次不走该入口。

```powershell
& $py -B "$fr/pipeline.py" trialB --seeds 246 --rounds 1 --resume trialA --relieve-plane
```

参见[国赛板实测和局限](../../reports/Claw5-module-route.md)。通道修复目前支持相切 90° 弧、直线、过孔组成的局部结构，其他结构保留。不同层叠、工厂间距和地平面配置须由对应适配器提供。

## 通用命令

这里是国赛板 B10 的适配器。可迁移的[操作规则](../../../skills/pcb-layout-routing/references/transfer.md)、[差分对](../../../scripts/pcb_pair.py)、[分支整理](../../../scripts/pcb_branch.py)、[地铜路径与过孔选择](../../../scripts/pcb_plane.py)和[前后对比](../../../scripts/pcb_transfer.py)独立维护。新板应另建输入与原生验证适配器，先确认层叠、参考铜面、差分对端口类型及工艺条件。

在 Claw5 根目錄用 PowerShell 執行。結果寫到 benchmark/results/LQ14F 下的新目錄。需要本機 Python、Zig、嘉立創專業版，以及 phase3 經雜湊檢查的路由與轉換程式。未指定 `--placement` 時仍使用 phase3 的 Blank 與模板 CAM。地銅和製造檢查從實際待驗工程提取焊盤。只有原始碼的乾淨檢出缺少本機實驗資料。

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/pipeline.py general04 --rounds 2 --seeds 101 102 103
& .venv/Scripts/python.exe -B scripts/pcb_transfer.py benchmark/results/LQ14F/general04/Initial benchmark/results/LQ14F/general04/strict
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/viewer.py general04
```

1. fresh.py 检查工程与输入版本，提取固定器件和焊盘，重建网格并求匹配线。各个种子单独布线和整理。input.json 和 ranking.json 记录来源与初选。
2. validate.py 先为每个几何合格候选调用 refill.py 与 assess.py，实际重铺、保存、重开、导出 Gerber 并逐脚测量。plan.py 计算地孔方案，有改动的版本须再次走完整验证，再按实测结果选出初版。
3. transfer.py 生成严格候选，保留初版。assess.py 重新量测并比较。复核 strict/acceptance.json 和 strict/ink.json。eligible 只表示允许接纳这次变化，生产检查须另行通过。
4. [自动验收](../../../scripts/pcb_accept.py)对照[本板固定门槛](../../constraints/LQ14F-B10-acceptance.json)。首轮结果保存在批次根目录，以后各轮在同级目录加 -r2、-r3 等后缀。每轮独立重建输入，使用不重复的种子。每轮的 checklist.json 给出全部数值和差距，首轮目录下 stop.json 给出整个搜索的结论。默认两轮，每轮三个种子。退出码 0 表示布线目标全部满足，1 表示用完轮次仍未达标，2 表示验证阻断。不得自动替换已有工程。
5. viewer.py 可选。运行结束后读取已有人工板和旧版证据生成离线对照页。它不参与选线。

guide.py 用地脚坐标生成底层代价，并根据当前各网占用重新计算最大可走区域。先保留实体接地树。pour_cover.py 仅尝试去掉有铺铜空间的完整分支，另存原线，按层比较外观。最终还要核对实际重铺和制造铜面。仅需未加权网格对照时，可在 fresh.py 使用 --unguided。独立复核某一轮可运行以下命令。

```powershell
& .venv/Scripts/python.exe -B scripts/pcb_accept.py benchmark/results/LQ14F/general04 benchmark/constraints/LQ14F-B10-acceptance.json
```

[验收清单](../../../skills/pcb-layout-routing/references/acceptance.md)说明人工复核边界。原版单轮流程的示例见[general03 报告](../../reports/B10-general03.md)。

## 地铜规划与独立复核

[通用求解器](../../../scripts/pcb_ground_plan.py)只接收毫米几何、固定通孔、可用孔位、间距、预算和逐脚限制。它在两面实际铜区内反向搜索，按每个地脚的现有路径截断。先尝试不依赖屏蔽壳的解，再检查标准及细网格。不可达、超过上限或违反任一地脚限制的方案不得用于改善声明。离散候选上的求解失败只代表这轮没有解，不能推断其他布线也无解。

每个 probe 目录保存原始重铺和 proposal.json。placed 目录保存候选、allocation.json 及 prediction-error.json。ranking.json 绑定实际观测、板档和 Gerber。初始分配受固定的总孔数上限约束，进入 Initial 后禁止增孔。严格整理必须保留跨轮门槛，最后仍以 checklist.json 为准。用新批次运行 pipeline.py，切勿覆盖历史批次或跨板复用缓存。

### 双层 KiCad 副本

每个工程在独立副本目录中准备同名 board.kicad_pcb 与 board.kicad_pro，保留原始工程。KiCad 10 自带 Python 运行 ki_ports.py，工作区 Python 运行其他脚本。以下命令在项目根目录执行，变量指向副本与本机工具。仅使用前层 SMD 地脚和背面最大连续地铜。没有适用参考面时停止。

```powershell
$f = 'benchmark/evaluator/fresh_route'
$py = '.venv/Scripts/python.exe'
& $kiPython "$f/ki_ports.py" "$d/board.kicad_pcb" "$d/ports.json" --net GND
Copy-Item -LiteralPath "$d/ports.json" -Destination "$d/control.json"
& $cli pcb drc --refill-zones --severity-error --format json -o "$d/drc.json" "$d/board.kicad_pcb"
& $cli pcb export gerbers --check-zones --no-protel-ext --layers F.Cu,B.Cu -o "$d/" "$d/board.kicad_pcb"
& $py -B "$f/replay.py" $d
& $py -B "$f/ki_move.py" $d
```

仅当本次给出 move.json 且复核位置允许移动时建空的 changed 子目录，复制项目规则与配置文件。执行下列步骤，再对 changed 重复上面两条原生检查、导出及 replay 命令。

```powershell
& $kiPython "$f/ki_ports.py" "$d/board.kicad_pcb" "$d/changed/ports.json" --move "$d/move.json"
& $py -B "$f/audit_replay.py" $d --refs benchmark/references --output "$d/audit.json"
```

独立审计核对原板哈希、实际铜层、DRC 错误与未连接项、地脚集合、接地走线、接地孔数量及唯一一次移动。refs 下需有同名子目录及原板。此试验使用同一个矩阵求解器，搜索一次等孔移动，不覆盖 B10 的全板布线、丝印或装配验收。

## 可选的全局通道实验

在生成网格时，用当轮可布焊盘的最小生成树分解分支。以约 2 mm 的粗网格估算焊盘占用和通行容量，比较 L 形及 Z 形走向，先安排长分支，再倒序释放各自的旧占用并重选。多条网络竞争同一通道时增加代价。规划结果只在局部路由器的前四轮引导走向，后两轮可以自由偏离。初次协商布线、地网、受保护线路和最终检查规则保持原样。默认关闭。

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/pipeline.py lanesTrial --channels --rounds 1 --seeds 110 111
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/channels.py benchmark/results/LQ14F/lanesTrial
```

[通用算法](../../../scripts/pcb_channels.py)接受网格容量与各网络的网格坐标。channels.json 保存估计容量、共享通道和预计超载数，channels.bin 用于搜索。两者都写入输入哈希。容量采用焊盘面积近似，尚未逐层模拟所有障碍。未实现信号分组和等间距总线排序。比较开关效果时必须使用同一布局、网格、配长、种子与原始协商结果，按相同步骤比较，保留失败样本。

## 中断恢复与验证边界

若新批次在 validate 或 transfer 阶段阻断，已有全部种子的原始草板及其几何回执，可以用下列命令在新目录从原生验证开始。原来的 stop.json 保留。仅针对来源目录名、种子、冻结标准和输入校验一致的单轮任务。缺草板、少种子或其他阶段失败须另查原因。恢复时沿用原批次开关及围栏设计记录，重新保存、重开、导出和测量，不沿用原生检查回执。

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/pipeline.py lanesRetry --resume lanesTrial --rounds 1 --seeds 110 111
```

恢复仅复制原始输入和候选，不复用源目录的保存、重开、制造或验收结果。仅在文档还没打开、未开始任何板级操作时允许有限次等待。原生调用出现其他异常立即阻断。新建候选时对同一次导出复用内存中的铜层拓扑，独立验收仍重读文件和证据。validate 生成已测初版及工程包，pipeline 无需额外启动初版 assess，单独的 assess 命令仍然可用。

研究对照可在 viewer.py 的批次名后加 `--compare copper04`，同时核对两份独立验收记录。默认左侧显示对照批次的严格整理版，右侧显示本轮整理版。初版仍可在下拉菜单切换。对照只读既有结果，不参与选线。

## 1.1、1.2、1.3 联合实验

使用未占用的批次名。下例用相同的两个种子从空板开始。已有对照批次时可跳过第一条。

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/pipeline.py laneControl --channels --rounds 1 --seeds 110 111
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/pipeline.py laneGroup --joint --rounds 1 --seeds 110 111
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/viewer.py laneGroup --compare laneControl
```

`--joint` 包含全局通道。初次协商仍允许各线自由绕障，细化时同时引导主方向、相邻线次序和并行间距。更激进的 `--joint-early` 会在初次协商时也引导主方向与线序，两者都默认关闭。比较前先核对 input.json 中的模式、空板、网格、线宽及差分输入。严禁用历史板种线。联合引导未识别可用子组时保留普通通道模式的行为。

两批均完成独立验收后再生成对照页。总线视图基于本轮端点分组，选择子组可同时查看两边实际走线。bus-audit.json 按相邻线对、层和类别合并投影交集。只计共同通道内重叠至少 1 mm 的同层轴向直段，中心距小于一个规划节距计为偏近，一至两个节距按顺序正反分类。节距由线宽与预留间隙估计，本实验为 0.6 mm。该统计不作为电气规则或额外加分项。

有对照时 comparison.json 同时列出相同种子各自重铺后的变化和两轮最终结果。每对信号分开看，同序减少、逆序增加或偏近增加会单列提示。相对推断线序的变化只反映算法行为，不给人工参考评分。若严格整理版在同轮比较中被拒绝，只有完整证据可以重算且 stop.json 已明确 BLOCKED 时才可生成带拒绝标记的诊断页，不打包、不补写通过回执。

## 回流预筛与相切圆弧

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/pipeline.py planeBatch --return-aware --rounds 1 --seeds 110 111
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/viewer.py planeBatch --compare channels03
```

请用未占用的批次名。该选项开启双路细化和相切圆弧。初次协商只执行一次，两路细化共享同一输入。按种子保存两份网格、投影与选择原因。普通通道可能被选中，联合引导没有强制优先权。预筛在生成草板之前进行，不读取既有 PCB 的走线。投影按当前网格近似焊盘与未布铜区，不建模全部铺铜细节。逐脚路径、地孔分配、三种分辨率或屏蔽壳模型仍以原生重铺之后的制造铜层为准。

在覆盖检查之后，finish.py 只替换合法的自由转向。用相切圆弧连接直线，偏移段可用反向双弧，在空白区域可用带圆角的正交路径绕开过长斜段。由线宽、障碍和可用空间决定几何。所有 26 项非地脚指标达到现有目标才采用圆弧候选，否则保存旧草板继续走原验收。geometry 与全板目标分别检查。相切处没有尖折点，折点降幅不代表总转向的降幅。查看器按原生弧段绘图，并在弧线各侧预留 0.01 mm 数值余量，核对弧线对应的 Gerber 铜面。

独立复现实验可用 fresh.py 在不同批次再次生成草板，再在已验收批次的 viewer.py 命令后加 `--reproduction 新批次名`。此时重算投影、选择和哈希，核对每份草板与实际送入原生编辑器的输入。不会把第二次仅生成草板算成第二次原生验证。

## 默认泪滴精修

pipeline.py 在最终批次达到 TARGET_MET 后自动对 strict 副本做一次泪滴精修，失败保留 strict 并明确标记 BLOCKED。未达标的试布不重复精修。用 stop.json 的 selected 和 archive 获取入选版本，teardrops/checklist.json 记录最终验收，根目录已有的 checklist.json 仍然对应 strict。用 --no-teardrops 可保留不加泪滴的对照，--protect 信号名 可重复指定额外敏感网。

已有达标批次可独立触发相同的默认步骤。输出使用新目录，无需重跑布线。下面的第一条命令需要尚未使用的批次名。

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/pipeline.py dropsTrial --teardrops-from planeTrial01
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/teardrops.py planeTrial01 dropsTrial --verify
```

通用几何函数使用 mm、实际铜面多边形、同层障碍和地脚路径保护区。B10 适配层读取原生关联 ID，按本板规则保守预留 0.26 mm 铜间距和 0.39 mm 地脚路径保护距离。先处理直线接入的焊盘和过孔，再为同层同网、主干等宽且支线正交的 T 形连接添加双侧相切圆弧。支持连续主干和分段主干，关联原有两条或三条线。两侧一起缩小，空间不足或与其他泪滴冲突时整处跳过。约束来自差分和等长声明、配长配置及额外排除列表，未声明的阻抗敏感线须用 --protect 指定。不会覆盖已有泪滴的工程。制造核对对每处泪滴内缩 0.01 mm 检查铜面覆盖，另统计原有铜面已覆盖的数量，不把它们当作新增铜。

## 已布线工程的联合精修

本步骤用于固定布局局部优化。运行前已有同源的 strict 工程、自动泪滴版、地脚回流报告以及由输入焊盘推断的相邻网络。默认对照为 planeTrial01、tee01、planeFresh01。保留旧工程。选未占用的目录名，先创建只用于裸铺铜测量的隔离副本，再生成候选。复用来源相同的 sweepProbe 时可以省略第一条命令。

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/sweep.py sweepProbeNew --mode probe
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/sweep.py sweepNew --mode run --probe sweepProbeNew
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/sweep.py sweepNew --mode verify
```

默认 draft 仅生成草板。run 从原始走线路径重新计算各轮调整，执行两次完整原生验收，分别覆盖布线和自动泪滴。只接受带有 stop.json 且通过 verify 的结果。finish 用于已有完整实测记录的工作副本，--replay 可指定相同输入独立生成的草板。不同批次不复用重开证据。缺少本地案例、原生工具、控制样本或人工对照时保留基准。版本号与用法见[本轮报告](../../reports/Claw5-sweep.md)。

通用函数接收毫米坐标、实际层号、障碍、受保护网络、逐脚路径和线序。B10 适配器单独管理该板的两层映射、加工条件、0.025 mm 网格原点修正和验收限值。弯点加累计绝对扫角除以 45° 不超过 600，走线不超过 3050 mm，短阶梯不超过 8，地脚 P90 和最大值分别不超过 9.12 和 17.90 mm，过孔不超过 116。原有 28 项及逐层逐脚约束共同生效。另按两端网络统计中心线长度超出两焊盘中心直线距离的正差，作为筛查绕行的线索。该量受焊盘内的线长影响，未计入过孔跨层距离。

### 焊盘出口

联合精修的默认第十步 fanout 调用 [pcb_fanout_style.py](../../../scripts/pcb_fanout_style.py)，优先直出，错位时可以短 45° 斜出或在过孔前斜接。对地网、锁定网、配长网跳过，其他信号的保护要求由调用者补充。按当前候选逐次检查净距和线序，无法满足时保留原路径。历史九步和十步结果仅允许按原有证据执行 verify，新的批次执行全部十一步。此入口处理已布线副本。

对比相同前九步的上一版工程时，先按上文完成 verify，再独立执行以下命令。

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/fanout_review.py sweepFinal exitStyle02
```

该命令重新生成第十步，核对前后铜线、孔位、流程输出、相邻线对与各模型每个地脚。previous_comparison 保留以紧邻上一版为基准的全部比较项。出现折点、短线或斜线增加时须单列，主清单仍采用原先冻结的基准。

### 重叠与地网自由端

第十一步 cleanup 读取实际线宽、焊盘与孔形，在重建泪滴前清理。地网自由端只在同层有对应铺铜时进入候选。不得将草板当作成品。生成命令仍用 sweep.py 的 run，随后用 verify 验证。与上一轮十步结果比较时，使用下列命令独立重放删除、检查最终工程再次清理时没有新候选，并比较清理前后两阶段的三种地脚模型及相邻线对。

```powershell
& .venv/Scripts/python.exe -B benchmark/evaluator/fresh_route/cleanup_review.py exitStyle02 cleanRoute01
```

清理函数可按网络或线段 ID 保护人工指定的路径。B10 入口只处理同源自动布线结果，使用既有锁定和配长限制。保留前一版证据。跨板应用时须补齐该板的电流、散热、阻抗、手工布线和回流约束。

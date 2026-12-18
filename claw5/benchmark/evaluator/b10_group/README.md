# B10 成组斜线与接口扇出

以蓝桥杯国赛 B10 的 escape02/S245L 原生保存文件为输入，以 phase2/Reference 为人工几何参考。两组共用同一份 125 器件布局与引脚网络。保留原板、设计规则与历史凭据。group01 是本轮实验目录。

## 复现

在 claw5 根目录的 Windows 环境执行，使用现有虚拟环境、嘉立创无界面验证工具和历史基线。每次生成使用新的 group 加数字目录。不要加 Python -O。

```powershell
.venv/Scripts/python.exe -B -m unittest tests.test_pcb_bundle_diagonal tests.test_pcb_direction tests.test_pcb_route_quality tests.test_lq14_board
.venv/Scripts/python.exe -B benchmark/evaluator/b10_group/run_group.py group02 --native
.venv/Scripts/python.exe -B benchmark/evaluator/b10_group/review_group.py group02
Push-Location benchmark/results/LQ14F/group02
node ../../../evaluator/b10_group/check.cjs
Pop-Location
```

## 方法与边界

- scripts/pcb_bundle_diagonal.py 提供可选的斜线分组和代价。连续共线段先合并。至少三根属于同一预定义线组的不同网络在同一层同斜率，公共投影达到最长段的 70%，相邻中心距最大 1 mm 且间距比不超过 1.25，才能获得放宽。每超出 3 mm 一毫米收取 0.15 的代价，超过 5 mm 的部分恢复全额。未成组全额计算。原始长斜线统计保持独立。
- lane.py 和 shortcut.py 中的扇出模板、M_ALERT 走廊和 IO 出口使用本题坐标。其余局部简化在固定分支、过孔和焊盘的走线链上枚举更少转弯的路线。模块入口只在本实验生效，尚未验证跨板泛化。
- run_group.py 在两种接口转角范围分别搜索。保留 U17 处原有四条成组斜线，R245L 在接口端只用短斜角，P245L 在接口端再允许四条成组斜线。五线内不允许新增单独长斜线或成组超出 5 mm。位置、连接、非目标走线和线宽受约束。先筛间距、平行和转弯，再按线长、超长代价及与组外网络的投影交叉和重叠选择。两版共有的邻网整理也计入整板变化。
- review_group.py 对原生保存、重开、整板飞线和 CAM 凭据进行复核。metrics.json 为四组实测值，selection.json 为预筛记录。paired.json 仅改变转角尺寸，短角对照只做几何计算。index.html 展示走线中心线、过孔和简化焊盘，未显示铺铜。check.cjs 以模拟 DOM 验证控件及链接。
- 两版继承原有丝印问题，不能用于生产放行。人工组仅作几何对照。未验证电气性能和 3D。

## P245L 后续实验，主控联合扇出

order13 为本轮记录。先核验 group01/P245L 的原生回执和几何，固定 125 个器件位姿、引脚、规则、摄像头 D_DATA0–7 和 USB 等非目标走线。所有工程都是实验副本。以下命令从 claw5 根目录执行，使用新的 order 加数字目录。每一步需成功结束后再运行下一步。

```powershell
$python = '.venv/Scripts/python.exe'
$experiment = 'benchmark/evaluator/b10_group'
foreach ($version in 'X245L','Z245L','Y245L','V245L') {
    & $python -B "$experiment/run_order.py" order14 $version --native
    if ($LASTEXITCODE -ne 0) { throw "Native verification failed for $version" }
}
& $python -B "$experiment/review_order.py" order14
Push-Location benchmark/results/LQ14F/order14
node ../../../evaluator/b10_group/check_order.cjs
Pop-Location
```

- X 通过 permute.py 在底层主干入口枚举 24 个排列和 25 种过孔组合。固定网名与焊盘，保留每种可行顺序中转弯、交叉和长度较优的扇出。第二段搜索主干及 CN11 的 288 组参数。并非全局最优证明。selection.json 中的 valid 仅为通过几何预筛的下游候选。
- Z 通过 trim.py 寻找不改变线宽和端点、受同网分支及障碍限制的局部替换。coarse 预筛用线段和焊盘包围盒，过孔、飞线、DRC 和铜连通由原生保存后另验。cleanup.json 记录 GND、VDD、DC 和 +1V5 的改动。
- Y 通过 repeat.py 在同宽 20 mil 顶层上为 0 网重新设计公共回线。重复单元附近的分支位置发生变化，不能仅凭 DRC 或长度认定等效电流分布。repeat.json 记录可行数量和选用参数。
- V 在 Y 基础上用 inside.py 改为焊盘内侧出线，沿用 CN11 位置并在 216 组参数中筛选，另联合调整 CN5 两根控制线来消除一处阶梯。inside.json 给出最终参数。W 是因整板出现 13 处阶梯而未进入原生验证的中间样本，复现时可直接从 Y 生成 V。早期 order11 和 order12 为检查过程中保留的未验收试样。
- review_order.py 根据原生回读文件重算对照表，验证允许改动的网络、工程与归档哈希、整板连通和 CAM 结果。对照页使用简化焊盘和走线中心线，虚线圈标出 V 上指定的 LCD_BLK 过孔与底层 LCD_RST 走线。脚本记录二者铜边间距，不代表全板最小间距。板级转弯过滤焊盘内部折点，模块统计按中心线计算。跨层交叉是可读性指标。
- 这几组参数含 B10 专用坐标。验证范围为本题，未设为其他板型的默认行为。人工参考只对照几何。继承的丝印阻焊与钻孔冲突仍阻止生产放行，尚未实测时序、电源、热、回流、3D 或装配。


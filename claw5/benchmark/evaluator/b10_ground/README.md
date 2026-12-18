# B10 地网实验

固定布线研究，只接受本机的 B10 基准副本。结果和原生工程目录未纳入 Git。见[实测说明](../../reports/B10-ground.md)。需要仓库的 Python 环境、嘉立创专业版本机 CLI、phase3 的 rebuild-direct.js 和 export.js，以及原始 V245L 与 Astra C2。入口检查原始 PCB 的 SHA-256。基准工程副本只含 eprj3 与 pcb 目录。

共用的 CAM 和接地檢查從每份受測 PCB 的封裝、擺位和實體焊盤對應重算座標，支援 B10 頂面正交封裝。USB 屏蔽殼的同號焊盤逐一處理，機械開孔只作避障。新舊報告的焊盤排列及座標末位可能不同，重驗請使用獨立副本。

在 Claw5 根目录用新批次名顺序执行。下例在 PowerShell 运行，某一步报错应停止并检查回执。历史结果不覆盖。

```powershell
$py = '.venv/Scripts/python.exe'
$g = 'benchmark/evaluator/b10_ground'
$run = 'ground02'
& $py -B "$g/experiment.py" $run C0 Vstrip V0
& $py -B "$g/ground_cam.py" $run C0 Vstrip V0
& $py -B "$g/prune.py" $run V1
& $py -B "$g/minimum.py" $run
& $py -B "$g/repair.py" $run C1
& $py -B "$g/experiment.py" $run V1 Vmin C1
& $py -B "$g/ground_cam.py" $run V1 Vmin C1
& $py -B "$g/compare.py" $run
& $py -B "$g/view.py" $run
& $py -B -m unittest tests.test_b10_ground tests.test_lq14_board tests.test_pcb_ink tests.test_pcb_route_quality
```

- experiment.py 仅编辑新副本中的未锁定 GND 线、孔和重铺数据，分别运行试布与保存后几何检查。记录失败作为实验结果。脚本执行完毕不代表板子通过验收。完整原生回执是 save.json 和 reopen.json。以 native.json 的 save.sha 和 reopen.sha 识别 PCB。早期三组 C0、V0、Vstrip 的 stats.sha256 继承题库参考哈希，后续已拆分字段。
- ground_cam.py 从重开导出的顶底 Gerber 按极性顺序合成铜面，圆弧离散允许 0.0005 mm 误差，按焊盘和过孔中心同属铜多边形判断连通。核对跨层点与 PTH 钻孔坐标。未扣除钻孔做三维孔壁或焊环仿真。按层文件哈希缓存 WKB。丝印用 pcb_ink.inspect 及相同圆弧转换，检查 0.1 mm 间距，未提供独立极性标记清单。
- prune.py 对 Vstrip 检查原始地线全宽是否被同层地铜覆盖，轮廓容差 0.002 mm。在已知焊盘或过孔处拆分，完整分支都覆盖才删除。minimum.py 用唯一直接连接两岛端子中心附近的原始线作诊断。两个方案均从 V245L 新建。
- space.py 由非地铜及孔位估算允许走线区域，9 mil 模型外扩 0.294 mm，8 mil 敏感性分析取 0.281 mm。25/15 mil 过孔对异网铜、已有过孔等外扩 0.524 mm，避开阻焊开窗 0.33 mm。repair.py 检查直达主地的短线和两面均有地铜的缝合孔，候选孔另留丝印距离。reachable 允许借道无端子的自由区域，属于二维可达性估计。未搜索任意折线路径，未放宽电气规则。reach.py 提供局部网格复查。
- compare.py 校验工程、回执、Gerber 和几何报告绑定，比较分层铜面并检查修补方案复现。C 组保留原几何阻断，只在描述性计数中单独统计转弯和方向。view.py 输出独立 HTML 和 V1 研究工程压缩包。工程、图与 JSON 保存在 benchmark/results/LQ14F/批次名 下。

这套代码依赖固定布局和本地回执。变更题目、焊盘、圆弧编码、层数或规则时要重新验证。

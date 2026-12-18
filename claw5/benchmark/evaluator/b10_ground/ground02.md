# 复现 B10 人工地网对照

依赖[上一轮](README.md)的 ground01、native-01/work、固定的 board.epro2、本机嘉立创 CLI 及 .venv 中的 Shapely、NumPy、Numba 和 Gerbonara。人工参考和派生铜面仅供本机量测。以下顺序使用新目录，不覆盖 ground02。单步失败先停止检查回执。

```powershell
$py = '.venv/Scripts/python.exe'
$g = 'benchmark/evaluator/b10_ground'
$run = 'ground03'
& $py -B "$g/experiment.py" $run H0
& $py -B "$g/ground_cam.py" $run H0
& $py -B "$g/access.py" $run H0 V0 V1
& $py -B "$g/shells.py" $run H0 V0 V1
foreach ($trial in 'V2','V3','V4') {
    & $py -B "$g/stitch.py" $run $trial 12
    if ($LASTEXITCODE) { throw 'Trial failed' }
    & $py -B "$g/experiment.py" $run $trial
    if ($LASTEXITCODE) { throw 'Native run failed' }
    & $py -B "$g/ground_cam.py" $run $trial
    if ($LASTEXITCODE) { throw 'CAM failed' }
    & $py -B "$g/access.py" $run $trial
    & $py -B "$g/shells.py" $run $trial
}
& $py -B "$g/check_access.py" $run
& $py -B "$g/access_view.py" $run
& $py -B -m unittest tests.test_b10_access tests.test_b10_ground tests.test_lq14_board tests.test_pcb_ink tests.test_pcb_route_quality
```

候选孔按 0.20 mm 网格生成。中心距双面已有地铜边至少 0.34 mm，距异网铜及既有孔盘至少 0.56 mm，距顶层丝印和阻焊开窗分别留出 0.35 和 0.38 mm，新增孔间距至少 1.20 mm。仅加 25/15 mil 地孔。每步选使超过 3 mm 部分的距离平方和下降最多的点，按已选孔更新收益。阈值为本次试验参数。

access.py 默认排除 USB 外壳槽。shells.py 计入钻孔文件中的 8 个 USB 镀槽。V2 和 V3 各用上述一种条件选孔，V4 排除外壳槽、约束底层主地且优先 U17 与 FPC1。check_access.py 比较源文件、原生回执、铜面和钻孔，并生成加密网格复算与 comparison.json。index.html 的焊盘表可检索和点击，右上方可切换外壳槽口径。见[实验结果](../../reports/B10-ground02.md)。

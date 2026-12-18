# B10 · 地孔分配、局部重布与供电分支

[研究报告](../../reports/B10-ground04.md)　·　[前轮数据](ground02.md)

## 适配边界

几何算法与 B10 的工程读写分开。通用部分使用毫米坐标，输入还需由调用方核对网表、层、间距、锁定、配长和过孔规则。

- [allocate.py](allocate.py) 中 sites、ranges 和 exchange 由铜面、障碍、焊盘、可用孔和固定孔计算。逐次尝试替换一个孔，限制同一模型下任何地脚的距离都不能超过初始值，优化距离四次方和。最远地脚权重较大。候选基于旧铺铜，必须重铺后再判定。
- [pcb_branch.py](../../../scripts/pcb_branch.py) 将走线拆成焊盘、过孔和分支点之间的路径，尝试在焊盘有效区对齐端点、合并折线、把主干拐点与 T 接点对齐。比较线宽、间距、原有接触、短阶梯、长度和邻网平行投影。平行增量筛选只作几何预判，不代表串扰验收。
- [pcb_supply.py](../../../scripts/pcb_supply.py) 搜索有现成供电过孔的绕行分支。保留近端焊盘的接入，评估对面层绕开障碍、远端新加一个过孔的收益。当前仅尝试一次换支，不是整网最优树求解器。
- [stage.py](stage.py)、[branches.py](branches.py)、[supply.py](supply.py)、[ground_cover.py](ground_cover.py) 属于本题适配层。地孔预算、信号保护清单、双层模型、过孔规格、铺铜和评测规则仍使用 B10 数据。V6 上一轮的 M_SCL 局部位置作为输入继承。新算法不内置本题器件坐标或参考板走线。其他工程需重新提取上述输入，未进行跨板验证。

## 复现

需要原 V6、本地 ground01、ground02、ground03、phase3 的嘉立创原生脚本及题库参考。工作目录为 Claw5。按顺序在新目录运行，保留失败记录。V9strip 只用于建立覆盖基准，原生检查预期有一条 GND 飞线。

```powershell
$py = '.venv/Scripts/python.exe'
$g = 'benchmark/evaluator/b10_ground'
$run = 'ground05'
function Invoke-BoardStudy([string]$scriptName, [string[]]$parts) {
    & $py -B "$g/$scriptName.py" $run @parts
    if ($LASTEXITCODE) { throw "Study failed in $scriptName" }
}
function Measure-BoardStudy([string]$version) {
    Invoke-BoardStudy 'ground_cam' @($version)
    if ($version -ne 'V9strip') {
        Invoke-BoardStudy 'shells' @($version)
        Invoke-BoardStudy 'access' @($version)
    }
}
Invoke-BoardStudy 'allocate' @()
Invoke-BoardStudy 'stage' @()
Measure-BoardStudy 'V7'
Invoke-BoardStudy 'branches' @('V7','V8','signal')
Measure-BoardStudy 'V8'
Invoke-BoardStudy 'branches' @('V8','V9','supply')
Measure-BoardStudy 'V9'
Invoke-BoardStudy 'ground_cover' @('V9','V9strip')
Measure-BoardStudy 'V9strip'
Invoke-BoardStudy 'ground_cover' @('V9','V10')
Measure-BoardStudy 'V10'
Invoke-BoardStudy 'branches' @('V10','V11','return','5')
Measure-BoardStudy 'V11'
Invoke-BoardStudy 'supply' @('V10','V12')
Measure-BoardStudy 'V12'
Invoke-BoardStudy 'branches' @('V12','V13','return','5')
Measure-BoardStudy 'V13'
Invoke-BoardStudy 'supply' @('V9','V14')
Measure-BoardStudy 'V14'
Invoke-BoardStudy 'review_stages' @('V7','V8','V9','V10','V11','V12','V13','V14')
Invoke-BoardStudy 'stages_view' @()
& $py -B -m unittest tests.test_pcb_branch tests.test_b10_access tests.test_b10_ground tests.test_lq14_board tests.test_pcb_ink tests.test_pcb_route_quality
```

程序运行结束只表示回执已收集。使用 review_stages.py 核对输入与保存后的哈希、受保护图元、各版实际改动、配长、完整飞线、制造文件与地铜主区域。该脚本检测丝印问题是否新增，不能把已有冲突视为通过。

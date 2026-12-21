# Claw6 Designer 1.1 候选版 · 单工程画板工具包

给使用 Codex 和 KiCad 的设计人员。把这个目录作为独立工作区打开，向 Codex 提供一个工程路径和设计要求即可。工具执行转录、看图和检查，布局、布线与终审由实际参与的 Agent 完成。

## 输入与安装

使用 Windows、KiCad 10（包含自带 Python）、普通 Python 3.11+、Node.js 20+、Poppler 的 pdftoppm。确保 pdftoppm 位于 PATH 中。每个源目录只放一个工程，提供同名 .kicad_pro、.kicad_sch、.kicad_pcb，子图放在目录内。先从原理图更新 PCB，提供实际封装、网络、闭合板框和必要的锁定件。支持两层和四层未布线板，保留规则区，不接受已布线或已有铜区的成品。外部库、模型和外壳资料需单独提供。

在本目录打开 PowerShell，按安装位置调整路径。

~~~powershell
$env:KICAD_BIN = 'C:\Program Files\KiCad\10.0\bin'
python -m venv .venv
$py = (Resolve-Path .venv\Scripts\python.exe).Path
$kit = $PWD.Path
$kp = Join-Path $env:KICAD_BIN python.exe
& $py -m pip install -r requirements.txt
npm install
$env:NODE_PATH = Join-Path $kit node_modules
& $py -B "$kit\board.py" doctor
& $py -B "$kit\board.py" init C:\PCB\sample\sample.kicad_pro C:\PCB\work01
Set-Location C:\PCB\work01
~~~

## 设计与复核

1. 读本目录的 brief.md、DISPATCH.md、VISION.md。所有输入已复制到 input。按 source.json 中 pages 的顺序逐页实看。strategy.json 的 circuit.sheets 使用其中的 sheets。分析后用 KiCad Python 依次运行 layout.py blank、preview、list、choose、draw。预览每个候选的正反面，写 decision.json，选择前至少两案可行且实质不同。
2. 选案后落实分区、实际作者与交界，在 plan.md 和 handoff.md 记录。每次整板提交后由总控执行 check。检查结果见 checks/R编号，其中 grade/cam 保存制造导出与开短路核对，intent.json 对照模块与原生网名，geometry.json 检查原始硬约束。核对完整 refill.json、reopen.json 中的 unconnected_items 与警告。缺少结果时不得判通过。
3. 确认候选后运行 review。仅将 reviews/R编号 目录交给新的审查员，在其目录用 lead 身份实看全部图纸和 board 双面，独立检查真实铺铜、规则、装配及原生回执。写 review.md 和 independent.json，字段见 brief.md，另含 silk、assembly 文字和 blocking 问题数组。替换版本必须重新出包复核。3D 正反面须另行渲染、实看并说明缺件。没有三维模型时明确标记未验证。
4. 写好 best.json、逐轮复盘、stop.md 后运行 finish，检查合格稿才会复制到 delivery。delivery 只包含工程文件及核验摘要，需另交外部库、模型、完整检查和审查记录。CAM 为铜层和钻孔的几何交叉检查，不能保证生产或实物性能。

~~~powershell
& $kp -B "$kit\layout.py" blank
& $kp -B "$kit\layout.py" preview idea1
& $kp -B "$kit\layout.py" preview idea2
& $kp -B "$kit\layout.py" list
& $kp -B "$kit\layout.py" choose
& $kp -B "$kit\layout.py" draw R0 lead.json a.json b.json c.json d.json
& $py -B "$kit\board.py" check . R0
& $py -B "$kit\board.py" review . R0
& $py -B "$kit\board.py" finish .
~~~

上述命令之间需要完成相应设计和实看，R0 为示例版本。每个工作目录独立，工具不会启动模型或自动修改设计。

## 许可证

Claw6 Designer 原创内容采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE) 自定义源码可用许可证。第 2 条排除 Anthropic 及其他指定主体。第三方依赖保留各自的许可证。

# 验证能力与参考电路 v1

用途：选型时提前知道哪些验证有前提，缺什么模型或资料，以及哪些证据仍需获得。原器件库保存身份和来源，本目录用独立补充表描述不同验证域的能力。

| 域 | 引擎/资产 | 可以判断的范围 |
|---|---|---|
| `firmware` | Wokwi 内置类型或明确代理 | 可尝试固件逻辑；开发板代理不证明产品主板供电/启动 |
| `analog` | ngspice 理想元件、通用模型或模型文件 | 对应子电路在列明假设下的模拟前提 |
| `physical` | tscircuit/KiCad 封装文件 | 可尝试布局的几何资产前提；引脚映射、电气和制造仍需检查 |

`capabilities.json` 当前有10类补充器件，覆盖首套S3参考候选的19个实例。原运行目录作为基线：只有标为内置且有引脚的类型推导固件前提，其他能力未知。`builtin`、`proxy`、`file`、`missing`、`unknown`、`not_applicable` 分别表示内置、代理、文件、缺失、未知和该域不适用；不适用不提供执行证明。新器件须明确每个相关域的精度和条件。

`eligible_to_attempt=true` 仅表示这份表所检查的资料前提满足。它不保证模型可解析、引擎安装完成、仿真已运行或行为通过。模拟文件需明确引脚映射；资产需工作区相对路径与SHA256。路径、哈希和版本不符时不再沿用原结果。不要用任意文件或封装文件冒充行为模型。

参考电路位于[reference_circuits](../reference_circuits/)，每份档案记录具体器件实例、约束、验证块、资料来源及固定输入。首套 `s3-module-button-led-v1` 有固件、降压电源、复位RC、LED、PCB五个块，状态为 `candidate`。AP63203缺完整模拟模型，因此电源块不能自动SPICE；可继续设计候选，后续通过参考电路审查和实物测量取得证据。参考档案本身不能写成已经验收。

## 离线命令

在 `project_claw2` 根目录执行：

```powershell
# 理想RC元件具备局部模拟前提；退出0也不表示已运行模拟
.\.venv\Scripts\python.exe -B scripts/validation_preflight.py components resistor-0603 capacitor-0603 --domain analog
# AP63203缺模拟模型，预计退出2
.\.venv\Scripts\python.exe -B scripts/validation_preflight.py components ap63203wu-7 --domain analog
# 展示参考电路的各块能力；电源块缺模型，预计退出2
.\.venv\Scripts\python.exe -B scripts/validation_preflight.py reference s3-module-button-led-v1
# 固定本机已有案例的证据哈希；--output放在子命令前，文件名必须未占用
.\.venv\Scripts\python.exe -B scripts/validation_preflight.py --output .local/s3-evidence-01.json capture-s3-evidence
.\.venv\Scripts\python.exe -B scripts/validation_preflight.py --output .local/s3-assessment-01.json case .local/s3-evidence-01.json
```

退出码：`0`表示所查询的前提满足或证据清单生成成功，`2`表示前提/整板验收不完整且报告已正常输出，`1`表示输入或元数据错误。无 `--output` 时只输出JSON；写报告只允许位于 `.local/` 的新文件，不覆盖历史证据。

案例导入器只支持本机已有 `button_led` 的固定历史构建与预览记录、同级 `project_claw3` 的PCB及局部模拟记录；离开这些记录所在工作区会报告缺失，不是通用工程迁移工具。它核对源输入、生成文件、模拟记录和现有方案绑定，沿用历史用户观察，不重新编译、启动Wokwi或SPICE，也不修改确认状态。新工程和后续执行批次需要新增适配器。

报告中的 `passed` 只适用于每层的 `scope` 和 `conditions`。参考电路审查、KiCad原生DRC、工厂DFM和实物验收的导入器尚未实现，当前始终如实记录为 `not_executed`；整板模拟为 `not_modelled`。不使用一个全局成功标识覆盖这些缺口。完整设计、当前结果和后续接入见[设计说明](../../docs/design/2026-11-18_分层验证设计.md)与[路线图](../../docs/planning/Hardware_CLAW2_Roadmap.md)。

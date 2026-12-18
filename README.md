# Hardware-CLAW 2 · 硬件协商版（0.2）

[Claw6 自动 PCB](claw6/START.md) · 布局布线、分区协作、独立终审与验证工具

VS Code 需求讨论 → 用户确认硬件 → 用户确认接线 → LangChain / DeepSeek生成固件 → ESP-IDF → 官方 Wokwi 插件。

主 Agent 已接入，默认 `deepseek-v4-pro`、思考开启、`reasoning_effort=high`，不额外设置输出token上限（省略`max_tokens`，使用DeepSeek服务端默认），不自动重试。Codex 的 DS 委派和这个主 Agent 相互独立。原 project_claw 保留。

## 开始使用

当前以 **VS Code页面为日常主入口**。本地Codex插件暂作实验入口保留，见[插件使用说明](docs/codex-plugin.md)；使用主流程无需安装或操作该插件。

当前流程面向 Windows + PowerShell + VS Code + ESP-IDF。仓库包含平台源码、扩展、配置目录快照和测试；`.venv/`、`.local/`、`workspace/`、`configs/environment.local.json` 与凭据不入库。首次克隆到其他电脑时，需先准备本机环境配置和用户级凭据，再运行 `.\scripts\setup.ps1` 安装依赖和扩展；`.codex/config.toml` 中的委派工具路径也需按本机安装位置调整。

已配置的本机可直接用 VS Code 打开 **project_claw2**，确认工作区信任后，按 `Ctrl+Shift+P` 执行 **Hardware-CLAW 2: 打开 Agent 页面**。

1. 选择工程，或输入新名称点击“新建工程”。新工程为空白，尚不选择板型或写源码；旧工程保留，但也需要走确认流程。
2. 输入需求并点击“发送 / 继续讨论”。硬件方案Agent会澄清需求、查询器件和引脚，提出候选清单。你也可在器件库中搜索、添加/移除器件、更换板型；手动编辑后先保存。
3. 阅读清单，点击“确认这些硬件”。再点击“让Agent设计接线”，核对逐条起点、终点和用途；如需调整，继续讨论或在展开的接线JSON编辑区修改并保存。
4. 点击“确认接线，进入代码”。此后“生成代码并执行”和“仅编译”才会解锁。默认编译成功后自动打开官方Wokwi。
5. 讨论新需求、改硬件或引脚会使对应确认失效。模型不能替你确认，也不能直接改已确认的接线图、板型和配置。运行中可以取消；运行报告记录实际结果。

“仅编译”不调用模型，可用来快速检查环境和固件。页面分开显示“准备环境”和“编译中”；环境准备超过30秒会终止并说明错误。也可打开 [project_claw2.code-workspace](project_claw2.code-workspace) 同时载入平台和现有固件目录。

首次加入固件目录可能导致VS Code重载扩展；待启动请求会先保存，并在相应工作区重启后自动续接。如果已编译成功但模拟器没有打开，点击页面“重新打开 Wokwi”，无需再次调用模型或编译。源码或固件变化后仍须重新编译。

## 器件与板型

页面可浏览、搜索70项官方公开目录快照，其中60项有已核对引脚；每项附官方资料链接。目录来自[Wokwi支持硬件](https://docs.wokwi.com/getting-started/supported-hardware)与官方wokwi-boards定义，不等同于全部器件均已通过本机验收。没有引脚定义的条目不能自动接线。

当前接入ESP-IDF配置的板型为：ESP32 DevKitC V4、ESP32-S2 DevKitM-1、ESP32-S3 DevKitC-1、ESP32-C3 DevKitM-1、ESP32-C6 DevKitC-1。构建目标取自确认方案，不再固定S3。Arduino、Pico、STM32等可查看目录，但尚未接入本机编译适配器，不能误报为已适配。

刷新公开目录（需要网络；正常使用读取本地快照）：

```powershell
.\.venv\Scripts\python.exe scripts/update_hardware_catalog.py
```

板型切换时保留旧构建到`.local/build-archives/`。默认使用4个编译任务的CMake作业池，可在本机配置`esp_idf.build_jobs`调整，避免高并发占满资源。

## 自定义器件

展开“自定义器件”，填写型号、资料、引脚表、供电与接口，调用独立JSON Agent；资料不足时它应先提问。生成后可展开查看JSON，并从当前工程的自定义器件库添加到硬件清单。

也可以导入自己的`<标识>.chip.json`，或同时导入配套WASM。JSON经过引脚重名、控件类型/范围等校验，保存在`.local/custom-devices/<工程>/`；只有两次确认后才复制到实际固件工程。

**JSON只定义引脚和控件，不能凭此仿真新器件。** JSON-only草稿可参与方案讨论，但会阻止Wokwi预览；还需提供真实行为模型。导入WASM只检查格式和文件头，不代表行为已验证。[Wokwi自定义器件说明](https://docs.wokwi.com/guides/custom-chips-to-wasm)

重新安装或更新扩展：

```powershell
.\scripts\setup.ps1
```

安装后如旧页面仍开着，执行 VS Code 的 **Developer: Reload Window** 后再打开新页面。根目录变动后重新安装以更新本机定位信息，或设置 `hardwareClaw2.projectRoot`。

## 验证与命令行

在项目根目录执行：

```powershell
.\.venv\Scripts\python.exe scripts/check_environment.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m claw2 create my_project
.\.venv\Scripts\python.exe -m claw2 discuss my_project "我想用ESP32-C3和外置LED，请先讨论硬件"
.\.venv\Scripts\python.exe -m claw2 design my_project
# 根据当前revision显式确认硬件，讨论接线后再显式确认接线：
.\.venv\Scripts\python.exe -m claw2 confirm-hardware my_project --revision 3
.\.venv\Scripts\python.exe -m claw2 discuss my_project "请提出精确接线，不写代码"
.\.venv\Scripts\python.exe -m claw2 confirm-wiring my_project --revision 7
.\.venv\Scripts\python.exe -m claw2 run my_project --no-build --no-preview
.\.venv\Scripts\python.exe scripts/smoke_build.py button_led
.\.venv\Scripts\python.exe scripts/smoke_stdio.py
node tests/test_bridge.cjs
node tests/test_preview_queue.cjs
```

命令行主 Agent 能生成预览请求；自动启动插件由 VS Code 页面完成。独立 `smoke_build.py` 不调用模型，不启动插件。`smoke_stdio.py`用精简PATH和故意污染的旧IDF环境验证与页面相同的后台通信及真实编译。

环境检查只检查本机依赖和凭据可解密性；不能证明 API、编译、图形或行为已经通过。插件 `command_dispatched` 仅表示启动命令已发送；请在模拟器中实际按下/松开按钮验收。

## 源码与记录

| 位置 | 职责 |
|---|---|
| [claw2/agent.py](claw2/agent.py) | LangChain 循环、工具、流式事件、用量、取消和最终结果 |
| [claw2/model.py](claw2/model.py) | 保留 DeepSeek 工具消息的 `reasoning_content`，兼容已锁定依赖版本 |
| [claw2/projects.py](claw2/projects.py) | 工程文本读写、哈希冲突检查、修改前副本 |
| [claw2/firmware.py](claw2/firmware.py) | 本机 ESP-IDF 环境、真实编译、源码/固件哈希、预览请求 |
| [claw2/server.py](claw2/server.py) | 常驻 Python 的 JSON 行通信，无监听端口 |
| [claw2/design.py](claw2/design.py) | 持久方案、两次用户确认、接线检查、文件锁定与GPIO基础检查 |
| [claw2/specialists.py](claw2/specialists.py) | 分离的硬件讨论Agent、自定义器件JSON Agent |
| [configs/hardware_catalog.json](configs/hardware_catalog.json) | 带公开来源的本地器件/引脚/属性目录 |
| [integrations/agent-panel](integrations/agent-panel) | VS Code 扩展 `hardware-claw2.agent-panel` 与 Webview |
| [integrations/wokwi-preview](integrations/wokwi-preview) | 独立桥接 `hardware-claw2.wokwi-preview`，复用官方 Wokwi |
| [integrations/codex-plugin](integrations/codex-plugin) | 本地Codex插件、流程技能和MCP启动器 |
| `.local/runs/<ID>/` | `report.json`、精简事件流、`before/`副本、`changes.json` |
| `.local/previews/<ID>/` | 哈希请求 `request.json` 和插件回执 `status.json` |
| `.local/designs/<工程>/` | 方案状态、事件、应用方案前副本；不进入模型可写范围 |

凭据只在后端内存中读取用户级 DPAPI 存储，不发送到页面或编译进程。`configs/environment.local.json` 仅存本机路径与非敏感参数；现有密钥、用户凭据和许可证保留。运行记录和实际工程均忽略入库；请自行保留需要的固件。

每个扩展宿主一次运行一个任务。固件任务最多12次模型调用、1200秒，单轮讨论最多8次调用、600秒；默认不额外限制输出tokens。单文件64 KiB。讨论在当前工程内保存并恢复，代码任务仍独立运行。GPIO检查覆盖常见枚举/宏和直接字面量，不是对动态C/C++逻辑的形式证明；电气适配和实际行为仍需用户核对。取消保留已完成修改，可对照副本恢复，尚无自动回滚。

更改后端 Python 文件需让后端重启（重载 VS Code 窗口）。依赖完整版本见 [requirements.lock.txt](requirements.lock.txt)。当前能力与验收见[路线图](docs/planning/Hardware_CLAW2_Roadmap.md)，历史调用链记录见[首版记录](docs/first-version.md)。

新工程从空白开始，根据确认方案生成板型与接线配置；旧固定S3模板已清理。整理记录见[维护记录](docs/maintenance/2026-10-27_代码清理.md)。

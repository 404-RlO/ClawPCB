# Hardware-CLAW 2 · PlatformIO 编译版（0.3）

> [返回 ClawPCB](README.md) · 本文介绍独立的固件开发和 VS Code 预览流程。

VS Code 需求讨论 → 用户确认硬件 → 用户确认接线 → LangChain / DeepSeek生成固件 → PlatformIO → 官方 Wokwi 插件。

Agent扩展0.5.2已增加第六阶段 **PCB**：从产品主板候选进入参考电路生成、源码布局修改、官方布线/检查、原理图/PCB预览和制造文件导出。首版适配S3模组按钮灯参考方案；通用器件/板型和产品制造验收仍待推进。0.4.2的联网搜索与来源列表继续可用。

主 Agent 已接入，默认 `deepseek-v4-pro`、思考开启、`reasoning_effort=high`，不额外设置输出token上限（省略`max_tokens`，使用DeepSeek服务端默认），不自动重试。Codex 委派已停用。

## 开始使用

当前以 **VS Code页面为日常主入口**。本地Codex插件暂作实验入口保留，见[插件使用说明](docs/codex-plugin.md)；使用主流程无需安装或操作该插件。

页面顶部选择工程；左侧讨论需求，输入框固定在聊天区底部；右侧通过“硬件、接线、固件、验证、产品主板、PCB”标签切换工作内容，可用方向键或Home/End导航。首次默认显示当前业务阶段，手动选择的标签按工程记忆。查看其他阶段不会跳过确认或运行任务。任务进度与编译日志在底部抽屉展开，编译失败会自动展开日志。普通宽度下两侧分别滚动，极窄窗口改为上下排列。聊天支持表格、粗体、列表和代码块，原始HTML与链接保持普通文本。

当前流程面向 Windows + PowerShell + VS Code + PlatformIO。仓库包含平台源码、扩展、配置目录快照和测试；`.venv/`、`.local/`、`workspace/`、`configs/environment.local.json` 与凭据不入库。首次使用先复制[配置模板](configs/environment.example.json)，将占位路径换成本机的绝对路径，核对 Python、PlatformIO 和 VS Code 的安装位置。单独准备用户级 DPAPI 凭据。不要把密钥写入配置。

~~~powershell
Copy-Item -LiteralPath configs/environment.example.json -Destination configs/environment.local.json -Confirm
~~~

已配置的本机可直接用 VS Code 打开 **project_claw2**，确认工作区信任后，按 `Ctrl+Shift+P` 执行 **Hardware-CLAW 2: 打开 Agent 页面**。

1. 选择工程，或输入新名称点击“新建工程”。新工程为空白，尚不选择板型或写源码；旧工程保留，但也需要走确认流程。
2. 输入需求并点击“发送 / 继续讨论”。硬件方案Agent会澄清需求、查询器件和引脚，提出候选清单。你也可在器件库中搜索、添加/移除器件、更换板型；手动编辑后先保存。
3. 阅读清单，点击“确认这些硬件”。再点击“让Agent设计接线”，核对逐条起点、终点和用途；如需调整，继续讨论或在展开的接线JSON编辑区修改并保存。
4. 点击“确认接线，进入代码”。此后“生成代码并执行”和“仅编译”才会解锁。默认编译成功后自动打开官方Wokwi。
5. 讨论新需求、改硬件或引脚会使对应确认失效。模型不能替你确认，也不能直接改已确认的接线图、板型和配置。运行中可以取消；运行报告记录实际结果。

“仅编译”不调用模型，可用来快速检查环境和固件。页面分开显示“准备环境”和“编译中”；Core版本检查限时30秒，首次编译会下载相应工具链，编译与首次依赖下载总超时默认3600秒，支持取消。也可打开 [project_claw2.code-workspace](project_claw2.code-workspace) 同时载入平台和现有固件目录。

首次加入固件目录可能导致VS Code重载扩展；待启动请求会先保存，并在相应工作区重启后自动续接。如果已编译成功但模拟器没有打开，点击页面“重新打开 Wokwi”，无需再次调用模型或编译。源码或固件变化后仍须重新编译。

## 器件与板型

页面可浏览、搜索70项官方公开目录快照，其中65项有已核对引脚；每项附官方资料链接。目录来自[Wokwi支持硬件](https://docs.wokwi.com/getting-started/supported-hardware)与官方wokwi-boards定义，不等同于全部器件均已通过本机验收。没有引脚定义的条目不能自动接线。

新增[分层验证预检](component_database/validation/README.md)：硬件方案 Agent 可分别查询固件、模拟与物理设计能力，提出硬件方案时自动附上固件预检。首套参考候选为 S3 模组＋AP63203，按固件、RC/LED、电源、PCB 和实物分别记录结果；缺少模拟模型的块保留参考审查与实测路线。扩展0.5.0已有PCB参考流程，见[PCB接入说明](docs/maintenance/2026-11-18_VSCode_PCB接入.md)。

目录内15块板统一通过 **PlatformIO Core 6.2.0** 编译，具体配置见 [构建配置](claw2/platformio.py)：

| 系列 | 板型 | 框架 / 固定平台 |
|---|---|---|
| ESP32 | DevKitC V4、S2、S3、C3、C6 | espidf / espressif32 8.0.0 |
| AVR | Uno、Nano、Mega、ATtiny85 | Arduino / atmelavr 5.3.0 |
| STM32 | Nucleo C031C6、L031K6、Bluepill F103C8 | Arduino / ststm32 20.0.0 |
| Pico | Pico、Pico 2、Pico 2W | Arduino-Pico / maxgerhardt扩展平台固定提交 |

板型、框架、PlatformIO配置和Wokwi固件路径由两次确认后的方案生成。ESP32保留`main/`下ESP-IDF源码；其他系列使用`src/main.cpp`及`setup/loop`。Pico 2/2W依赖上游扩展平台，不将其标作PlatformIO官方内置支持。编译、图形与行为的真实验收范围见[路线图](docs/planning/Hardware_CLAW2_Roadmap.md)。

刷新公开目录（需要网络；正常使用读取本地快照）：

```powershell
.\.venv\Scripts\python.exe scripts/update_hardware_catalog.py
```

板型或编译后端切换时，旧构建保存在`.local/build-archives/`，原始报告不改。已确认的旧工程在下一次生成/编译时迁移配置并保留源码，旧ESP-IDF安装也保留；不会复用旧后端的成功缓存。构建统一执行`python -m platformio run --environment claw --jobs 4`，在本机配置`platformio.build_jobs`和`platformio.build_timeout`调整并发与超时。

PlatformIO使用独立的`.local/platformio-venv/`，依赖锁定在`requirements-platformio.lock.txt`。首次构建需联网下载平台、编译器和框架；后续复用用户级`~/.platformio`包缓存与工程增量产物。可单独运行`.\.venv\Scripts\python.exe scripts/setup_platformio.py`安装。Agent环境依赖不变，编译不再依赖本机独立ESP-IDF安装路径。

第三方库在`claw-libraries.ini`的`[env:claw] lib_deps`中逐行填写`owner/name@精确版本`；自写库放`lib/`。该文件仅能声明库，不可覆盖锁定的板型、平台、脚本或产物路径。ESP32生成完整合并镜像；AVR、STM32、Pico分别生成HEX、BIN、UF2，均附ELF并进行哈希校验。

## 验证总览与产品主板方案

页面中的“验证总览”按工程显示固件构建、固件行为、参考审查、局部模拟、PCB、原生DRC、DFM和实物状态。成功构建缓存须经现有校验器核对当前输入、工具链和产物才显示通过；启动回执不作为行为证据。“刷新验证状态”不调用模型、编译器或模拟器。

完成硬件和接线确认后，在“产品主板方案”选择产品形式，填写输入/目标电压、负载、板宽板高及接口引脚，点击“保存产品方案候选”。每次保存保留独立版本，绑定当时的硬件/接线方案和资料哈希，不修改固件或确认状态。参数的数值范围只做输入校验，不代表器件额定范围或电气审查已通过。

现有 `button_led` 可点击“导入已有案例证据”；这只读取已有历史记录。若要试用原S3模组板候选，先点击“填写已有S3主板案例参数”，核对后保存，再导入证据。只有当前固件绑定及产品参数均匹配时，才显示对应历史局部模拟和PCB结果；修改尺寸、接口或约束后不沿用其通过状态。其他工程不会借用本案例。新工程的行为、模拟与PCB证据适配器尚待增加；原生DRC、DFM和实物保持无验收记录。

更新后执行 VS Code 的 **Developer: Reload Window**，再打开Agent页面。尚未保存的产品草稿在切换工程或重载后不保留，请先保存；保存的候选和历史版本位于 `.local/followup/<工程>/`。

## PCB参考流程

首版支持：S3 DevKitC-1功能方案、一个按钮、一个红色LED、330Ω电阻；GPIO4接按钮、GPIO5经电阻驱动LED，采用S3-WROOM-1-N16＋AP63203模组主板，5V→3.3V/0.5A、70×56mm、3.3V UART。后端逐项核对实际已确认器件和连接；Arduino Nano等其他方案会显示不适配，不能直接套用。

1. 选择已确认的 `button_led` 或同等连接的S3工程。在“产品主板”点击“填写已有S3主板案例参数”，核对后保存候选。
2. 进入“PCB”，点击“生成 / 修改后重新生成”。官方CLI执行检查、布局布线、预览和内部导出，再由p3独立脚本核对物理网表/封装和Gerber铜层。底部任务抽屉显示实际阶段与日志，可以取消。
3. 通过后点击“新窗口预览PCB / 新窗口预览原理图”，电路会在独立的 VS Code 预览窗口打开，默认使用已核对电路数据派生的SVG，自动适配电路内容，支持滚轮缩放、拖动、整页和100%切换；旧版不支持独立窗口时打开预览标签页。矢量渲染不可用时标明PNG兼容预览。也可选择Gerber ZIP、KiCad ZIP、原生BOM/PnP、可读网表并导出。保存对话框由用户选择目标文件。批次报告保留警告及未执行的验收层。
4. 需要调整布局时点击“准备 / 编辑布局源码”，在独立草稿中修改位置，再重新生成；生成前自动保存该工程PCB草稿中已打开的修改。器件、引脚、尺寸等仍须符合此参考适配器约束。“恢复参考源码”会先保留旧草稿副本。“重新检查本批次”复用已绑定电路，不重新布线。
5. 下拉框可查看最近20次批次；所有历史记录均保留。方案、源码、参考/工具文件或产物发生变化时，旧结果会失效并禁止作为当前制造输出下载；历史图片/报告仍可查看。

本机依赖同级 `project_claw3` 的固定Bun/tscircuit、原始参考源文件与Gerber复审依赖；铜层检查复用基础Python的NumPy和p3已安装的Gerbonara/Shapely，启动时先做依赖探测。运行输入、输出和日志保存到 `.local/pcb-runs/<工程>/<批次>/`，布局草稿位于 `.local/pcb-designs/<工程>/`；p3原始设计、`dist`和运行指针保持只读。

这里的生成采用已登记参考电路与用户布局源码，布线/检查由官方工具执行；联网Agent不会直接替用户编写或批准PCB源码。所选检查通过不代表原生KiCad DRC、工厂DFM、完整电源/MCU模拟或实物验收通过。自定义产品备注保留为人工审查项。完整支持范围、真实试跑与失败记录见[PCB接入记录](docs/maintenance/2026-11-18_VSCode_PCB接入.md)。

## 联网查资料

硬件讨论、自定义器件和固件Agent都可调用DeepSeek官方搜索与网页读取，继续使用现有Pro模型和加密保存的API凭据。可直接输入：“请联网搜索ESP32-S3官方硬件设计指南，读取相关网页并给出来源。”`search_catalog`仍只查本地器件库，联网资料不会自动增加Wokwi支持或改变确认状态。

聊天区顶部显示搜索/读取进度，答复下方的“本轮联网来源”可展开查看标题与URL，点击来源在外部浏览器打开。这里只打开当前工程实际查询记录中的公开HTTP(S)来源，原Markdown链接仍按普通文本显示。联网来源在新任务或切换工程时清空，运行报告保存本轮来源元信息及查询状态。

每轮至多6次搜索/读取工具调用，单次搜索最多5项；长网页每次返回12000字符，可继续读取。请求超时或接口失败会明确返回错误，不自动重试。PDF或动态页面可能无法由网页接口提取，需查找官方文本资料；联网查询不执行网页代码或下载脚本。搜索/Fetch使用DeepSeek独立工具接口，按官方规则另计用量，见[官方说明](https://api-docs.deepseek.com/guides/search/)。

默认开放联网工具；如需关闭，可在本机 `configs/environment.local.json` 的 `deepseek` 节设置 `"web_search_enabled": false`，重载窗口后生效。密钥继续使用原加密存储，不填写在该配置中。实现与本轮真实验证见[联网接入记录](docs/maintenance/2026-11-18_DeepSeek联网接入.md)。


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
node tests/test_panel_followup.cjs
node tests/test_panel_layout.cjs
node tests/test_panel_research.cjs
node tests/test_panel_pcb.cjs
```

命令行主 Agent 能生成预览请求；自动启动插件由 VS Code 页面完成。独立 `smoke_build.py` 不调用模型，不启动插件。`smoke_stdio.py`用精简PATH和故意污染的旧IDF环境验证与页面相同的后台通信及真实编译。

环境检查只检查本机依赖和凭据可解密性；不能证明 API、编译、图形或行为已经通过。插件 `command_dispatched` 仅表示启动命令已发送；请在模拟器中实际按下/松开按钮验收。

## 源码与记录

ohmlet原版的独立本地复现与固定版本入口见[复现说明](integrations/ohmlet-reference/README.md)。该参考应用尚未接入主线页面，3D交互与图形验收状态按路线图分别记录。

| 位置 | 职责 |
|---|---|
| [claw2/agent.py](claw2/agent.py) | LangChain 循环、工具、流式事件、用量、取消和最终结果 |
| [claw2/model.py](claw2/model.py) | 保留 DeepSeek 工具消息的 `reasoning_content`，兼容已锁定依赖版本 |
| [claw2/projects.py](claw2/projects.py) | 工程文本读写、哈希冲突检查、修改前副本 |
| [claw2/firmware.py](claw2/firmware.py) | 独立 PlatformIO 环境、跨板型编译、源码/固件哈希、预览请求 |
| [claw2/server.py](claw2/server.py) | 常驻 Python 的 JSON 行通信，无监听端口 |
| [claw2/design.py](claw2/design.py) | 持久方案、两次用户确认、接线检查、文件锁定与GPIO基础检查 |
| [claw2/specialists.py](claw2/specialists.py) | 分离的硬件讨论Agent、自定义器件JSON Agent |
| [configs/hardware_catalog.json](configs/hardware_catalog.json) | 带公开来源的本地器件/引脚/属性目录 |
| [component_database/](component_database/README.md) | 新建文件式器件数据库：70项基线元数据、来源追踪、7个社区候选；独立检查/搜索，尚未切换页面目录 |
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

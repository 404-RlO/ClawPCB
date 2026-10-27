# Hardware-CLAW 2 路线与验收

更新：2026-10-27。当前实现为0.2硬件协商版，原project_claw主线未改。

入口决策：按用户当前选择，以VS Code页面为日常主入口；Codex插件保留为实验入口，不作为主流程前置条件。

## 已接入

| 能力 | 实现与状态 |
|---|---|
| 器件浏览 | 70项官方公开目录快照，60项含已提取/核对引脚；记录来源、日期、器件属性。不是全部Wokwi器件全集。无引脚定义的条目不自动接线 |
| 多板型 | ESP32、S2、S3、C3、C6对应官方板型配置及ESP-IDF构建目标；当前新增C3已实际构建及打开图形，其余配置不等于逐板完成验收 |
| 硬件讨论 | 独立LangChain硬件方案Agent，多轮消息在工程外保存；只提供目录查询与提案工具 |
| 确认流程 | 用户确认硬件后才能提出接线，用户确认接线后才能写代码/编译；版本校验拒绝旧方案确认。模型没有确认工具 |
| 接线与代码 | 精确端点检查、重复线/基本电源短接检查；锁定确认图纸和配置；对常见GPIO写法做基础检查 |
| 自定义器件 | 独立JSON Agent生成定义；可导入JSON或JSON+WASM，原始定义在`.local/custom-devices/`。JSON-only阻止预览，不假装有行为模型 |
| 构建与预览 | 目标来自确认方案；切换目标保留旧构建。CMake编译作业池默认4、链接1；已有工作区重载后自动续接Wokwi。预览复核当前确认方案与文件哈希 |

## 当前验收证据

下列自动化测试确认只用于独立`flow_c3_check_20261027`及临时夹具，不代表替用户确认真实工程。

- 初始分析：用户级备用DeepSeek脚本真实执行，`deepseek-v4-pro`、thinking enabled / high、未额外设置max_tokens。结果`.local/delegations/hardware-flow-result.json`，`finish_reason=stop`。读取7个必要源码文件，没有发送凭据或私人会话。
- 硬件讨论：真实调用`0f57b12278e0473398f19ec5dc5a1ae7`，5次模型调用，15.448秒，15805 tokens；提出C3/LED/电阻清单并等待确认，未创建固件源码。首轮提出了错误电阻属性`resistance`，后续加入官方属性表校验，测试拒绝此键；测试夹具改为官方`value=220`后继续。
- 接线讨论：真实调用`3effb6b5aac94c21a95745b2a7305adc`，3次调用，18.176秒，10891 tokens；提出GPIO4→220Ω→LED→GND，保留`wiring_confirmed=false`，未写源码。
- 独立JSON Agent：首轮`2bb996bfc7e848928b08a853cfa918ed`达到图递归限制，未生成有效器件，失败记录保留。修复上下文隔离并使递归预算与8次调用预算匹配后，真实调用`c6bbdf14ad5d429bb8966a5152526f5d`用2次调用、7.720秒、3079 tokens成功保存`example-light.chip.json`；只有引脚和range控件，没有WASM。
- C3源码生成：真实模型在`5f9222abf2964ad88039fa1fe2fa72e9`写入GPIO4亮/灭各1秒代码，构建后段失败且执行中断，没有完整最终报告，不能计为通过。说明在`.local/hardware-c3-initial-interruption-note.json`，原始日志保留。
- C3独立编译复查：`0f6f842e42cd4345a1277b8fda4224ca/report.json`，真实ESP-IDF目标`esp32c3`，退出0，103.152秒，模型调用0。
- 新页面：Computer Use实际观察到旧工程未确认时生成/编译按钮禁用，切换已确认的独立测试工程后解锁；看到硬件清单、接线表、JSON Agent对话和阶段标识。
- 页面编译与自动预览：`288271af151845a8b29186dbe66f468a/report.json`，62.712秒、编译退出0、模型调用0。CMakeCache确认`esp32c3`与compile=4/link=1作业池；预览`90560b13cfa04f4b93062a69868b3ded/status.json`为`command_dispatched`。工作区加入固件目录并重载后，实际自动打开官方Wokwi，观察到ESP32-C3、绿色LED和电阻电路。不是只根据启动回执判定图形通过。
- 测试：31项Python检查中30项通过、1项因Windows无符号链接权限跳过；另5项桥接、6项续接检查通过。结果见`.local/hardware-tests-final.log`及对应Node脚本输出。JSON-only即使固件编译替身退出0也不派发预览，确认失效的启动请求被桥接阻止。替身检查不计作真实模型或模拟器行为证据。
- 综合本机记录`.local/hardware-flow-validation.json`：页面禁用/解锁、C3真实编译、工作区重载续接、实际模拟器图形分别标注。根AGENTS.md、README.md、.codex/config.toml可读，DeepSeek约定保留，文档链接检查无缺失。

目录来源：[官方支持硬件](https://docs.wokwi.com/getting-started/supported-hardware)、[官方板定义](https://github.com/wokwi/wokwi-boards)、[diagram.json格式](https://docs.wokwi.com/diagram-format)、[自定义器件JSON](https://docs.wokwi.com/chips-api/chip-json)、[自定义行为模型](https://docs.wokwi.com/guides/custom-chips-to-wasm)。

## Codex本地插件（0.1.0）

- 已创建并通过Codex CLI安装启用`hardware-claw2@hardware-claw-local`；11个MCP工具复用现有硬件/接线门禁、DeepSeek Agent、文件限制、编译缓存和官方Wokwi桥接，未上传工程或凭据。使用见[插件说明](../codex-plugin.md)。
- 安装后启动器已真实完成MCP握手、工具发现与环境检查；经工具启动`test3`真实编译成功，13.623秒、模型调用0，运行`ce642ffad46242dabba80f6071e8bdf2`。记录`.local/plugin-smoke.json`；不是当前聊天已加载新插件的证明。
- 两次确认使用宿主elicitation用户表单，没有模型可传入的同意参数。表单接受/拒绝/取消、旧版本、代码门禁、长任务取消与重启状态已做替身检查；当前Codex聊天中的真实表单交互仍待用户使用验收。
- Wokwi首次URI调用打开专用VS Code工作区；用户手动Open后，请求`d9424090e13142849d1000c47c8beee8`回执为`command_dispatched`。实际看到ESP32、DHT22、蜂鸣器电路，用户另行确认模拟器正常打开；未验收所有报警逻辑或实物。
- 完整检查48项（47通过、1项Windows权限跳过）；随后插件最终11项检查全部通过，含用户处理URI后刷新pending回执。安装、编译、交接与图形证据汇总在`.local/plugin-validation.json`；原始smoke记录保留。

## 插件0.1.1：不使用Computer Use

- 按用户要求，插件技能、MCP宿主指令和项目规则明确禁止本流程调用Computer Use/CUA/Sky、截图及鼠标键盘自动化，故障处理也不走此路径。
- VS Code/Wokwi沿用本机CLI与官方插件URI交接，仅查询任务回执；图形及原生提示由用户手动确认。已安装0.1.1；12项插件检查通过，其中新增启动路径检查使用测试替身验证CLI参数与回执，不算真实模拟器验收。
- 安装包、已安装技能和真实MCP握手/环境工具均已核查，记录`.local/plugin-updates/0.1.1/validation.json`。旧版包保存在同目录`before-0.1.0.zip`，原始仿真证据不改。

## 插件0.1.2：开发留在Codex

- 去掉原生确认失败时回退VS Code页面的引导；需求、硬件/接线确认、代码、编译与修复均在Codex聊天推进。表单失败仍不批准，改在Codex内检查插件与elicitation支持。
- 技能和MCP指令要求生成/编译默认preview=false，仅用户明确要求Wokwi时才打开VS Code承载图形模拟器；不使用Computer Use。
- 已安装0.1.2，安装后MCP握手与环境工具已核查；13项插件检查通过，新增开发流程检查通过替身表单/编译结果验证不启动VS Code进程，不代替真实宿主表单验收。记录`.local/plugin-updates/0.1.2/validation.json`。

## 插件0.1.3：确认通道修复及收尾

- 现场记录中原生确认调用约7–8毫秒即返回accepted=false，未等待用户；其前端未展示原因仍未确定，不再笼统要求反复重启。
- 默认改用Codex聊天提问，绑定方案版本和随机编号；后端只读指定本地会话中的新user消息校验批准。原生elicitation保留为可选诊断，返回动作/耗时或错误类型/RPC码。无模型可传的同意文本或布尔值。
- 完整58项检查中57通过、1项Windows权限跳过；含实际stdio MCP原生表单协议往返。随后修复Windows索引`\\?\`路径表示兼容，相关8项检查通过；这些自动回复均为测试夹具。
- 当前聊天的真实用户回复已通过安装版MCP核验，`button_led`从revision2进入revision3：硬件已确认、接线未确认，未生成固件或编译。用户回执证明和结果在`.local/plugin-updates/0.1.3/real-user-confirmation-result.json`；没有改写原始Codex会话。插件当前按用户选择作为实验入口保留。

## 下一阶段四项

- [ ] 自定义器件：补齐行为C/WASM生成、编译与验证，形成可运行的模拟模型。
- [ ] 多板与器件验收：逐板、逐器件验证编译及Wokwi行为，明确已通过范围。
- [ ] 模型调用提速：减少重复读文件与无效调用，精简讨论上下文并记录耗时。
- [ ] UI状态展示：清楚区分已确认方案、已验证结果与待验证项。

## 剩余边界与后续路线

- Arduino/AVR、Pico、STM32可浏览目录，尚无本机构建适配器；C5等beta板未接入。尚未逐板验证S2/C6，也不能把目录出现等同于端到端支持。
- 自定义器件Agent目前生成JSON定义，未自动实现/编译行为C或WASM。导入WASM只校验格式和文件头，行为需独立验证；JSON-only即使固件能编译，也不启动仿真。
- GPIO校验是常见写法的基础检查，不能证明动态C/C++计算永不越界；电压、上拉、驱动能力、启动/存储引脚等仍需核对。没有把本机工具路径约束称作操作系统沙箱。
- 图形已打开并观察到LED不同状态，未做精确闪烁周期测量、所有器件行为或实物烧录验收。
- 无自动回滚。硬件/接线变更需重新确认；旧工程不自动认定已确认。原始运行证据保留。

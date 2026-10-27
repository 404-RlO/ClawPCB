# 第一版实现与验收

本页保留首版历史。当前能力路线与新增验收统一维护在[路线图](planning/Hardware_CLAW2_Roadmap.md)。

## 如何阅读

1. `integrations/agent-panel/media/panel.js`：用户点击开始，把需求和工程名交给扩展。
2. `integrations/agent-panel/extension.js`：启动常驻 `.venv` Python，经过标准输入输出交换 JSON 行消息；不向页面发送凭据。
3. `claw2/server.py`：接收 run/cancel/create/list，在事件循环中运行一个任务。
4. `claw2/agent.py`：`create_agent(model=..., tools=...)` 构建 LangChain 循环；`astream_events` 提供模型输出和工具进度。模型提出工具调用，本地工具执行并返回结果，再由模型决定下一步。
5. `claw2/projects.py`：文件相对路径、扩展名、链接、体积与哈希检查；写入前保留副本。
6. `claw2/firmware.py`：调用本机 ESP-IDF 导出环境及 `idf.py build`；编译成功且源码和固件哈希未变化时生成预览请求。
7. 主扩展把固件目录加入工作区，并调用独立桥接的命令；桥接复核信任与所有输入哈希后调用官方插件。`status.json`记录交接状态。

参考：[LangChain Agent](https://docs.langchain.com/oss/python/langchain/agents)、[ChatDeepSeek](https://docs.langchain.com/oss/python/integrations/chat/deepseek)、[DeepSeek思考工具回传](https://api-docs.deepseek.com/guides/thinking_mode/)、[VS Code Webview](https://code.visualstudio.com/api/extension-guides/webview)。

## 实测记录（2026-10-26）

- 真实模型：`.local/runs/06ac0880829541629dd5a50aa14860a3/report.json`。`deepseek-v4-pro`，thinking enabled / effort high，实际 read_file → write_file → 最终答复，3次模型调用，输入3286 + 输出432 = 3718 tokens，7.014秒；工具思考字段回传2轮。输出包含思考token，不额外估算费用。
- 本机 ESP-IDF 5.5.4：`.local/build-check/report.json`；ESP32-S3按钮LED工程真实首次编译退出0，260.632秒，生成ELF、应用BIN、bootloader和分区BIN，预览所需文件逐一SHA256。
- 单元/集成测试包含实际 LangChain 图 + 替身模型循环；它验证编排，不算真实API证据。Windows符号链接测试若当前账号无权限会跳过，报告如实记录。
- 环境与两个扩展安装：`.local/environment-report.json`。环境检查通过不代表仿真行为通过。
- 真实模型调用真实编译：`.local/runs/f71a0288c3094e32bdbea995e1d6cb86/report.json`，4次模型调用、7178 tokens、22.832秒，实际build_firmware退出0。
- VS Code页面已实际渲染并连接Python；第一次页面任务遇到0思考token轮次无字段的兼容错误（0048c3...），随后修复；下一次页面任务到达build_firmware，但在环境导出阶段60秒超时（943ce0...）。失败原始报告保留。
- 编译修复：独立Python、IDF、工具与Git路径；清除继承的Python/MSYS/其他IDE环境，使用精简系统PATH；子进程stdin关闭；环境准备限制30秒并单独显示状态。`.local/runs/2853fdad9da24ce6ab3f692e7926c660/report.json`经常驻stdio后端在故意污染的父环境中真实编译退出0，环境3.458秒，总7.357秒，模型调用0。
- 18项Python测试：17项通过、1项因无符号链接权限跳过，包含模型取消、截断不执行工具、后台协议存活、独立编译无模型、环境隔离、文件边界/冲突/备份、思考字段回传、固件哈希门禁。结果见`.local/test-results.log`。另有3项桥接协议替身检查通过，未启动真实模拟器。
- 用户按Escape停止Computer Use后，停止界面操作。最新修复已安装；需重载VS Code窗口生效。修复后的页面完整重跑、官方Wokwi实际启动、图形和按钮行为尚未验收；不得把测试替身的command_dispatched当成实际启动。

### Wokwi自动打开修复（同日22:01）

- 后续用户任务`40265739b54e4ea5acdd13cb6a80fd42`真实编译成功并生成`ac16547cb39a4d3290d28ce8d39aa1e5`预览请求；桥接失败。所有源码/固件哈希仍匹配。
- VS Code扩展日志显示，21:52:59加入固件目录后扩展宿主终止，恰好打断官方Wokwi激活。这是从单目录切换成多目录工作区时的生命周期问题。
- Agent扩展0.1.1：在更改工作区之前把待启动请求存入VS Code globalState（仅本机路径与时间）；在相应工作区启动或目录变动后续接，防止重复派发，1小时过期。新增“重新打开Wokwi”，为上次成功编译请求创建新的尝试目录，不调用模型、不修改旧失败记录。桥接0.1.2增加具体失败阶段。
- 6项续接检查、3项桥接协议检查通过。替身检查与实际模拟器验证分开记录。
- 实际点击“重新打开Wokwi”后，`6fafa88c515dcb48d9dd4fa37695a58c/status.json`记录`command_dispatched`。Computer Use实际看到官方Wokwi Simulator面板、ESP32-S3、电阻、按钮和点亮的绿色LED；已有许可证可用，无须重新登录。独立记录`.local/wokwi-open-validation.json`。
- 此次确认“实际图形打开”，尚未验收闪烁时序、按钮行为或实物；旧失败请求及报告原样保留。
- 再次实际点击Agent页面“仅编译”验证自动路径：`a5e8ba83ac7b4344a57a95126b84e9b5`任务9.177秒编译成功、模型调用0，自动生成`17136105bb624992a869213777775591`请求，桥接`command_dispatched`；无需点击重试按钮，VS Code自动切到官方Wokwi面板并显示电路。记录`.local/wokwi-auto-open-validation.json`。单目录转换重启场景由续接测试覆盖；本次实际工作区已含固件目录。

## 已知边界

- 2026-10-26按用户要求取消本机8192输出token限制：MCP委派客户端、用户级备用PowerShell脚本、主Agent和本机配置均默认省略`max_tokens`，采用DeepSeek服务端默认。保留历史8192截断记录。当前已加载旧代码的MCP进程和Python后台须重连/重启才会采用修改；旧MCP连接期间使用已更新的备用脚本。未更改思考模式、重试、任务调用次数或超时。

- `langchain-deepseek==1.1.1`接收思考字段，但继承的消息序列化丢失该字段；`ThinkingDeepSeek`补齐回传。仅在用量明确reasoning=0时允许空字段，其余工具轮次缺失字段仍停止。升级依赖必须重新验证适配层与真实工具循环。
- 原始思考只在当前模型上下文内保留，不写日志；报告只存计数、用量、耗时和精简结果。默认禁用 LangSmith tracing。
- 进程取消终止编译进程树，不回滚已经完成的文件修改。每个任务独立，没有持久聊天记忆。
- 编译与仿真由可信本机工程执行，路径工具限制不等于操作系统沙箱。
- Wokwi许可证、图形、按钮行为和实物烧录分别验收；本轮不烧录实物。

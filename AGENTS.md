# project_claw2 协作规则

- 新项目从头设计；主线已为 VS Code Webview + 本地 Python LangChain create_agent + DeepSeek 主 Agent，不把旧平台当新实现。旧 project_claw 保留。
- 默认 VS Code + ESP-IDF + 官方 Wokwi；当前板型配置覆盖ESP32/S2/S3/C3/C6，实际通过状态以证据为准。不添加 Wokwi CLI 前置流程。编译、启动回执与实际图形行为分别记录，用户手动验图形。
- 密钥使用用户级加密存储，不写入项目、命令参数、日志或报告。configs/environment.local.json 只存本机路径和非敏感参数；不复制认证、许可证或运行会话。
- DeepSeek（DS）：复杂初始分析、多文件阅读、大量生成优先委派，Codex 核查关键结论、执行修改与测试；不要完整解题后再委派或重复分析，简单操作直接做。
- 用 deepseek_delegate.delegate，显式 model="deepseek-v4-pro"；thinking.type="enabled"、reasoning_effort="high" 由本机补丁发送。不额外设置输出token上限，省略max_tokens，使用DeepSeek服务端默认；不自动重试，失败/截断如实说明。files 传必要绝对路径，不先全文读入再转发。
- MCP 缺失先查 .codex/config.toml 和项目加载；备用 $env:USERPROFILE\.codex\tools\deepseek-consult.ps1，显式 -Model deepseek-v4-pro、思考开启，默认不传-MaxTokens。旧MCP连接未重启时改用已取消本地上限的备用脚本，直到重连。两路不可用说明原因，不声称已委派。
- DS 仅返文本，不直接改文件/执行；不发送密钥、完整私人会话或无关数据。费用估算不等于实测 Codex 额度节省。
- 保留根 AGENTS.md、README.md、.codex/config.toml，新增约定更新本文件。按需读资料，保持说明简短；整理检查规则和链接，历史原始证据不改。
- 新实现位于 claw2/；页面在 integrations/agent-panel/；实际固件 workspace/；运行记录 .local/。新工程为空白，板型与接线由确认方案生成，旧固定模板不再保留。使用 .venv/Scripts/python.exe，依赖锁定在 requirements.lock.txt。
- 不记录或展示完整reasoning_content；模型内部工具消息回传保留该字段。验收分别记录真实API、编译、插件回执和图形/行为状态，不把替身测试当真实模型或仿真证据。
- 加入固件目录可能重启VS Code扩展宿主；先持久化待预览请求，在匹配工作区启动后续接。重试创建新尝试目录，不覆盖历史失败回执。
- 硬件讨论→用户确认硬件→接线讨论→用户确认接线→代码/编译；确认只能来自用户操作，模型无确认工具。变更方案需使旧确认失效，不绕过后端门禁。
- 官方目录、JSON-only草稿、导入WASM行为模型分开标注；JSON不等于可仿真。自定义JSON Agent与固件Agent分离，草稿不能触发Wokwi预览。测试工程的自动化确认仅是测试夹具，不能当作用户工程验收。
- 当前路线与验收统一维护在docs/planning/Hardware_CLAW2_Roadmap.md；docs/first-version.md保留首版历史，不把后来结论改写成当时结果。
- 本地Codex插件在integrations/codex-plugin/，适配服务claw2/plugin_service.py与plugin_server.py复用现有门禁。确认默认采用Codex聊天提问，后端只读指定本地会话的原始user消息，验证方案版本、随机确认编号和新回复后批准；原生elicitation为可选通道。不接收模型可传的同意文本/布尔值，不得改原始会话或状态伪造确认。未找到回执保持待确认，不误报用户拒绝。插件任务/副本存.local/plugin-*；不上传凭据或运行资料。安装走scripts/install_codex_plugin.py及Codex CLI，勿手改插件缓存。
- 用户要求本项目插件流程不使用Computer Use/CUA/Sky、截图或鼠标键盘自动化，包括启动、检查及故障备用路径。启动VS Code/Wokwi只用本机CLI与官方插件URI交接，查询任务/回执；图形、信任、URI授权和许可证提示由用户手动确认。工具缺失时刷新插件，不改用电脑操作。
- 插件的需求、硬件/接线确认、代码、编译和修复均在Codex聊天推进，不要求用户打开VS Code；原生表单失败时使用聊天提问及真实user回执通道，禁止回退页面批准。生成/编译默认preview=false，仅用户明确要求运行Wokwi时才打开VS Code承载模拟器。原VS Code页面仍作为独立入口保留。
- 用户已选择日常以VS Code页面为主入口，Codex插件暂作实验入口保留；优先完善主入口体验，不把插件的额外确认和加载流程作为主线前置条件。

# Hardware-CLAW 本地 Codex 插件

插件ID：`hardware-claw2@hardware-claw-local`。源文件在`integrations/codex-plugin/hardware-claw2/`。
这是复用本机project_claw2和PlatformIO的本地插件；当前版本0.1.4，未发布公共目录、未上传工程或凭据。

0.1.1起，技能与MCP指令明确禁止本流程调用Computer Use、截图及鼠标键盘自动化。VS Code通过本机CLI启动，Wokwi通过官方插件URI交接；只读取任务回执，实际图形由用户确认。工具缺失或启动失败时也不自动改用电脑操作。

## 使用

1. 在Codex本地聊天选择 **Hardware-CLAW** 插件；安装后若旧聊天没有新工具，重新打开应用并新建本地聊天选择插件。
2. 输入：“新建alarm_demo，我想做温湿度报警器，请先帮我选择开发板和器件。”
3. Codex查询目录、展示清单，通过聊天中的问题请求你确认硬件；之后展示接线并再次请求确认。0.1.3默认不依赖MCP原生表单。
4. 两次确认后，在Codex中让现有DeepSeek Agent生成固件，或通过受限文件工具作小修改；编译统一使用PlatformIO和缓存，ESP32保留espidf框架及最小组件构建，日志与修复也留在聊天里。
5. 0.1.2起，生成/编译默认不启动仿真；只有你明确要求运行Wokwi才打开VS Code承载官方模拟器。其余开发步骤无需打开VS Code。工作区信任、许可证和图形行为由用户完成/观察。

首次URI交接可能出现“Allow Hardware-CLAW 2 Wokwi Preview ...”安全提示，需要用户手动Open。点击后继续查询原job_id即可更新回执，无需重新编译或重复启动。

示例补充：“编译并打开Wokwi”“查看这个任务的进度”“取消当前编译”“代码没改，直接重新打开Wokwi”。

0.1.3的确认请求返回`awaiting_user`和绑定当前方案的随机编号。Codex用聊天提问工具展示问题；你选择“确认硬件/确认接线”，或直接输入工具给出的带编号确认短语。后端随后只读指定Codex本地会话的原始user消息，验证问题编号、方案版本及回复时间，再记录批准与消息SHA256。不接受助手转述的同意参数，不读取其他会话或上传聊天内容。

原生elicitation保留为可选诊断通道；现在会区分宿主action、耗时、异常类型和RPC错误码，不再只提示反复重启。未找到真实用户回执仍保持待确认；不能编辑会话或状态绕过批准。此校验是应用层确认，不是对可任意改写本机会话文件的进程提供操作系统级防护。原VS Code页面作为独立入口保留。
JSON-only自定义器件仍没有模拟行为。Arduino/Pico/STM32仍需另接本机编译适配器。

## 安装与维护

先运行scripts/setup_platformio.py准备PlatformIO，并保持官方Wokwi及桥接扩展可用，再执行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe scripts/install_codex_plugin.py
```

安装脚本校验清单、技能和包结构，注册本地marketplace，并通过`codex plugin add`安装；不直接修改插件缓存。
机器定位配置在`~/.codex/hardware-claw2-location.json`，只含项目路径；可通过`HARDWARE_CLAW2_ROOT`覆盖。
移动项目后重跑安装脚本即可更新定位。插件启动器使用系统Python引导已有`.venv`，不复制模型Key。
需要重装同版本时使用Codex支持的移除/安装流程；不手改缓存。

运行数据：`.local/plugin-jobs/`保存任务状态，`.local/plugin-edits/`保存文件修改前副本，`.local/plugin-workspaces/`保存专用VS Code工作区；已有运行与编译记录保留在`.local/runs/`。
服务重启后未完成任务标记为interrupted，不自动重试。当前不要在多个Codex聊天或VS Code页面同时修改同一固件工程。

## 接口与验证

12个MCP工具：environment、projects、catalog、requirement、propose_hardware、propose_wiring、request_confirmation、complete_confirmation、files、custom_device、start、job，统一使用`claw_`前缀。
编译/模型/预览用start立即返回job_id，job支持0–20秒等待和取消。默认generate/discuss/device使用DeepSeek；build/preview和直接文件修改无需模型API。

```powershell
.\.venv\Scripts\python.exe scripts/smoke_codex_plugin.py
# 仅适用于已由用户确认的工程；不会代替用户批准：
.\.venv\Scripts\python.exe scripts/smoke_codex_plugin.py --project test3 --preview
```

真实验收与未完成项记录在[路线图](planning/Hardware_CLAW2_Roadmap.md)。单元测试中的表单回复是测试替身，不能当作真实用户确认或当前聊天已加载插件的证据。

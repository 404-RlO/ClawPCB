# ohmlet 本地原版复现

本目录保存固定版本和复现入口。原版源码及其依赖位于`.local/references/ohmlet/`，独立Node运行时位于`.local/toolchains/`，均不进入主项目Git仓库。运行结果位于`.local/ohmlet-reproduction/`。

这是独立参考应用，尚未接入Hardware-CLAW页面、器件目录、确认状态或Wokwi；其中示例和模拟结果不代表用户工程的确认或固件执行。图形与交互由用户手动验收。

2026-11-16用户实际试用反馈：支持的芯片太少、操作有卡顿，当前体验未满足需求。卡顿根因未经性能采样确认；本目录保留复现证据，是否复用场景层需重新评估，不能以构建/测试通过视为体验通过。

在project_claw2根目录使用PowerShell：

```powershell
.\scripts\ohmlet_reference.ps1 -Action Setup
.\scripts\ohmlet_reference.ps1 -Action Verify
.\scripts\ohmlet_reference.ps1 -Action Preview
```

浏览器访问`http://127.0.0.1:4173`；`-Port`可指定其他端口，默认仅监听本机。前台预览用Ctrl+C停止。`-Action Status`只检查固定提交、锁文件、许可证和运行时。

- 上游：[JENW1N/ohmlet](https://github.com/JENW1N/ohmlet)，固定提交`02a5a72183d1630ff3d52a122414f44feb47fcce`，MIT许可证。代码、许可证及资源保留在原版目录；实际提取模块前仍须逐项保留署名和资源来源。
- 依赖使用上游`package-lock.json`和`npm ci`，不随`latest`自动更新。固定版本与SHA-256见[upstream-lock.json](upstream-lock.json)。
- 使用独立Node 22.23.5；系统Node 18下类型检查和构建通过，但路径追踪相关测试受CJS/ESM兼容错误阻断，保留首次失败日志。独立运行时不改全局Node或其他工程依赖。
- `Verify`在独立进程运行路由测试，再串行运行其他测试文件，覆盖全部上游测试，保留原有断言和500ms/800ms性能阈值。本机默认并行与单进程串行复查都曾发生路由计时超限，原始失败记录不覆盖；单独运行路由测试通过。构建中的Anthropic SDK浏览器externalization警告仍保留，AI功能未验收。
- 原版AI面板仍存在，本次不填写或迁入API密钥，也不调用AI。普通搭建、内置示例与模拟无需模型；后续主线集成继续使用Hardware-CLAW原有Agent和凭据管理。
- 默认先验收实时Performance/Enhanced模式。Studio是渐进式静帧渲染，不把静帧画质当作运行中帧率保证。

后续只读接入以`IBreadboardScene`为候选边界：`mount`、`setLayout`、`setCallbacks`、`setSelection`、`dispose`；`setTelemetry`待有实际数据源时再适配。场景仍依赖上游器件目录和面包板几何，不等于已支持ESP32或任意开发板自由布局。

用户手动检查：页面能显示面包板；旋转/缩放；加载内置示例；点选元件和端点；运行/暂停示例观察LED或示波器；分别尝试实时与Studio模式。记录实测结果后才能更新图形验收状态，不使用截图或鼠标键盘自动化代替。

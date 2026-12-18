# VS Code PCB参考流程接入（0.5.0）

用户授权根据project_claw3接入后续步骤。本轮在主线project_claw2新增第六个PCB阶段，复用p3固定tscircuit、布局/封装参考和检查函数。自然语言需求到任意新电路的通用生成尚未实现；当前为明确约束下的S3参考适配器。

## 备份与目录

修改前备份166个源码、测试、文档及公开器件档案文件，核对SHA256，保留修改前Git状态与已安装0.4.2扩展/VSIX。另记录p3的82份源文件/参考文件哈希及用户工程/产品记录保护哈希，不备份凭据或私人会话。位置：[pcb-integration-20261118T143504887725Z](../../.local/backups/pcb-integration-20261118T143504887725Z/)。

| 位置 | 职责 |
|---|---|
| [pcb.py](../../claw2/pcb.py) | 适配条件、产品/接线绑定、草稿、任务编排、批次、哈希和产物读取 |
| [pcb_s3_worker.py](../../scripts/pcb_s3_worker.py) | 在批次快照中调用p3原始物理及Gerber检查函数；不重写检查阈值 |
| [server.py](../../claw2/server.py) | PCB命令、单任务互斥、进度事件及取消；复用现有stdio，无新增监听端口 |
| [agent-panel](../../integrations/agent-panel/) | 第六阶段、批次选择、PNG预览、布局源码编辑、检查状态与导出 |
| `.local/pcb-designs/<工程>/` | 可编辑参考布局草稿，重置前保存history副本 |
| `.local/pcb-runs/<工程>/<runid>/` | 每次运行独立输入/输出、日志、summary和哈希；重检也创建新批次并记录父批次 |

p3原始circuits、references、dist、latest指针不会作为写入目标。每个工作快照仅建立一个指向p3 `node_modules` 的明确依赖junction，复用固定工具和原tsconfig；不复制整套依赖。其他输入和产物路径拒绝链接及越界。基础Python用于p3铜层工具所需NumPy，p2虚拟环境仍承担主线服务；依赖探测记录Python/NumPy/Gerbonara/Shapely版本。

## 适配范围与绑定

必须通过既有硬件/接线确认和已应用文件契约，产品候选为当前有效版本。硬件为S3 DevKitC-1、唯一按钮、红色LED、330Ω电阻；实际连接核对GPIO4→按钮2、按钮1→GND、GPIO5→电阻1、电阻2→LED A、LED C→GND，允许左右同号按钮脚与S3多个GND端点的等价名称。按器件角色建立实例到物理端点映射，不把新工程强制冒名为button_led。

主板形式固定为S3-WROOM-1-N16＋AP63203，5V输入、3.3V/0.5A目标、70×56mm双层板、GPIO4按钮/GPIO5 LED及3.3V UART。产品形式、数值或接口不匹配时拒绝运行；其他器件/板型（例如test_lock Nano）显示不适配。产品备注不由模板解释，明确保留人工审查。

提交时校验设计revision、产品revision和候选有效性。运行绑定方案哈希、产品指纹、参考指纹、草稿/快照哈希、p3检查脚本/参考及运行工具哈希、worker和基础Python哈希。完成或读取时重新核对；运行中变更使结果stale。产物按工程/runid/固定key读取，核对范围、路径、大小和SHA，预览只允许真实PNG，SVG不注入Webview。扩展再次核对文件路径/哈希，导出由用户选择保存位置。失效或失败批次不能作为当前制造输出下载，历史报告/图片仍可查看。

## 实际执行流程

1. 复制当前草稿与公开参考/检查脚本到批次work；依赖探测并连接固定node_modules。
2. 原始TypeScript检查；官方source、pin_specification、netlist、schematic-placement、placement。
3. 官方build，使用PCB PNG、原理图PNG、SVG和5分钟布线预算，不使用ignore-errors等降级选项。
4. 核对实际板尺寸/层数、结构化错误，执行官方shorts和pcb-style。
5. p3 `verify_module`及路由检查，核对82个物理端口、完整网络、原库封装几何、元件参数、天线和所选走线规则。
6. 内部生成Gerber、KiCad、可读网表，检查ZIP完整性，保留原生BOM/PnP；另附采购未验收的参数补充表。
7. p3 Gerbonara/Shapely检查实际Gerber，执行开路/短路故障注入自检，核对连通、开窗丝印、越界和天线区域。只有这些检查通过才允许对外保存候选制造文件。

每个命令记录退出码、有效退出码、耗时与日志；额外检查SchematicPlacementIssues，避免命令退出0却包含诊断。日志/响应有大小限制；超时或取消复用现有进程树终止逻辑，无自动重试。重检沿用父批次已核对的电路和预览，重新执行检查/导出，不重新布线。用户可编辑独立草稿中的位置后重新生成；改变器件、拓扑或固定尺寸超出本适配器范围，会被检查阻止。

## 真实试跑与失败记录

下列试跑在备份verification内的独立工程执行，硬件/接线确认仅为测试夹具，不代表代用户确认真实工程。没有调用模型、写实际固件、启动Wokwi、发布或下单。

| 运行 | 结果 |
|---|---|
| 隔离CLI探测 | 官方source检查及实际build成功，生成真实PCB/原理图PNG；不单独算整板验收 |
| 初始TypeScript依赖解析 | 通过paths映射隔离依赖时引发上游类型解析差异，失败日志与配置保留；恢复原tsconfig并采用明确junction后通过，没有放宽类型检查 |
| 首次完整批次 `cf741856…` | 官方检查及导出成功，p2 venv缺少NumPy导致独立铜层步骤失败；记录147.735秒，导出权限保持关闭 |
| 修复环境后的新批次 `794b2277…` | 16个命令阶段完成，125.922秒；官方检查、82端口物理核对、Gerber及故障注入通过，11项产物登记 |
| 重检批次 `58683f42…` | 新建父子批次，47.579秒通过，未重新build/布线；真实产物路径/哈希读取通过 |
| 取消批次 `ecc356d3…` | 实际CLI执行期间取消，2.64秒退出，输入/日志/中断命令记录保留 |

详情：[生成摘要](../../.local/backups/pcb-integration-20261118T143504887725Z/verification/live-pipeline-summary-v2.json)、[重检与取消](../../.local/backups/pcb-integration-20261118T143504887725Z/verification/live-recheck-cancel.json)。BOM采购可用性和一处复位逻辑线宽提示保留，未用隐藏警告换取通过。

完整Python测试142项中140通过、2项因Windows符号链接权限跳过；新增15项覆盖不支持方案、旧版本、实际尺寸不符、失败不导出、快照/产物变化、草稿保留、历史批次、取消及stdio分发。Node的PCB交互/文件边界、原后续流程/布局/联网、桥接/续接和语法检查通过。夹具不计作实际路由或图形证据；真实CLI结果另列如上。程序记录位于同目录 `verification/`，没有使用CUA、截图或浏览器自动化。实际页面预览、编辑器保存对话框和用户新工程体验待重载后试用。

采用了p3自带[tscircuit技能](../../../project_claw3/.agents/skills/tscircuit/SKILL.md)，DeepSeek v4 Pro初始审阅成功，Codex核查并修正了脚本ROOT/工作快照接入细节。所选检查不替代KiCad原生DRC、工厂DFM、完整电源/MCU模拟、启动/温升/RF或实物验收，这些层保持未执行/缺模型，不自动晋级参考电路资格。

更新后执行 **Developer: Reload Window**，选择已确认S3工程，在产品主板阶段填入并保存S3参数，再进入PCB阶段。通用新器件电路、AI自动改写PCB、自动解读产品备注等后续能力见[路线图](../planning/Hardware_CLAW2_Roadmap.md)。

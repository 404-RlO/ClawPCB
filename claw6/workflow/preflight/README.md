# Claw6 双层 K 板首次合板

适用于 K 组 dev 双层、无走线派生输入。前提是已配置同级 claw5 基准环境、KiCad、Node 和 PowerShell。沿用 [主 Agent 分工](../first/lead.md)。程序负责读取、计量、拒绝有冲突的计划和按坐标写回。主 Agent 与各模块 Agent 亲自定位置、层、折点和过孔。禁止读参考板、其他方案及 heldout。

## 主 Agent 的固定步骤

1. 核对开发集来源与空白输入，记录分母、通过标准和版本。在 claw6 下执行 `node workflow/preflight/start.cjs 新批次名 题目.json 初始角.json`。题目含 case、name、origin_mm、size_mil、fixed、permanent、via_mil。永远保留锁定件与安装孔，仅按本题机构约束固定其他器件。初始角文件只含可动件的局部坐标角，保留原面。进入对应 runs/批次/work/板号R。
2. 看 input/task.json、survey.json、local-courts 和 pad-polys。从 plan.template.json 建 plan.json。交代电流路径、返回路径、关键距离、锚点、端口、分层与各区独占铜范围。随器件移动的板框切口必须归主 Agent 锚定。允许交给原地铜区处理的网名必须明确写 allow_pour，现支持 GND 和 Earth。
3. `node ../../adapter/dispatch.cjs plan` 后读 plan.svg 与 preflight.json，再运行 `node ../../adapter/view.cjs lead before` 看图。亲自画 modules/lead.json。执行 `node ../../adapter/dispatch.cjs preview` 读公共线图与检查。遇阻只能在派发前重分区或调整公共设计。检查历史按方案与公共几何哈希留存。
4. `node ../../adapter/dispatch.cjs brief` 重新检查并锁定。然后分别执行 `node ../../adapter/check.cjs lead check`，看 after 图，`node ../../adapter/check.cjs lead seal`。记录 owners.json，使用独立上下文的真实子 Agent 每区一人。只发本题公共信息、tasks/本区.md 和本区工具，不得查看同伴设计。每人看 before 图、亲自画自己的模块、check、看 after 图、seal，实在失败就 record-failure。禁止修改已交接的设计或替换失败题。
5. 全部交回后只执行一次 `node ../../adapter/finish.cjs freeze`。看首次整板图，然后 `node ../../adapter/finish.cjs measure`。重验用 `node ../../adapter/finish.cjs audit`。在根目录用 `node workflow/preflight/verify.cjs runs/批次` 核对页面。报告每区检查版本数、首次整板结果与原生警告。不得用修稿覆盖首稿。

## 检查器边界

- 真实板边来自 KiCad 轮廓多边形，包含内切口与圆弧离散误差。检查两面的原生庭院，缺失面按实际焊盘凸包或机械孔估计，缺图需披露。固定件走原生板规。板边、异网、禁布等仍以完整重铺和重开为准。
- 放置检查求连续可行范围的外界，使用各方向庭院、焊盘内切圆、同面凸障碍和分区面积，空集才拦截。没有搜索落点，也不保证多个器件能同时放下。
- 通道检查只覆盖公共正交铜线形成的部分截面。依据必须跨过的网络、最小线宽和净距计算容量上限。两层截面错位时要求铜区截面稳定、一层封满且中间不能换层。不会替模块找路，没报警也可能走不通。
- Layer 1/2 为正背面，0 是双面孔或机械对象。CAM 按实际贴片面采样，镀孔连接双面。无网铜焊盘仍参与库存、位置、原生检查，不能当信号探针。检查通过仅代表基础电气连通性待复核。仍须核对器件模型、机构可达性、丝印、回流、载流、功能和制造。
- 运行 `..\claw5\.venv\Scripts\python.exe -B workflow/preflight/regress.py` 在独立副本重跑上批回归，可附加历史 claw6 根目录和新报告目录。历史复放不计入首次成绩。

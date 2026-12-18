# B10 地铜复核扩展

[第一次实验记录和候选工程](../../runs/gnd01/README.md) · [四版交互对照](../../runs/gnd01/report/original-core01-combined01-bridge01.html)

本扩展接在 v1 的 review 后。它调用 Claw5 的 ground_cam 和 pcb_plane.distances、wave，依据本次快照的实际 Gerber、镀孔、焊盘和已复开的板计算几何路径。代码不生成布线、过孔或候选位置。v1 的锁定文件及早期证据保持不变。

## 已有结果

在 claw6 根目录运行，复核原生回执、Gerber、版本哈希和已生成的测量报告。支持离线审计，不重新打开嘉立创。

```powershell
node workflow/flow.cjs audit
node workflow/ground/run.cjs audit gnd01 original core01 combined01 bridge01
node workflow/test.cjs
node workflow/ground/test.cjs
```

## 下一轮

只用于 B10 第二轮固定布局。新实验先按 [v1 流程](../README.md) 初始化。以下示例以新实验名称和新快照为前提。所有测量均写入 runs/实验名/report/快照名，拒绝覆盖。未通过原生和铜面连通检查的快照不能进入此步骤。

```powershell
node workflow/flow.cjs init gnd02 round2
node workflow/flow.cjs review gnd02 before
node workflow/ground/run.cjs measure gnd02 before

# 主 Agent 把报告中的实际铜面图、问题地脚和分工发给子 Agent
# Agent 自己在活动 modules 内画图、检查、返修并交接
node workflow/flow.cjs review gnd02 after
node workflow/ground/run.cjs measure gnd02 after
node workflow/ground/run.cjs compare gnd02 before after
```

默认只允许地网改变。独立的 C_HSYNC 对照可在 measure 命令最后添加明确参数 C_HSYNC，仅允许这条信号的底层中心线变化，信号过孔和顶层须保持不变。若修改别的网络或改布局，需要另立实验边界和对应检查。省略参数不会自动放宽要求。

- measure 需要同级 claw5 的既有 Windows 环境或 CLAW5_HOME。需可用的 Python、NumPy、Numba、Shapely、Pillow、Gerbonara 和 Windows Arial 字体。CAM 的中间缓存由 v1 建立。本次使用 pcb_plane.py SHA-256 aa4d97a153c76e3aeef9dbaa88d6f31aa78ca007f85d6a00ed7fc353131b1216，ground_cam.py SHA-256 1ff05d034dadce5987cdf7dedd408df19ef6f2cf63f95315cdbb59686a218fe0。
- access-*.json 逐脚列出距离、换层点和路径。access.json 比较基准。pair.json 是独立的 U17 脚间路径。measurements.json 保存局部去耦、晶振和接口投影等附加指标。各图在同目录。局部测量沿用 workflow/evidence 的 B10 口径。
- compare 按命令顺序生成独立 HTML。切换版本保持视野。模型选项影响到主地的路径和汇总数据，U17 两脚之间使用固定模型。审计核对测量文件摘要、PCB 和 Gerber 绑定、逐脚差异和统计。要独立重算请使用新快照。
- 把三个模型、最差脚、每个变差点、相邻地脚、局部去耦、信号覆盖、原生和制造结果一起交回。P90 达标不能替代逐项验收或 3D 和实测。

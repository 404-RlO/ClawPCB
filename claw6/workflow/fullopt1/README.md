# Claw6 fullopt1 · 通过后的自主优化

本次独立入口为 runs/fullstudy02。原 fullv1、iterate-v2、原试验、学习系列和基准均保持只读。六个开发题是同题复测，复用 fullstudy01 同一批前的通用提示，不把重复题写回 fullmain。盲设计由六个新上下文分别管理四个新上下文。总控已参与过参考比较，仅担任调度、验收与统计，不向设计者提供历史几何或参考结论。隔离靠独立上下文与访问约定，不是系统沙箱。

## 版本和运行

从 Claw6 根运行，PY 表示 ../claw5/.venv/Scripts/python.exe -B。已封存批次不能再初始化。复用到新批次需另立批次清单、独立目录和新线程，更新入口路径与计时起点。

1. 先查 node workflow/flow.cjs audit、node workflow/iterate/flow.cjs verify、PY benchmarks/fullpcb-v1/tools/bench.py verify。PY workflow/fullopt1/init.py 排他建目录，核六个输入哈希、导出、经验快照、基础验收规则和工具锁。
2. PY workflow/fullopt1/watch.py 独立处理整板回执，复用原盲包、bench.py、KiCad 和 iterate/cam.py。设计者只读当前题下的 input、brief.md、experience.md、本人及公共工作与本板反馈。用 KiCad Python 运行 draw.py。完整命令和显式坐标格式见 brief.md。模块 JSON 与局检分别留档，绝不能在局检提前完整合板。连续编号 R0、R1、…、R10、…，无固定轮数。新稿从原始题面和本次显式模块生成，不能从参考或历史工程载入。
3. 每轮保留工程、模块、原生补铜和重开、CAM、接地分量、图示。仅将本轮结果送至对应题 feedback。无宏复查只辅助诊断，不覆盖默认结果。地覆盖是外层非地直线中心线投影到相邻层已连接地铜的比例，忽略弧、内层、孔及电源平面。无指定地网则不适用。
4. 每轮由板级 Agent 记录目标、实际基版、得失和选择。首次原生清零后在 optimize.json 标记，主动复核并落实有工程意义的优化，必要时可全部推翻重做，从历史最佳回退时继续编号。不允许用少孔短线抵消装配、规则、关键网回流、供电与制造风险。机械和跨区需人工核对。连续两次无提升，或有证据支持无安全收益或工具限制，可停。单板 60 分钟为保护预算。不能为用满预算虚构轮次。已通过的稿件不能被失败稿覆盖。best.json 是设计负责人对每轮的判断，全部失败只存诊断最佳。保留原始机械、网络、封装、规则和完整检查。没有生产放行功能。
5. PY workflow/fullopt1/seal.py test 验证数字排序和失败版本拒绝。按题号调用检查单题。无参数检查全部、生成 freeze.json、将最佳工程复制到 best/题号，重复执行为只读比对。各版本 PCB 与企图交付的 PCB 必须匹配复开实测的 SHA-256。通过后才可用 KiCad Python 运行 compare.py measure，随后 PY workflow/fullopt1/compare.py 生成图；以 fullstudy01/evidence.json 核对旧版与参考，按相同 KiCad 复开工程测量。details.py 汇总指标，render.py 生成板面预览。参考用已隔离的原批复开稿，避免重复导入旧格式导致 UUID 浮动。全程不将参考几何交给设计团队。
6. usage.py 仅读取线程关系和计数，从本次 user turn 开始抵扣总控历史，严格筛选本轮子线程。optimization 的计时采用板级 optimize.json 的创建时间，以数值事件时间切段，跨界事件、结案与复核包含在内。输入含缓存。独立汇报与上批的总体差和本批阶段量，不能相加。额度为账户级读数。

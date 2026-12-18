<p align="center">
  <strong>简体中文</strong> &nbsp;·&nbsp; <a href="pcb-gallery.en.md">English</a>
</p>

# 工程图集

[返回首页](../README.md)　 / 　[查看 Claw6 工作流](https://github.com/404-RlO/project_claw2/blob/codex/claw6-auto-pcb/claw6/START.md)

## 01　LQ14F-B10 · 双层布线

封面和下图都按 R5 的实际器件位置、焊盘、过孔与走线坐标绘制。青色为顶层，蓝色为底层，金色为焊盘和过孔。为便于追线，图中隐藏了铺铜。点击原图可查看位号。

[![LQ14F-B10 双层走线全图](assets/b10-routing.png)](assets/b10-routing.png)

从左侧两个 USB 接口向右，可以依次找到主控、底部的相机接口和右侧四路继电器。原生工程保存重开后完整飞线与 DRC 错误均为零，CAM 复核 108 网连通。USB2 两种插向在串阻前仍各有约 0.93 mm 的长度差，端到端信号完整性尚未验证。

## 02　双晶振 · 地铜覆盖与同层护地

[![R5 实际地铜及晶振局部。左侧 X1，右侧 U12](assets/b10-clock.png)](assets/b10-clock.png)

左侧黄色为 X1，右侧粉色为 U12。深青色显示实际顶层地铜，亮绿色显示主动布设的地线。沿 X1 上方的长引线向主控看，可以看到外侧有一段没有连续护地。

四条晶振信号在底层都有连续参考地。这个结果回答了“信号下方有没有地”，同层护地还要逐段检查。现在两种协作模式都要求独立审查员单列晶振引线、护地开口和双层禁入区域。

[查看 B10 晶振规则](https://github.com/404-RlO/project_claw2/blob/codex/claw6-auto-pcb/claw6/rules/LQ14F-B10.electrical.json) · [查看终审清单](https://github.com/404-RlO/project_claw2/blob/codex/claw6-auto-pcb/claw6/workflow/vision/DISPATCH.md)

## 03　P096 · 同一块板的两次布局

两次独立设计都使用同一份 KiCad 题目输入。留意主控与右侧排针的相对位置，以及八路信号从主控扇出的方式。

<table>
<tr><th width="50%">装配预览</th><th width="50%">正反面铜层</th></tr>
<tr>
<td><a href="assets/p096-assembly.png"><img src="assets/p096-assembly.png" width="100%" alt="P096 两版装配预览，上为正面，下为背面"></a></td>
<td><a href="assets/p096-copper.png"><img src="assets/p096-copper.png" width="100%" alt="P096 两版铜层，上为正面，下为背面"></a></td>
</tr>
</table>

局部看图组累计回传 223 张图，多于原版的 117 张，但总像素数从 1.06 亿降到 6,000 万。按未缓存输入加输出计算，新增 Token 减少约 9.45%，用时增加 6.8 分钟。每组只跑了一次，布局和返修轮数也有差异。

装配图来自渲染。U1 在预览副本中使用同外形、不同裸焊盘的替代模型，标记为 DNP 的 R21 也可能显示。该图不能作为装配验收依据。

# 看图约定
新开发题先读同目录 DISPATCH.md 与 dispatch.json，分工按 DISPATCH.md，优先于 brief.md 内固定派单说明。以下候选复核与 a/b/c/d 的要求仅用于 1+4+1。1+1 由 lead 看全部候选并自审，独立审查员只在封存后进入独立目录。所有看图都用以下函数，保留完整 SVG、原生检查和原理图页。先看图再改图，每轮实看更新。未变化部分复用本人已看记录。只用本板目录。
首次 functions.exec 设置如下，wd 用本板绝对路径，actor 用自己的 lead 或 a/b/c/d。各线程分别设置。
    store("wd",String.raw`本板绝对路径`);store("actor","lead");store("see",(await tools.exec_command({workdir:load("wd"),cmd:"Get-Content see.js -Raw -Encoding utf8"})).output)
之后例如
    await eval(load("see"))("sch --png sch-1.png","empty")
    await eval(load("see"))("view_idea1","view_idea2")
    await eval(load("see"))("a1","a2")
    await eval(load("see"))("R1 --base R0","R1 --full final","3d --png top.png")
只传本人有权查看的本板标签，参数使用英文简单文件名，无空格。输出 F/B 和近似绝对毫米范围。reuse 指同人已看或本批像素相同。看不到图片时检查工具报错，必要时 --again lost 重发。不得伪造回执或直接重读未变化的图。
- 主设计师先看完整原理图、空板及所有候选两面。仅主设计师看全套。主设计师选两套可行入围案，写 shortlist.json 如 ["idea1","idea3"] 后，只派 a 独立看这两套并复核。其他人选案后再启动，只看选中方案本区和需要的公共图。设计师复用 a。不变的原理图按之前阅读复核，必要时可重看。
- 选案后主设计师在派工前写 regions.json，键 a,b,c,d，各值为本人绝对毫米 [左,上,右,下] 或多个框的数组，覆盖通道和跨区端点。二级调用 "view_获选名" 先看本区。局检和合板复核自动带 2 mm 周边。视野不足可传 --box 50,60,70,75 指定实际范围，或 --full boundary 说明跨区例外。不要用示例坐标设计。
- 返修用同前缀递增标签如 a1,a2。默认比较上个连续编号的两面，局检只看本人区域内发生变化处，自动带约 1.6 mm 周边。基线不同或回退时 --base 真实基线标签。首次查看某版若缺上下文，用 --base none 查看本区。outside 提示区外也有变化，核对跨区连接、长线和地回流，必要时扩大范围，并交接给主设计师。查看同一内容无需重复发图。渲染差分不能替代网表或 DRC。
- 主设计师必看 R0 完整双面。后续整板默认差分，重排或全局回流问题用 --full replan。最佳交付稿必看 "R编号 --full final" 双面和两面 3D。异常回退或强制查看记录原因。3D 和原理图 PNG 也经 see。所有原始输出写在快照目录以外。没有看图次数上限。

- 隔离规则对全体设计者生效。严禁运行 list_agents 或浏览全树状态，可能显示历史任务的成品摘要。只按本人派出的相对任务名收发消息、等待或续派。将此限制写入每个二级任务。

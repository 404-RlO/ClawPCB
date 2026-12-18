# Claw5 固定佈局跨板布線

從 Claw5 根目錄執行。每份輸入目錄需有去線的 `board.kicad_pcb`、`board.kicad_pro`，原工程有 `board.kicad_dru` 時一併保留。輸入不得有走線或獨立過孔。輸出必須是新目錄。沿用專案的 KiCad 10、Zig、Freerouting 2.6.0 及 requirements-pcb.txt 環境。固定佈局與預設控制組只使用本機檔案。自動佈局的 [AI 逐板決策實驗](../../../docs/pcb-intent.md) 僅在明確指定 `--ai` 時呼叫 Codex，亦可啟用 `--plan` 離線重放。

```powershell
.venv/Scripts/python.exe benchmark/evaluator/bench.py route-fixed benchmark/results/my-new-run benchmark/results/fixedSample01/blind/K05 benchmark/results/fixedSample01/blind/P046 --jobs 2
```

- 批次預設兩個工作執行緒，可選 1 至 4。依銅層數分流。多層 Java 預算預設每題 60 秒，可用 `--timeout` 設定。輸入識別或原生驗證失敗會在 batch.json 留下非通過結果，批次回傳非零。
- 雙層使用 [route.py](route.py) 和 [search.c](search.c)，按原生連通分組處理重疊焊盤及地銅。主布線迴圈每題至多五次搜尋或重鋪，搜尋單步最多 160 輪、180 秒。控制參數 seed=202、price=5、via_cost=1350。單題可執行 `route.py --help`，`--raw` 保留未精簡候選供對照。網格 0.1 mm，限制 500 萬個平面格點以內，預設要求相同的有效尺寸。多線寬須另加 `--multi-width`。超出範圍即拒絕。雙層並未覆蓋差分配長、電源載流或所有自訂規則。
- 多層使用 [industrial.py](industrial.py)。只處理暫存 DSN 中的封裝圖形路徑及小於板級硬下限的間距。即使求解器回傳成功仍檢查日誌、會話內容、重鋪、重開與原始專案規則。超時留下的部分佈線一律阻擋。
- 各題的 result.json、candidate/checks.json、refill.json 及 reopen.json 供追查。hard 表示固定佈局及連通與 DRC 的基礎條件，不等於綜合驗收。必須再核對忽略項、警告、幾何、逐層銅面、回流、電源、製造及裝配。只有 REVIEW 可交人工審查。原生報告有截斷風險，完整飛線以重新開板的 GetUnconnectedCount(False) 核對。不得用較短線長抵消斷線、短路或地銅品質損失。
- [可選接地縫合](stitch.py)使用已通過基礎檢查的單題完整輸出目錄，加一個新目的目錄及明確指定的地網名稱。兩地網不會合併。只在有對側同網實際銅面時，嘗試恢復被分割的地銅。預設上限 24 孔。分析虛擬孤島時只修改記憶體內的試算副本。實際候選從原輸入重建，重新檢查飛線、規則、警告分類和逐網逐層面積。不得用這項試算代替逐腳回流檢查。

```powershell
.venv/Scripts/python.exe benchmark/evaluator/portable/stitch.py benchmark/results/my-new-run/P046 benchmark/results/my-new-stitch GND
```

測試可執行 `.venv/Scripts/python.exe -B -m unittest discover -s tests -p "test_portable*.py"`。不覆蓋既有 pilot 對照及國賽板 fresh_route 驗收。

## 全局預規劃及順序控制

預設雙層入口從相同去線輸入各做一次分階段搜尋與一份無規劃對照。保留 planned 和 control 兩份工作目錄，只有通過 [compare_plan.py](compare_plan.py) 的整板或整網重組候選才能取代對照。預設會增加計算時間。僅需預覽可直接執行以下第一行。第二行另加一次加權排序試布，兩種模式共用一次局部重組預算。

```powershell
.venv/Scripts/python.exe benchmark/evaluator/portable/dispatch.py INPUT_DIR NEW_PREVIEW_DIR
.venv/Scripts/python.exe benchmark/evaluator/bench.py route-fixed NEW_RESULT_DIR INPUT_DIR --explore-order --jobs 2
```

- [functional.py](functional.py) 使用器件、網類、網名和焊盤分布估計功能組，合併物理導通端點後構造最小生成樹。分組為推斷，不能授權換腳、配長或修改原規則。
- [dispatch.py](dispatch.py) 從解析後的實際雙層障礙圖估算各格可容納線數與需求。粗網格未找到通道時有限度回查細網格。編束使用每網最長的樹邊，按兩端次序拆開會交叉的子組。預留只改尋路代價。主模式先排電源與地，再排關鍵網、成組信號和其餘網。階段內優先分按電氣、稀缺、集束、出口受限和阻塞程度分別加權 30 / 25 / 20 / 15 / 10。加權模式可跨階段排隊。
- [search.c](search.c) 首輪按 dispatch.txt 執行。後續衝突網按衝突量調整優先級，第 7 輪減弱預留，第 25 輪起恢復混排。走線實際位置與預測通道可以不同。最終以原生結果驗收。
- [module_select.py](module_select.py) 追蹤整網替換會占用的其他網路，一併檢查相依組。逐層複核集束，逐地網逐層核對地銅面積和原有直接接觸的焊盤。保存的 plan.html、plan.json、execution.tsv 為候選的主搜尋規劃及軌跡。decision.json 標示是否採用，含多輪搜尋記錄。預覽的網數可能因先試地孔和重鋪而改變。
- 單題 route.py 可用 --no-plan 跳過全局規劃。--no-bundle 和 --raw 用於更早階段的對照，也會跳過全局規劃。輸入不可包含先前走線。預覽不替代 DRC 或逐腳回流驗證。

## 雙層預設集束

[route.py](route.py) 在原版通過基礎檢查後啟動 [bundle.py](bundle.py)。每份搜尋的原始結果保存在其子目錄 unbundled，候選與驗證在 bundled，最終專案仍在 candidate。decision.json 記錄兩版數據和逐層選擇。單題命令的 `--no-bundle` 可關閉集束並保留原有精簡，`--raw` 同時跳過精簡。已有帶完整證據的雙層結果可傳給 `bundle.py <base> <dest>`，兩個目錄須相互獨立，目的目錄必須全新。

1. [align.py](align.py) 校正局部線距，[lanes.py](lanes.py) 沿同層相關信號搜尋並行線及等距轉角。依線寬和間隙生成四組候選，重鋪後依地網、銅層分別篩選。名稱與網類只提供啟發式辨識，未明確標記的敏感信號需人工核對。程式介面支援在 data 提供 protected_nets 和 alignment_groups。
2. [register.py](register.py) 嘗試同時移動三至八根同組線段。計算各進出段允許的位移交集，排除既有障礙與組內互撞，保持端點、過孔、層、線寬和方向。使用 [cohesion.py](cohesion.py) 比較伴行長度、至少三線等距長度與同步轉角對。三項均不得減少，至少一項要增加。
3. 採用前由 [verify_bundle.py](verify_bundle.py) 從去線工程重建，核對檔案、規則、佈局、過孔、走線簽章、完整飛線、原生重鋪和重開結果。另限制每網每層地銅減少不超過 0.01 mm²，總長增加不超過 0.5%，橫豎比例降低不超過 0.5 個百分點，短段、折點及直角不得增加。最多驗證三個候選，沒有合格改善時保留原版。檔案不一致或原生工具執行異常需查看記錄。
4. 集束指標只量測幾何。並行越長，越需檢查相鄰信號耦合與實際回流。保留電源、地、時鐘和差分對等受保護網路。未改動多層流程與國賽板的獨立驗收。

## 共用模組與整組回退

以下命令適用於固定佈局、已移除全部走線及過孔、各網有效布線尺寸相同的雙層 KiCad 輸入。各輸出目錄須全新。若僅需直接從空板推斷模組，第二行命令可將 `--module-contract PREVIEW/modules.json` 換成 `--shared-plan`。原分階段方式、`--no-plan` 對照和多層流程仍保留。

```powershell
.venv/Scripts/python.exe -B benchmark/evaluator/portable/shared.py INPUT PREVIEW
.venv/Scripts/python.exe -B benchmark/evaluator/portable/route.py INPUT RUN --module-contract PREVIEW/modules.json --replay-limit 4
.venv/Scripts/python.exe -B benchmark/evaluator/portable/cam.py RUN CAM
```

1. [shared.py](shared.py) 將本板引腳、元件資訊與有效網類交給 [pcb_modules.py](../../../scripts/pcb_modules.py)，輸出 `module-inputs.json` 可用於 [pcb_floorplan.py](../../../scripts/pcb_floorplan.py) 的 `module_inputs`。重複腳號保留各實體焊盤的原生 ID，避免合併不同網路。可載入 `modules.json` 或含 `module_contract` 的同源佈局輸出。與當前空板重算結果不同時停止。這個介面用於綁定相同規則，不能新增尚未適配的晶振、配長或電流約束。
2. [pcb_corridors.py](../../../scripts/pcb_corridors.py) 在全板分層估計競爭、安排供電、參考地、敏感線和總線預留。調度分數採全局優先分 80% 與原遮罩評估 20%。`plan.json` 中 `contract`、`corridors` 包含全板模組與供需，`nets` 僅列出本輪需搜尋的網路。C 搜尋器以 0.1 mm 格點對每條預留分別計費，總線按各線道分開處理。前六輪內依組內衝突總量安排重布，後續沿用逐網協商及混排。預留不會放寬原生間距。用 `execution.tsv` 的 `strip_visits` 看搜尋訪問次數，不能據此推算最終線長。重組前重新核對模組、全局規劃、預留與執行次序。
3. 舊工程缺少板邊或鑽孔等規則欄位時，從 KiCad 解析後的設定補齊。未走線時若第一輪有焊盤找不到合法入口，可依這些焊盤的座標計算共同網格偏移量，在原五輪預算內另試一次。保留原焊盤、板框及間距，偏移量見 `retry-grid.json`。
4. 整版不合格時，從無引導對照執行有相依關係的整網替換。先排除明顯超出原橫豎比例下限的組合，每次都從同一合格對照重建，不會把被拒方案帶入下一次。預設一次，`--replay-limit` 允許一至四次，保留每次重鋪、重開、逐層比較及失敗原因。控制版未通過原生檢查時不宣稱改善。優先查看 `decision.json` 與 `result.json`。
5. [cam.py](cam.py) 獨立核對重開板的走線、規則、佈局、全板飛線及原生報告。依 Gerber Job 和檔頭識別上下銅層，支援自訂層名。比對鍍孔座標、刀徑，按實際銅面和鍍孔連通分量檢查具名焊盤中心、過孔、各段中點。不同網名共用同一實體引腳仍判為衝突，另記錄空板重疊，不豁免。僅支援絕對公制十進位圓孔及 G85 槽孔。未做鑽孔扣除、槽長方向、環寬、絲印、阻焊及逐腳回流驗證。`REVIEW` 僅表示可交人工複查。

2026-12-15 本機實驗保留於 `benchmark/results/contractPortable01` 至 `contractPortable03`。第二輪七塊開發集空板未讀取參考走線或保留集。五塊共用規劃候選原生零錯、完整零飛線，四塊另過銅面探針檢查。P083 的十三組不同網名共腳衝突在空板已重疊，仍阻擋。K12 與 P146 需多檔線寬遮罩，未能完成。L05 控制版有花焊盤錯誤，僅保留獨立實測。第三輪對四塊成對原生合格輸出獨立重放，只有 P005 採用三網替換，其他保留對照。P005 拐點從 117 降至 116，頂底地銅面積各增 19.147 與 0.175 mm²，線長增加 0.049 mm，橫豎比例降低 0.125 個百分點。其伴行覆蓋仍為零。地銅面積無法推算逐腳回流路徑。

批次摘要見 `contractPortable03/cross-board.json`。另以新預覽匯出的 `modules.json` 從 P005 空板重跑，規劃、調度命令、實際執行記錄的 SHA-256 和整板線孔簽章相同。獨立原生與 Gerber 複驗見 `contractPortableReplay/proof.json`、`contractPortableReplay/cam/cam.json`。

## 多線寬與跨板改線

**六板選版更正**見[出線與轉角複查](../../reports/Claw5-visual-review.md)。採用 [appearance.py](appearance.py) 檢查每腳出線偏移、端點落位與配對轉角的間距變化。只有 L05 選用新結果，其餘五板保留原對照。以新報告中的清單執行 `showcase.py --verify`。

以下為兩組獨立操作。先讀[跨板實測與限制](../../reports/Claw5-cross-gain.md)。所有命令從專案根目錄執行，輸入與輸出相互獨立。

```powershell
.venv/Scripts/python.exe -B benchmark/evaluator/portable/route.py INPUT RUN --multi-width --shared-plan --replay-limit 2 --seed 209
.venv/Scripts/python.exe -B benchmark/evaluator/portable/widths.py RUN
.venv/Scripts/python.exe -B benchmark/evaluator/portable/cam.py RUN CAM
```

[widths.py](widths.py) 依有效網路類別分配最多八檔線寬。間距與過孔規格須共用，單一網路全程同寬。通道容量以最寬線保守估算，實際遮罩和搜尋按各網尺寸執行。僅在啟用多線寬的工作副本移除需重新生成的自動淚滴區，依原設定交由 KiCad 重鋪。檢查原有普通銅區、儲存後逐段線寬及工程規則。執行成功時仍要查閱 `decision.json`，規劃失敗會保留合格對照。

```powershell
.venv/Scripts/python.exe -B benchmark/evaluator/portable/cam.py BASE BASE_CAM
.venv/Scripts/python.exe -B benchmark/evaluator/portable/refine.py BASE BASE_CAM OUT
.venv/Scripts/python.exe -B benchmark/evaluator/portable/refine.py BASE BASE_CAM JOINT_OUT --joint
```

- `BASE` 是 Claw5 完整自動佈線結果，須含去線工程、輸入與線孔簽章、原生檢查和 `geometry/frame.json`。兩條改線命令各自從同一對照開始。已有 CAM 目錄經核對後可直接使用。共用模組定義從空板端點重算，存在 `plan.json` 時核對其中的合約；舊結果的規劃檔可用 `--plan-file` 指定在 BASE 內的相對路徑。原生鎖線、明確保護網及敏感類別不能由模組分組解除。
- 預設以 [escape.py](escape.py) 尋找可移動的焊盤落點及合法折線，最多驗證五個候選。`--joint` 改用 [joint_refine.py](joint_refine.py) 同步移動兩條同組線，保留端點和進出方向，最多驗證三個候選。試算未通過時保留原工程。`RETAIN` 回傳非零，失敗原因存於 `decision.json`。各次重建、比較、Gerber、地腳證據分別保存在 `trialN/run`、`check`、`cam`、`ground`。
- [ground_paths.py](ground_paths.py) 由實際銅面扣除孔洞後計算地腳至可達主地銅的幾何路徑。無地銅面時僅能比較固定地端距離。[rotated_cam.py](rotated_cam.py) 可獨立複查旋轉矩形閃繪，保留主檢查的阻擋狀態。
- [showcase.py](showcase.py) 接受清單與全新輸出目錄。每項指定 `id`、`name`、`caption` 和相對清單的 `base`、`run`、`before_cam`、`cam`、`comparison`、`ground`。選填 `focus` 僅控制顯示。加 `--verify` 可重新核對頁面、SVG、摘要及壓縮包內容。工程包中絕對 3D 引用改為相對路徑，另記 `model-paths.json`，外部模型須自行提供。

### 固定接點的整齊度複驗

同一條 refine.py 命令可將 `--joint` 換為 `--straighten`（內部折線重建）或 `--register`（以同組鄰線校正中段），三者互斥。各自使用新輸出目錄。[外觀檢查](appearance.py)亦保護同排斜出線的轉折對齊。對照清單可用 `"detail": "context"` 包含相鄰線段。[跨板複驗與限制](../../reports/Claw5-tidy.md)

### 首輪搜尋前規劃成組出線

`refine.py BASE BASE_CAM NEW_OUT --banks` 使用原空板、模組合約與原搜尋參數獨立重布。見 [跨板結果及限制](../../reports/Claw5-bank-plan.md)。`planned/unbundled/<輪次>/plan.html` 可切換成組出線、調度和負荷，`execution.tsv` 保存引導試探次數。判定以 `review/decision.json` 和獲選的 `review/trialN` 為準。完整搜尋工程屬實驗紀錄，不能直接放行。此模式與其他改線策略互斥。

### 從無走線工程重新佈局到佈線

```powershell
.venv/Scripts/python.exe -B benchmark/evaluator/portable/auto_flow.py SRC NEW_OUT
.venv/Scripts/python.exe -B benchmark/evaluator/portable/auto_flow.py BASE BASE_CAM NEW_OUT
```

[全流程實驗](auto_flow.py)預設僅一份佈局及一次全板搜尋。兩個參數時 SRC 是無走線工程目錄，無需基準，UNCOMPARED 代表有獨立輸出但未做比較，檔案位置見 decision.json 的 design.run。三個參數時使用上述已驗證的自動基準及獨立 CAM。見 [單次佈局佈線及實測限制](../../reports/Claw5-single-pass.md)。輸出必須為全新目錄。只從 BASE 根目錄的去線工程讀取焊盤和固定條件，求解時不傳入可移動器件的原位置。限制為雙層、正交角度且無禁止擺件規則區。保留機構、鎖定及未知封裝。僅在三參數對照模式加上 `--sweep` 時，每種策略最多三個不同佈局，保存於 `opt`，各自從空板搜尋。以 `decision.json` 判斷，RETAIN 或 BLOCK 均回傳非零。診斷排序不表示放行。見 [六板及 B10 結果](../../reports/Claw5-auto-flow.md)。

# 嘉立創四層板的局部佈局與佈線

從 [PCB 佈局與佈線技能](../skills/pcb-layout-routing/SKILL.md) 選擇空板、局部修改或只讀審查。參照 [工程經驗](pcb-engineering-lessons.md) 和 [局部修復](../skills/pcb-layout-routing/references/repair.md) 記錄失敗原因與重驗結果。

目標是先保護機構、電氣與人工修改，再在指定區域比較多組候選。每次都從嘉立創專業版重新讀取目前的板，將新設計放在獨立副本。不要使用舊報告覆蓋本機工程。

## 操作

在 Python 3.12 環境執行下列命令。檔名為範例，單板工作目錄另存。第二步只在第一步回傳 `NEEDS_EDA_CHECK` 時執行。

```powershell
python -m pip install -r requirements-pcb.txt
python scripts/pcb_refine.py evidence/baseline.json constraints.json search.json --out evidence/search.json
python scripts/pcb_stage.py baseline/pcb/PCB1.epcb2 evidence/baseline.json evidence/search.json candidate.epcb2
```

1. 建立基線。從專案副本讀取 footprint、tracks、vias、規則和網表，保留原生圖元 ID。輸入可用 CLI 的 value 包裝。保留原始檔及原報告，重新讀取後更新圖元選取範圍。
2. 用 constraints.json 限制固定器件、焊盤間距、去耦、過孔和必經焊盤順序。用 search.json 表達功能分組、禁區、身體尺寸、位號與重拉範圍。未知網路、缺端點或不支援的焊盤直接停止。
3. 先檢查可行性，再比較加權成本。只接受嚴格改善。無合規改善時回傳 `KEEP_BASELINE`，檢查 rejected，不自動放寬間距。成本改善不保證每個指標都改善，請同時檢查信號、接地與整板長度。
4. 指定 `--lock R7 --lock C8` 可固定多個中心。固定位置仍允許重拉相鄰走線。需要保留手工走線時將其網路寫入 locked_nets 並從修改清單移除，調整相連的移動器件。原生鎖定走線及過孔不可重用。輸出使用新檔名，只有明確指定 `--caption OLD NEW` 才會改版號字串，保留位置和鎖定狀態。
5. 將候選放入新工程副本。以嘉立創重建鋪銅、存檔、關閉重開，核對原理圖、DRC、飛線、規則、端點、線段、過孔和非目標器件。重新匯出 BOM、CPL、網表與 Gerber，獨立檢查銅連通、間距、孔、阻焊、鋼網、絲印及參考平面。不要把搜尋結果當作驗收結果。
6. 使用單板驗證程式產生證據，再以 `python scripts/pcb_review.py RUN` 更新該目錄的 review.html 和 review.json。只允許在新的、完整驗證過的目錄產生 review-binding.json。修改後重新建立基線和結果目錄，不得重綁舊報告。

## 搜尋設定

| 欄位 | 寫法與意義 |
|---|---|
| window、keepouts、no_text | 單一矩形或矩形清單，順序為 xmin、ymin、xmax、ymax，單位 mil。窗口必須在板內，禁區另列 |
| domains、moves | 例如 `{"x":[1500,1515],"row":[2550,2560]}`，配合 `{"R7":["x","row"],"C8":[1640,"row"]}`。共用軸變數即強制對齊 |
| align、pitch、symmetry | 每組含 id、axis、refs。pitch 至少三點，symmetry 兩點另給 center，輸出為 mm 偏差 |
| clusters、bodies | 群名對應位號清單。器件外框以中心為原點，寬高用 mil，包含鄰近固定器件 |
| labels、label_offsets | 固定位號座標與可移動位號的候選偏移。預篩使用水平文字估計框，最後須以實際絲印再檢查 |
| remove_lines、remove_vias、fixed_vias | 可替換線段、過孔 ID 清單，以及固定過孔別名對應 ID。未列入的線段與過孔保留 |
| links、vias | 每條列出 net、width、layer、points，如 `["R7.2","C8.1","U1.4"]`。跨層以共用的過孔別名分段，新增位置由 anchor、offset、diameter、holeDiameter 指定 |
| signal_nets、weights、limits | 信號網清單、成本權重及指標上限。length_mm 只計所選網路，board_mm 包含地線和電源。bends 只計同層同網兩段交點的真實轉向 |
| clearance_mm、body_gap_mm、text_gap_mm、min_segment_mil | 分別限制銅間距、器件間距、文字間距及最短線段 |

測試檔 `tests/test_pcb_refine.py` 含最小可執行案例。搜尋限定頂面貼片平移、直線與 45 度折線，依 links 順序逐段挑選。複雜繞障、旋轉、換面、多分支自動規劃、阻抗與熱設計需另行處理。寫入器只支援單一末尾 PCB 文件，沿用可替換圖元，不憑空新增 ID。

## 人工介入

- `BLOCK` 代表缺證據、來源過期、電氣或製造檢查失敗。須修正並重跑，沒有強制通過參數。
- `REVIEW` 代表進入人工複核。檢查料號警告、相容性欄位、裝配與操作手感。狀態不代表已下單或硬體可用。
- `check-netlists-final.json` 和 `reopened.json` 都要有成功同步、完整 DRC 與未截斷飛線。採集時不設定飛線上限。確認 `total=0`、`items=[]`、`hasMore=false`，獨立計數亦須為零。重開後 `checkedAt` 必須更新，兩份原理圖網表及兩份板級網表各自相同。複核期間若輸入變更，重新採集。歷史資料缺欄時保留原檔，不回填成功值。
- 此複核器使用四層板案例的證據格式。檔名見 scripts/pcb_review.py 的 FILES。單板程式負責原生匯出和 CAM 分析，在成功後使用 snapshot 記錄檔案摘要。摘要偵測後續變更，無法證明上游報告本身可信。其他板型要替換單板檢查，例如接頭 J2 的禁字區。


## 多區域搜尋與同基線比較

在 PCB 依賴之外安裝 CAM 依賴。兩個命令均要求新的輸出路徑。

```powershell
python -m pip install -r requirements-pcb.txt -r skills/jlc-production-review/scripts/requirements-cam.txt
python scripts/pcb_optimize.py evidence/baseline.json constraints.json search.json --out new-plan.json
python scripts/pcb_score.py OLD_RUN NEW_RUN profile.json --out new-comparison
```

- 以 zones 分開管理電源、接口、復位及其他訊號，每區都使用前述搜尋設定。逐區更新障礙物，最後重查移動器件外框、全部焊盤、位號、總長與轉折。區域若共用可移動器件或待刪除線段，先合併區域。這是依序搜尋，並未窮舉跨區組合。
- 用 junctions 的 net、layer、xy 設定受控出線點。links 的 slide_mil 可在兩種最短走法都被擋住時分配斜線或直線段。square_ends 限定允許拉直的圖元 ID，snap_mil 限定投影幅度。只有新端點整個線寬仍在同網焊盤時才可投影。
- 多區域模式固定過孔與器件方向。每區另設 minimum 條件時沿用 min_segment_mil，整板以 whole_board 啟用 board_bends、short_segments 並設 limits。保護網路寫在最外層 locked_nets，盡量把不需改動的訊號鎖住。
- 評分器需要兩次驗證後的完整目錄、同一份 constraints.json 和獨立的 profile.json。檢查基線雜湊、受保護走線的層與線寬、過孔、所有器件相對焊盤及位置。核對製造包兩個內層主多邊形的網路、面積與走線中心交集。內層順序限定 G1 接地、G2 為 3V3。未覆蓋長度包括正常的避空與孔位，不能直接當斷線或阻抗實測。
- profile 的 alignment 每項是名稱、軸、位號或焊盤陣列。centers 使用名稱、軸、兩個端點與中點。protected 是不允許變動的網路，power_targets 引用距離規則，switch_net、fast_bus 指定開關網路與需複核換層的訊號。專案評分假設要與輸出的 rubric 同步維護。分數不能代替工程放行。
- 先讀各網路長度差、轉角差、底層長度和局部退步，再看總分。依賴同一份單板 CAM 與絲印驗證資料格式。切換板型時重新指定規則、功能區與參考平面，禁止套用舊板圖元 ID。


## 規則陣列、成組出線與絲印

1. 固定板框、光學中心、接口、電源與時鐘等既有約束。核對器件的焊盤編號和實際極性。兩個相鄰陰極同網且允許翻轉時，才使用 paired_field。2 至 16 個偶數欄、1 至 8 列，局部座標單位 mil，Y 向下。相鄰 LED 分別旋轉 180°、0°，對向的兩個陰極共用一孔。需同向貼裝、光學方向受限或不同網時保留原佈局。先核對共用孔電流及孔到焊盤的距離。
2. aligned_fanout 接收已排序端點、可用起折距離、過孔與鄰線，搜尋所有線共用的折線位置。按端段最短長度選擇，無解就重新規劃通道。函式僅檢查傳入的障礙，仍需全板驗證。比較過孔、線長、真實轉角、短線、偏角與局部退步，線段數受編輯器切段影響。
3. 修改原生文件時保留行尾格式。實例中原生 PCB 末筆為無分隔符的 POURED，額外的 LF 使重開時 5V 平面失效。即使嚴格格式通過，仍要重建鋪銅、儲存、關閉、重開，檢查飛線總數、DRC、原理圖與 PCB 網表，再按 Gerber 和鑽孔重建實際導通。
4. 以製造檔再次檢查絲印。下列工具讀取嘉立創 GTO、GTS、通孔與槽孔，檢查額外過孔檔是否為鍍通孔子集。marks.json 以標記名對應 [x_mm, y_mm, radius_mm]，使用 Gerber 絕對座標，要求整個圓盤有墨。預設 0.10 mm 為本專案審查門檻。BLOCK 會列出靠近的孔位，REVIEW 交人工核對。此工具未檢查底面、文字語義或器件實體遮擋，應保留位號外框和裝配圖複核。pcb_review.py 會重新分析製造包，舊版快照不會自動更新。
5. 逐顆核對 CPL 角度和焊盤編號。絲印同步後要看實際輸出，特別留意內嵌封裝重新套用時的外框。若另製 CAM 修正版，記錄來源雜湊與差異，勿將修正視為已回寫工程。

```bash
python scripts/pcb_bus.py --cols 16 --rows 8 --pitch 90 --out paired.json
python scripts/pcb_ink.py board-Gerber.zip --gap 0.10 --marks marks.json --out ink.json
```


## 空板重新佈局

從淨化過的局部焊盤、板框、安裝孔和器件網表出發。舊板的中心座標、絕對角度、圖元 ID、走線與過孔不參與搜尋。結構限制由殼體或接插件規格決定。如果允許換邊，記錄變更後的開孔與裝配要求。

```bash
python scripts/pcb_floorplan.py domains.json --out placements.json
```

- bounds 是 [xmin, ymin, xmax, ymax]。keepouts 為相同格式的矩形陣列。spacing 是矩形間距，width 是每一階段保留的最大候選數。單位統一採 mil。
- 每組候選的位號及端子集合必須一致，組內包絡須覆蓋端子。可在 domains.json 頂層加入 `crossing_penalty`，預設為 0。每對嚴格相交的直線投影只加一次成本。比較 `span_mil`、`longest_span_mil`、`crossing_count` 及 `crossing_pairs`（links 的零起算索引），再試佈核對。投影不考慮障礙、層、共線重疊或共用端點。


- domains 按功能組依次給出候選陣列。每個候選的 parts 將位號對應至 [x, y, angle]。boxes 記錄此組互不交疊的包絡，pins 將端子名對應至 [x, y]。penalty 可加入朝向或位置代價。links 的每筆為兩個端子名及正權重。以直線和 45 度線組成的最短距離加上錯位及所選交叉代價排序。已保留的部分候選才會延伸，階段嘗試次數不能當作整板數量。
- 依電路設定組內相對位置、固定端子與布線通道。組內仍須按實際焊盤、孔位、封裝實體進行檢查。對保留的完整方案試佈線，排除碰撞，再按全板線長及功能代價排序。通用搜尋器不負責解讀電路或生成任意拓撲。
- 對應驗證目錄為 out/fast-joystick-r10，floor.py 產生組態，route.py 提供針對該電路的線路拓撲，build.py 選擇候選與建立工程。closed_frame 整組挑選外框，禁止靜默省略其中一邊。用 silk.py 複核原生輸出各邊、位號和接頭包絡。
- 旋轉插座後，槽孔幾何採用 holeRotation。使用 CPL 的 Ref X/Y 核對原點，用 Mid X/Y 核對旋轉後的封裝中心。最終需比較原理圖、PCB、CPL、重開後線段與製造圖形。報告另列變差的網路與未驗證項目。

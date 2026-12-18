# 佈局前的晶振電氣約束

## 雙層板晶振護線與接地圍欄

[國賽板重跑與人工參考對照](pcb-crystal-isolation.md)記錄了雙層地銅、實際護線孔及逐腳回流量測。若從網表重新佈局，見[佈局前的接地空間搜尋](pcb-crystal-placement.md)，可先試排負載、試算護線及圍欄空間。

在基本晶振限制上，可加選 [B10 的圍欄設定](../benchmark/constraints/LQ14F-B10-fence-alt.json)。已佈通、頂面護線連續的板，仍可能在晶振下方完全沒有底層銅。基本檢查的 `CAM_PASS` 只表示原有電氣規則成立。啟用圍欄時，還要檢查局部回流。

1. [預留參考地](../scripts/pcb_crystal_lane.py)依晶振焊盤包絡和板框找出通向周邊的直線通道，連接鄰近的保護區，避開實體通孔。尋路階段按各種線寬與過孔直徑獨立計算底層禁入範圍。遇到絲印長距離遮擋護線，先按實際絲印、孔徑和焊盤留出另一條放孔路徑。原有鎖定護線保留。預留成功後仍可能產生孤島，必須從製造銅面重算。
2. [圍欄選孔](../scripts/pcb_crystal_fence.py)以沿線里程排序合法位置，優先照顧負載電容、端點和轉角，在孔距允許的範圍內減少孔數。若遇障礙，可在孔環仍能接觸護線時小幅偏移孔心。按實際走線、其他網路焊盤與鄰區空間從負載地端延伸，縮窄朝向控制器的開口。若空間不足則保留開口，不穿過訊號。
3. [B10 適配器](../benchmark/evaluator/fresh_route/crystal_isolation.py)保留原線寬規則、位號、網表和所有既有圖元，對新增地線及過孔加鎖。依最終鑽孔集合重排位號文字。原生重鋪、儲存和重開時，重查全板 DRC、兩次完整飛線明細、配長及 Gerber 開短路。位號重排不會解決封裝本身的絲印衝突。
4. [回流驗收](../scripts/pcb_crystal_return.py)在兩層實際 GND 銅面上量測。底層主地取底層面積最大的連通地銅，逐孔檢查頂層接觸、主地歸屬與護線覆蓋。全板地網單一連通不等同於每一孔都直達主地。地腳路徑用 `pcb_plane.distances` 重算，一般網格、細網格與不計 USB 外殼三種模型必須全部通過。原始孔距與扣除實際負載地焊盤銅後的間距分列。

本次試驗要求各區主地覆蓋率至少 95%，負載電容地端到主地銅至多 3 mm，且直接換層一次。護線孔間空檔至多 3 mm，端部空檔至多 1.6 mm，沿中心線的有效連續銅寬至少 0.222 mm。B10 沿用固定 9 mil GND 線寬及 25/15 mil 孔環外徑與鑽徑。這些設定僅用於此板的研究，適用性需由實際層疊、封裝、製程和電氣需求決定。通用幾何模組不讀取板名、工程路徑、人工座標或孔數。現有適配器限定雙層、正交封裝、對齊的兩顆負載地焊盤與頂面開口護線。通道只搜尋直線出口，尚未驗證任意板框與多層參考平面。

重現方式及命令見[整板流程](../benchmark/evaluator/fresh_route/README.md)。舊版停用此選項即可保留原行為。額外全板縫合孔另行處理。局部圍欄合格不能替代整板門檻、起振或抗干擾實測。

Claw5 以同一份 `claw5.electrical/v1` JSON 驅動元件分組、佈局預留、尋路與成品檢查。第一版支援無源晶體與兩顆負載電容，可選並聯回授電阻。未指定電氣規則時保留原流程，方便做對照。

- [B10 規則實例](../benchmark/constraints/LQ14F-B10.electrical.json)及 [JSON Schema](../benchmark/constraints/electrical-v1.schema.json)
- [解析、綁定與區域生成](../scripts/pcb_electrical.py)、[佈局搜尋](../scripts/pcb_floorplan.py)、[嘉立創 B10 適配器](../benchmark/evaluator/fresh_route/electrical.py)
- [B10 固定佈局試驗結果](../benchmark/reports/Claw5-electrical.md)

## 規則如何作用

| 欄位 | 語義 |
|---|---|
| `format`、`units`、`ground`、`source` | 版本、mm、地網、規則來源。實驗參數需與原廠要求區分 |
| `id`、`type` | 每組唯一識別碼與 `passive_crystal` |
| `anchor`、`pins`、`nets`、`loads` | MCU 位號及依序對應的兩個腳號、兩條網路與兩顆負載電容。每顆電容另一端都要接地 |
| `crystal`、`feedback` | 跨兩網的晶體及回授電阻。沒有電阻時填 `null` |
| `layer`、`max_signal_vias`、`exclude_other_nets` | v1 限定晶振訊號在頂層且零過孔，其他非地網在頂底層均須避開 |
| `margin`、`buffer` | 元件焊盤包絡向外擴張的硬邊界與邊界外加成本的緩衝帶。B10 暫用 0.65 mm 和 1.0 mm |
| `guard` | `reserve` 僅預留區域，`ground_u` 另從兩顆電容的地端拉出 U 形護線，開口朝向 MCU |

設計依據見 [GD32F10x 硬體開發指南 AN076 第 3.2 節](https://www.gd32mcu.com/data/documents/applicationNote/AN076%20GD32F10x%20Hardware%20Development%20Guide_cn_Rev1.3.pdf#page=35)及 [GD32F103xx 腳位表](https://www.gd32mcu.com/data/documents/datasheet/GD32F103xx_Datasheet_Rev2.12.pdf#page=39)。區域尺寸與成本均為這次的試驗設定。Schema 供編輯器提示，執行時 Python 另查重複欄位、位號、腳號、拓撲及網路歸屬。

## 在佈局搜尋中啟用

1. 用 `bind(profile, pinmap)` 在沒有座標時取得分組。完整的 `pinmap` 以位號、字串腳號對應網名。晶體與電阻可以有相同拓撲，所以由規則指定角色，在 B10 另以元件庫和封裝核對。
2. 為每顆 MCU 和它的所有晶振組建立一組剛性候選。每個選項在原有 `parts`、`pins`、`boxes` 之外提供 `pads_mil`，每列為 `[位號, 腳號, x, y, 寬, 高]`，含 MCU 全部腳。座標使用該候選旋轉、平移後的板上位置。每種相對擺法需由呼叫端提供。
3. 在 `pcb_floorplan.py` 的輸入 JSON 加上 `electrical` 物件，包含 `profile` 規則物件、`pinmap` 及非負的 `span_weight`。搜尋器在篩選前依焊盤重建區域與通向 MCU 的走線通道，將保守外框加入佔位。其他區塊無論先放或後放都不得侵入。以腳到晶體的直線距離加權排名，設 0 可保留硬限制並關閉距離加權。
4. 候選輸出 `electrical_zones_mm`。佈局搜尋介面仍用 mil，電氣規則與區域輸出用 mm。範例見 [回歸測試](../tests/test_electrical.py)。若無解，調整候選後重搜，不自動放寬限制。

## 重跑國賽板

B10 測試固定原佈局，從無銅線的 Blank 重建兩個區域。完整流程依賴[本機資料和工具](../benchmark/evaluator/fresh_route/README.md)。從 Claw5 根目錄執行，每次使用新的批次名稱及輸出路徑。

```powershell
$py = '.venv/Scripts/python.exe'
$fr = 'benchmark/evaluator/fresh_route'
$rule = 'benchmark/constraints/LQ14F-B10.electrical.json'
$root = 'benchmark/results/LQ14F'
$blank = "$root/phase3/Blank/pcb/PCB.epcb2"
& $py -B scripts/pcb_electrical.py $rule
& $py -B "$fr/electrical.py" identify $blank --out "$root/crystal-groups.json"
& $py -B "$fr/electrical.py" plan $blank --rules $rule --out "$root/crystal-plan.json"
& $py -B "$fr/pipeline.py" crystalTrial01 --rounds 1 --seeds 245 --return-aware --electrical $rule
& $py -B "$fr/electrical.py" audit "$root/crystalTrial01/strict/project/pcb/PCB.epcb2" --rules $rule --out "$root/crystal-audit.json"
```

- B10 適配器支援這塊雙層板的頂面正交封裝、8 mil 晶振訊號及 9 mil 護線。護線中心距異網焊盤至少 0.32 mm，包含線半寬及 8 mil 間距。碰到鄰近焊盤時嘗試加大切角，無解便拒絕。沒有額外生成整排縫合孔。
- 差分對預布、網格搜尋、局部優化與截彎都要避開保護區。按線寬和過孔尺寸擴張障礙，優先搜尋晶振。最終再以實際銅幾何檢查線、弧、過孔及淚滴。保留原生 DRC、整板飛線及 Gerber 檢查。
- `PLANNED` 表示已建立區域，`GEOMETRY_PASS` 表示板檔幾何符合，`CAM_PASS` 另要求匯出後的護線中心線被連通主地銅覆蓋。續跑或補淚滴繼承原規則。更改規則需開新批次。
- 批次保留規則、區域、網格遮罩和雜湊。分別讀取 `strict/electrical.json`、`strict/native.json`、`strict/cam.json`、`strict/ink.json` 及 `stop.json`。晶振檢查無法取代整板目標、回流品質、3D 裝配、起振與干擾實測。

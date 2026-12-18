# Claw5 自動佈局 v1

後續實驗見 [v2 功能分區與局部電路](pcb-regions.md)。

這一版從板框、鎖定件、封裝及網表產生頂層正交佈局。通用求解器輸出候選座標，J 開發題可接實際試佈，B10 另有嘉立創專業版匯出器。所有輸出都留待人工複核。

## 執行

在倉庫根目錄使用已安裝 requirements-pcb.txt 的 Python。每次指定新的輸出檔案或目錄。通用範例不依賴 CAD。

```powershell
$py = ".venv/Scripts/python.exe"
& $py scripts/pcb_autoplace.py benchmark/constraints/placement.example.json --out placement-result.json
& $py benchmark/evaluator/bench.py pilot benchmark/results/j-layout J01 J02 J03 J04 J05 J06 --autoplace
& $py benchmark/evaluator/bench.py pilot benchmark/results/j-control J01 J02 J03 J04 J05 J06 --autoplace --no-style
& $py benchmark/evaluator/bench.py pilot benchmark/results/j-legacy J01 J02 J03 J04 J05 J06
& $py benchmark/evaluator/b10_autoplace.py benchmark/results/LQ14F/layout --native
& $py benchmark/evaluator/b10_autoplace.py benchmark/results/LQ14F/layout-control --no-style
```

J 題需要[已準備的本機案例、KiCad 及 Freerouting](../benchmark/README.md)。只允許 dev 題目。B10 使用本機 LQ14F-B10 空板副本，加入 `--native` 才會以嘉立創專業版無介面模式儲存、關閉、重開並核對網表、飛線與 DRC。原始板和候選輸出不加入版本庫。

## 佈局格式與求解順序

[通用輸入](../benchmark/constraints/placement.example.json) 採用 `claw5.placement/v1`，以 mm 為單位，原點在左下，正角逆時針。輸出沿用格式版本，帶有候選、選擇結果和失敗原因。

| 欄位 | 用途 |
| --- | --- |
| size、step、angles | 矩形板寬高、網格間距與可用的正交角度 |
| parts | 每個位號包含 kind、footprint、局部 box 和 pads。box 為左、下、右、上界，須涵蓋實體與焊盤。每個 pad 為網名、局部 x、局部 y |
| fixed | 位號映射到 x、y、角度。已核定的固定接口可伸出板邊，參考點必須在板內 |
| gap、edge | 封裝包圍盒間距及可動件板邊距 |
| keepouts、reserved | 矩形禁區。前者約束全部器件，後者供前一階段已排定的單元使用，後續可動件不得進入 |
| patterns | 剛性群組陣列。每組有 id、members 和 angles。members 以位號映射局部 x、y、角度，整組平移或旋轉 |
| weights | 指定非地網的正權重。權重影響擺放和估算，不會取消幾何限制 |

1. 先驗證鎖定件和禁區，按網路辨識 LED 串阻、按鍵支路、晶振及重複結構。通用版自動綁定 LED 與電阻。其餘識別結果可供檢查或由板型規則指定組合，尚未自動推導所有相對模板。
2. 優先擺大件、接口與已接到固定件的群組。逐角度掃描合法網格，按同網焊盤距離評估，地網不參與吸引，共用電源降低權重。初排後反向再逐組搜尋。
3. 同類同封裝在 14 mm 內可獲得隨距離遞減的共軸、平行偏好。電阻和電容按同封裝分組，至少四件才統計最近鄰，任一軸偏差不超過 0.10 mm 計為對齊，方向相差 180° 也算平行。此處使用封裝參考點。關閉偏好仍保留剛性群組與禁區。
4. 以加權半周長預篩，開啟偏好時每個對齊及平行樣本分別減 0.55 和 0.10。數值為實驗設定。J 題每輪四個候選，選一個試佈。先查機構、重鋪、重開、排除項及完整連通性，合格者依過孔、直線轉折、實際線長排序。見 pilot.json、selection.json 及 selected.zip。無合格解的題目列在 blocked，不打包。

## 國賽板的先後關係

[板型參數](../benchmark/constraints/LQ14F-B10.placement.json) 和[晶振約束](../benchmark/constraints/LQ14F-B10.electrical.json) 分開維護。原板只保留十件鎖定座標，包含 U17。四路繼電器依接腳網表辨識八種角色，套同一單元，端子朝右，雙 USB 朝左。這些方向和單元偏移由本版設定，仍需核對外殼、插拔與隔離需求。

從 U17 實際引腳枚舉 120 種雙晶振組合，先排除相撞和不符電氣規則的方案，保留 12 種。取訊號跨度合計最小者，保留保護區，再搜尋三種通道間距及其餘器件。三個間距搭配不同種子，不能據此分離間距的獨立影響。位號圖 placement.svg 顯示封裝、焊盤範圍與規劃區，實際尺寸以 CAD 為準。

| 通道間距 mm | 關閉偏好後對齊數 / 73 | 開啟偏好後對齊數 / 73 | 關閉 / 開啟的加權半周長估算 mm |
| --- | --- | --- | --- |
| 11.50 | 36 | 57 | 2236.07 / 2263.25 |
| 11.65 | 27 | 55 | 2258.12 / 2267.95 |
| 11.80 | 28 | 59 | 2277.09 / 2254.05 |

最終選 11.80 mm，67/73 平行。三組對照只比較幾何估算。已選工程原生儲存與重開均為 125 件，網表一致，314 條飛線，422 項 No Connection，其他違規為零。**目前仍為 UNROUTED，整板 DRC 未通過。** 保護區尚未生成實體地線，沒有驗證布通、回流、去耦迴路或等長。位號為暫排，未做絲印、3D 裝配、CAM 或實物驗證。

## J 開發題三輪對照

同一組六題，每種方法每題送三次 Freerouting。舊版同樣用 KiCad 重建完整連通性後套用相同的選版規則。各欄列出實際線長 mm 和過孔數，最後一欄為 v1 重開警告數。

| 題目 | 舊版 | v1 關閉對齊偏好 | v1 開啟偏好 | 警告 |
| --- | --- | --- | --- | --- |
| J01 | 55.798 / 0 | 33.931 / 0 | 36.534 / 0 | 17 |
| J02 | 24.304 / 0 | 22.336 / 0 | 24.539 / 0 | 10 |
| J03 | 117.727 / 4 | 85.776 / 0 | 86.084 / 0 | 31 |
| J04 | 249.728 / 0 | 191.326 / 2 | 221.116 / 2 | 21 |
| J05 | 442.647 / 6 | 378.109 / 2 | 362.626 / 4 | 71 |
| J06 | 151.040 / 9 | 三輪皆有飛線 | 90.912 / 7 | 51 |

舊版、關閉偏好、開啟偏好分別有 15、15、16 輪進入 REVIEW，分母各 18。開啟偏好的六份入選工程均為零錯誤、零飛線，警告仍需逐項複核。與舊版相比總線長從 1041.244 降至 821.811 mm，過孔從 19 降至 13，直線轉折從 279 降至 262。J02 略長，J04 增加兩顆過孔。只看共同通過的前五題，關閉偏好總長 711.478 mm、4 孔，開啟偏好總長 730.899 mm、6 孔。下一步宜讓兩類候選共同試佈，保留電氣與幾何優先順序。

樣本為開發題，未使用盲測或保留集，三輪比較限制的是試佈次數。局部整齊度和線長均無法直接證明人類偏好或量產可行性。

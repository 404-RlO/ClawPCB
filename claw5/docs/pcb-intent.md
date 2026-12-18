# 逐板設計決策與一次求解

本入口適用於已完成接腳、封裝和設計規則的雙層正交 KiCad 去線板。嘉立創專業版目前限 B10 轉接器。未自動選型或匯入原始手冊，未解決的電氣與機構資訊必須標為未知。

## 三種入口

以下命令在 Claw5 根目錄執行，SRC 為空板目錄，OUT、BRIEF 和 CONTROL 必須是不同且不存在的輸出目錄。維持舊版無模型入口，傳入 `--ai` 才透過已登入的 Codex CLI 產生新判斷。使用前須確認該工程的器件、封裝、引腳、網名和固定機構資訊可交給目前的模型服務。從 stdin 傳摘要，無需把整份 PCB 交給模型。CLI 需要支援唯讀沙箱、暫時工作階段、忽略使用者設定與最後答覆輸出。模型失敗或輸出無效會停止該次規劃，不會偷偷改用規則計分。

```powershell
$py = '.venv/Scripts/python.exe'
$flow = 'benchmark/evaluator/portable/auto_flow.py'
& $py -B $flow SRC OUT --ai --forecast --capacity
& $py -B $flow SRC CONTROL --forecast --capacity
```

也可以由目前的 Codex 對話閱讀經過篩選的輸入，依下列提示填寫方案，保留方案後重放。本輪實驗使用這條路徑。保存檔只能證明方案內容及後續執行，無法單靠一份 JSON 判斷作者身份。

```powershell
& $py -B $flow SRC BRIEF --brief-only
& $py -B scripts/pcb_intent.py BRIEF/brief.json
& $py -B scripts/pcb_intent.py BRIEF/brief.json PLAN.json
& $py -B $flow SRC OUT --plan PLAN.json --forecast --capacity
```

B10 使用相同的方案格式。下例兩個批次名僅為示例，不得覆寫舊目錄。

```powershell
& $py -B benchmark/evaluator/b10_autoplace.py benchmark/results/LQ14F/newPlace --ai --route-to newRoute
```

## 可更改的決策

- 由空板導出網表、局部封裝幾何、固定件、板框尺寸及原始輸入摘要。模型看不到可移動器件的舊座標或任何既有線路。電氣及機構原始約束保留，B10 仍使用既有分區與專項規則。
- `claw5.intent/v1` 的每個模組列出實際成員、對應網路、角色、優先級與原因。角色有 local、interface、bank、sensor、supply、clock。每條網路只能屬於一個建議組，同一器件可以參加多組。每網至少兩個組內器件、每個成員須實際連線，總線須有共同端點。禁止未知欄位、座標、改腳、修改工藝規則或驗收。無資料來源的阻抗與長度限制不會由模型自動升為硬性條件。
- 等級 1 至 3 對應原線長權重增加 11%、22%、33% 和調度加分 3、7、12。這些是本輪通用實驗參數。KiCad 另計組內焊盤距離、部分電源與敏感組的接地距離代理，並把合適的訊號群交給既有線序及入口檢查。實際是否換序取決於幾何和其他約束。B10 在區域佈局加權及從第一輪協商讀取優先級，晶振和差分規則仍由既有工具執行。
- `--forecast` 在同一份佈局搜尋評估直出、換向、鄰線次序與已放置端點之間的空間。只對可推斷的幾何關係加價。無法保證可佈通。
- `--capacity` 保留接觸固定件的實際外框聯集，區分純背面貼片本體和通孔，對非矩形板檢查整個外框，估計可用面積。若全板固定則只會試佈線，`space.route_only` 為真。全程沿用銅、孔、間距與原生規則。外框面積過大只證明本求解模型不可行。
- 單次模式只給一份佈局和一次全板詳細搜尋，保留搜尋內部協商。KiCad 只允許一批至多三處未連通的補線及一批由原生報告指定的位號調整。B10 用預先限制的衝突網路局部修補。預算用盡保留失敗，禁止與多佈局掃描混用。
- 檢查 `brief.json`、`design_plan.json`、`intent.json`、`opt/placements.json` 和 `opt/direct/banks/*/execution.json`。自動流程的 `design-audit.json` 記錄使用的網路、順序及證據。啟用 CLI 的 `--ai` 模式在結束時另有唯讀審查，失敗記為 UNAVAILABLE，任何評論均無權改變驗收。`--plan` 不呼叫模型，適合離線復算。`UNCOMPARED` 表示獨立候選，`RETAIN` 保留原版，`BLOCK` 或 `BLOCKED` 不得交付。

## 復驗

```powershell
$study = 'benchmark/evaluator/portable/intent_study.py'
$batch = 'benchmark/results/intent01'
& $py -B $study $batch "$batch/audit-again.json"
$copy = 'benchmark/results/intent-replay'
& $py -B $study $batch "$copy/summary.json" --replay $copy --view "$copy/index.html"
```

資料目錄保留在本機。重放只複製已凍結的開發集空板、方案與預算，四組按輪替次序各執行一次。離線評分重新核對輸入、預算、鎖定、完整飛線、重鋪和重開、CAM 與逐腳回流。首輪使用三個工作進程，命令行重放採串行，不可直接比較兩次牆鐘時間。對照方法及本輪結果見[實驗記錄](../benchmark/reports/Claw5-design-intent.md)。

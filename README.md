# Dual Scope with Power Supply Remote（ScopeWaveSaver）v2.0

雙示波器（主 WaveRunner 8208HD ＋ 輔 HDO6104B）＋ Keysight N6705 ARB ＋ 測試主機自動認碟（Windows w2agent／Linux u2agent）。
**v2.0 簡化版只做三件事：控制 N6705 ARB、兩台示波器抓波形、自動認碟（NVMe rescan）**；每次擷取後整理一張各 rail Rise／Fall time、Δt、平均的表，全部結束自動匯出 HTML 報告（All in Test 同版面）。

> **📘 操作手冊（圖文版）：[docs/操作手冊.md](docs/操作手冊.md)　｜　[PDF](docs/操作手冊.pdf)**

![主畫面（示範模式，Test ID 11 跑完）](screenshots/ui_main.png)

## 更新紀錄

## 0.042 實圖要開 P 一起抓（2026-12-05 使用者：「抓波形是以上 P 都要顯示一起抓」「我是說實圖波形要開 P 一起抓」）

- **一連上（含重連）就把固定 P 開在兩台**（連線後背景設定新增一步「P 量測（實圖一起顯示）」）：不用等按 ▶／⚡，📷 存上下實圖、實機畫面、擷取存的實圖，示波器畫面下面都有 P 量測列（含統計）。
- 每次 arm 前兩台補送 `app.Measure.ShowMeasure = True`（重連或有人按掉量測列也會補回來）。
- 觸發、等擷取完成後**先讀兩台 Pn 值、再截實圖**：示波器把這一筆的量測算完才截圖，`主／輔_實圖.png`、`畫面_上下.png` 上就有這次的 P1–P8（8208HD Mean CH1–CH8）與 P1–P6（6104B Mean CH9–CH11、Rise VIN／VBUS、Δt VIN→VBUS）。
- `波形.png`（每通道一列）在各通道右上標出這次的 P 值（示波器值優先、讀不到用 PC 計算），例：VIN「P1 Mean 12 V　P4 Rise 4.65 µs　P6 Δt→VBUS 7.57 µs」。CSV（`P量測.csv`／`P量測整理.csv`）照舊。HTML 報告版面不動。
- 測試：`tests/test_pmeas_fixed.py` 加檢查：ShowMeasure 在每次 TRIG_MODE SINGLE 之前、波形圖各通道的 P 標籤（VIN = Mean／Rise／Δt→VBUS、VBUS = Mean／Rise）。**未實機**（實圖上的量測列要上實機看）。

## 0.041 測試主機 Linux／Win11 切換＋Windows 更新（2026-12-05 使用者：「Scope PS 這個 UI 把雙 OS 設定加進去」「我說的是 Linux Windows 切換設定」「然後把 Windows 更新也加入」）

- ④ 卡改名「測試主機：Linux／Win11 切換＋自動認碟」，最上面加「測試主機 OS」一列（不管有沒有啟用自動認碟都顯示）：目前 OS（u2agent／w2agent 版本）、下次開機 Linux／Win11、設為預設 OS、**切換並重開**、重新讀取、Win11 狀態…。直接用 All in Test 的 `u2core.osswitch.row`（同一份元件、同一條 pclink；Token 依 OS 自動換）。
- 同一列加「**Windows 更新…**」：開 All in Test「Windows 效能工具 → Windows Update」同一個面板（`lrc_win/win_update_ui.WinUpdatePanel`，經 `win11host.WinLink` 接到同一條 pclink）：① 開始轉送（測試主機不能上網時經中控 PC 連 Microsoft）→ ② 檢查更新 → ③ 安裝勾選的 → 重新開機。只有連著 Win11（w2agent）時能按；關視窗／關程式會先停轉送（w2agent 還原 proxy）。
- 防呆：擷取中不能切 OS、不能開 Windows 更新；切 OS 重開中按 ▶／⚡ 會擋下（「測試主機正在切換 OS／重開」）。pclink 的自動重連不受影響（擷取中照樣重連）。
- 打包：`ScopeWaveSaver.spec` 加 `u2core.pilltoggle／boottime／wininspect`、`win11host`、`lrc_win` 的 `hostcmd／ssst_theme／win_update／win_update_ui`。
- 測試：`tests` 151 passed；`gui_smoke_simple.py` 9 passed（新增：OS 列各控制項 `winfo_ismapped` 且高度 > 4、示範模式切換鈕停用、沒連 Win11 時 Windows 更新擋下並說原因、假 Win11 連線時視窗打得開、面板按鈕與記錄框都有顯示、再按不開第二個）。**未實機（實際切換重開、Windows Update 轉送／安裝）。**
## 0.040 示波器 P 量測：CH1–CH11 Mean、CH9／CH10 Rise＋Δ Time（2026-12-05 使用者：「CH1–CH11 P measurement 示波器要 mean；CH9/10 要有 rise time、delta time」）

- 12 CH 編號同 All in Test 通道表：主 8208HD C1–C8 = CH1–CH8（CORE…RSTn），輔 6104B C1–C4 = CH9–CH12（VIN、VBUS、BUSPG、IBUS）。
- 每次「▶／⚡ 開始」時寫到兩台（`pmeas.fixed_rows` → `pmeas.setup`，送完讀回比對，不一致寫記錄）：
  - **8208HD** P1–P8 = Mean C1–C8（CH1–CH8）；P9–P12 關閉。
  - **6104B** P1–P3 = Mean C1–C3（CH9 VIN、CH10 VBUS、CH11 BUSPG）；P4／P5 = Rise C1 VIN／C2 VBUS（10–90 %）；P6 = **Δ Time VIN → VBUS**（DeltaTimeAtLevel 90 %／90 %、斜率 Both，跟 Rail 時序整理表 Δt 同門檻）；P7–P8 關閉。CH12 IBUS 不量。
  - 兩台都開統計（`app.Measure.StatsOn`），畫面上每個 P 下面有 mean／min／max。
- 每次擷取讀回示波器 Pn 值，並用同一筆波形 PC 計算比對（容許 1 %）→ 各次資料夾 `####_P量測.csv`、整輪 `P量測整理.csv`、`info.json` 的 `pmeas`；記錄列一行「VIN Rise／VBUS Rise／VIN → VBUS Δt」。HTML 報告版面不動。
- 測試：新增 `tests/test_pmeas_fixed.py`（P 列配置、送出指令、模擬擷取存出 14 列：Mean CH1–CH11、Rise VIN／VBUS、Δt CH9→CH10）。**未實機**：`StatsOn`、6104B 的 Rise／DeltaTimeAtLevel 依手冊（8208HD 的 Mean／Rise 已在 All in Test 實機確認過）。

## 0.038 每個 case 完 PS_ON 重開主機再跑下一個 ARB（2026-12-04 使用者：「每次完一個 test case，就重開機上下一個 arb，不然會有 vbus 存在 1v 問題」）

- 原因（使用者分析）：Host 開著時 PERST#（Host 推挽，主要來源）／CLKREQ#／PEWAKE# 經 DUT 端 10 kΩ pull-up 反灌到 P_SB＝VBUS，DUT VIN 關了 VBUS 還停在約 1 V，DUT 沒真的斷電 → 第二次熱上下電認不到碟。
- ④ 自動認碟加「每個 case 完 → PS_ON 重開主機再跑下一個 ARB」（預設勾）：每個 case 結束（最後一個除外）→ PS_ON 放開（主機整機斷電、反灌來源消失），斷電期間 DUT VIN 放電到 0 V 並停在 0 V → 主機開機、看到斷線再連回 → 下一個 ARB。重開失敗只記錄、照樣跑下一個。
- 檔案：`capture._reboot_between`、`gui.py`（選項、設定存檔）。
- 測試：`tests/test_nvme_gate.py::RebootEachCaseTest`（3 個 case 中間重開 2 次、DUT 放電到 0 V、沒勾不重開）；全部 151 passed、GUI 煙霧 OK、勾選框開啟自動認碟後有顯示。**未實機。**

## 0.037 最後的示波器 H/V 存檔給 All in Test tool 用（2026-12-04 使用者：「示波器 SCALE H/V 請吃 Scopewavesaver 最後設定」）

- 設定檔（`%APPDATA%\scope_wave_saver\settings.json`）多存：每次「讀回儀器設定」或強制擷取後 Auto scale 讀回的每通道 **V/div、Offset**（主 8208HD、輔 6104B，`scope_vdiv`）、通道名稱、存的時間。H（主／輔各自 T/div、Delay）原本就有存（`tdiv`、`delay`、`tdiv_s`、`delay_s`）。
- 這次開程式還沒讀回 → 保留上次存的，不會被蓋掉。
- All in Test tool 的 Abnormal VIN（Test ID 3／10／11／12）讀這份檔套用 H/V（見 All in Test README §0.291）。
- 測試：`tests/test_hv_save.py`。`gui_smoke_simple.py::test_rail_table_after_capture` main 上就失敗（跟這次無關）。

## 0.036 合併圖刻度固定、標籤錯開；讀回儀器設定；輔收滿觸發前才啟動 ARB（2026-12-04 使用者：「看 report 刻度一樣有錯位」「6104 都不一樣」「label 要調整好位置」「做一個讀回儀器設定，因為會人工設好」）

- 合併圖（`figs.combined_png`）：時間、電壓刻度整輪固定（時間 = 兩台示波器設定畫面的聯集；電壓 = 這輪 ARB 最高電壓 × 1.1、取 0.5 V 整數倍），每張圖位置一樣；每條線的名稱標在右邊、上下錯開＋引線；電流（IBUS）改放下面小圖。
- 頂列加「⇩ 讀回儀器設定」（③ 的按鈕也改這個名字）：主／輔 T/div、Delay，主觸發通道／準位／斜率，各通道 V/div／Offset 都讀回 UI；按 ▶ 開始時也先自動讀回一次，人工在示波器上調好的不會被 UI 舊值蓋掉。
- 15:47 那輪 7 次只有 3 次輔有觸發（1～4 沒有 6104 資料）：輔 50 ms/div、Delay 0.719 s，觸發前要收 0.969 s，但 arm 後只等 10 格（0.5 s）就啟動 ARB。`capture.pretrig_s` 改成照實際觸發前長度等（最多 30 s）。
- 測試：`ComboAxesTest`、`ReadBackTriggerTest`、`PretrigTest`；全部 148 passed、GUI 煙霧 OK、頂列按鈕有顯示。未實機。

## 0.035 進度計時器會走（2026-12-04 本機 Test ID 10）

- 0.034 實機：「已 m:ss／總計」停在收到上一個訊息的時間不動。原因是計時器在 `cap.start()` 之前啟動，那時 running 還是 False 就停了；改到 start 之後。開始前認碟（還沒有 case）也會更新總計。
- 進度列「等測試主機 rescan 認盤：等測試主機 rescan 認盤」重複的字拿掉。
- 檔案：`gui.py`；測試 `tests/test_tid10_report.py::ProgTickTest`。全部 144 passed、GUI 煙霧 OK。

## 0.034 每個 test case 的進度；link 降速不再一直 rescan／重開主機（2026-12-04 使用者：「每個在跑test case 沒有進度嗎?」）

- ① case 表多一欄「進度」：跑中顯示「▶ 認碟中／ARB 跑中／等觸發／存檔中 + 已花時間」（底色標出目前那列），跑完「✓ PASS Gen5 x4 1:23」或「✗ 降速／未觸發／中止」。
- 上方進度列：「n / N · 跑第 k / N 個（Case 3 95 %）已 m:ss · 目前步驟：說明 · 總計 m:ss」，每秒更新（等認碟、重開主機時也會動）。
- 實機 15:21 看到碟是 Gen4 x4、預期設 Gen5 x4 → 判「降速」，認碟關卡把它當「沒認到」一直 rescan、PS_ON 重開主機。改成：碟有認到（降速／降寬／SMART 警告）就不再 rescan、不重開，照樣判 FAIL、繼續下一個 case；只有真的沒認到（掉盤／連線失敗）才 rescan／重開。
- 檔案：`gui.py`（進度欄、`_prog_text`、`_prog_tick`、`_case_mark`）、`capture.py`（`_case_of`、`_nvme_gate` 的 `seen`）。
- 測試：`tests/test_tid10_report.py::CaseProgressTest`、`tests/test_nvme_gate.py::DowngradeNoLoopTest`；全部 143 passed、GUI 煙霧 OK、進度欄 1456×819 下寬 150 px 有顯示。未實機。

## 0.033 預期 link 預設 Gen5 x4（2026-12-04 使用者：「正常要gen5 4lane」）

- ④「預期 link」預設 Gen5 x4：認到但低於 Gen5 或少於 x4 → 判降速／降寬 FAIL（認碟關卡也會繼續 rescan、逾時照設定處理）；改空白才回到「以第一次 OK 為基準」。
- 報告 Test Result 表的「NVMe 認碟 #i」格子下面加上實際 link（例 Gen5 x4）。
- 檔案：`gui.py`、`report.py`；測試 `tests/test_tid10_report.py::ExpectGen5Test`。全部 141 passed。未實機。

## 0.032 輔 Delay 預設改 +30 ms（2026-12-04 使用者：「slave 要在 master 前」）

- LeCroy `TRIG_DELAY` 正值＝畫面中心在觸發前（實機讀回輔 0.0026 → 畫面中心 -2.6 ms），0.031 的預設 -30 ms 方向反了；改成 +0.03（輔 10 ms/div 看 -80～+20 ms）。
- 檔案：`scope_wave_saver/gui.py`。全部測試照過。

## 0.031 Test ID 報告照人工格式、VIN 預設 3.3、讀回儀器 H/V、主輔各自時基（2026-12-04 使用者：「這是人工整理report，讓你照這樣方式做」「master:2.0ms;slave:10ms」）

- Test ID 10 改成冷開機：每個 case 先 OFF 0.1 s 再上到 VIN×pct；預設 pct 90/92.5/95/100/105/107.5/110（`arbtpl.py`）。
- 波形主＋輔畫在同一張（`figs.combined_png` → `波形_合併.png`），每個訊號取末 25 % 平均（`figs.tail_means`）。
- 報告（Test ID 3/5/10/11/12 共用，`report._result_html`）：Test Result 表一欄一個 case，列出 VIN 設定、各訊號平均、NVMe 認碟 #i、PLP（BUSPG > 1 V）；下面波形 3 張一排。
- VIN 標稱預設 3.3 V；ARB 參數自動儲存，重開不會變回 12。
- 連線時改成「讀回 H/V → UI」，不再 Auto scale；強制擷取後還原成讀回的 V/div（`capture._autoscale` 看 `vhold`）。③ 多「⇩ 讀回兩台」。
- 主、輔各自的 T/div／Delay（主 2 ms、輔 10 ms；輔 Delay 預設 -30 ms（方向錯，0.032 改 +30 ms），觸發點靠右，輔的視窗多看觸發前，VIN 上升在主的電源前面）；讀回、套用、畫面圖說都分開。
- 測試：`tests/test_tid10_report.py`（冷開機 case、預設與儲存、還原 V/div、主輔時基讀回／套用與畫面顯示）、`test_report_power_seq.py`、`test_testid_arb.py`；全部 139 passed、GUI 煙霧 8 OK。**未實機。**

## 0.030 認碟救回：主機斷電期間 DUT VIN 也上下電（2026-12-04 本機 Test ID 10）

- 實機 Test ID 10（VIN 3.3 V，80～120 %）：80 %（2.64 V）就掉碟；之後 85 %、90 %、95 % 即使 PS_ON 重開測試主機也都認不到。原因：VIN 一直沒回到 0 V，SSD 沒有 POR（主機重開不會重開 SSD）。
- `hostpower.cycle(during_off=…)`：PS_ON 放開後、拉低開機前先做 `during_off()`。
- `capture._dut_cycle_fn`：ARB 測試認碟救回時，主機斷電期間 N6705 把 DUT VIN 放電到 0 V、停 1 s，再回到這個 case 結束時的電壓（例 margin 的 2.97 V），SSD 跟主機一起重新開機，下一個 case 從乾淨狀態開始。
- 測試：`tests/test_host_reboot.py` 加 2 項（順序：放開之後、拉低之前；log 有「回到 3.3 V」）；134 passed。

## 0.029 每個 Test ID 報告都加 Power Sequence 總表（2026-12-04 使用者貼人工報告：「改為上下圖合在一起」「這個 UI 內 Test ID report 都改這樣子，因為訊號都量一樣，但 test case 要變動」）

- HTML 報告新增「Power Sequence · Test ID…（VIN x V）」段落，照人工報告的排法：
  - Test ID 3（Voltage ramp）：
  - 通道對照：一台示波器一列（輔 6104B C1–C4、主 8208HD C1–C8），rail 名用工具現在的名稱。
  - 每個 t1 一列：Power On（Ramp up）／Power Off（Ramp down）各放那一次的兩台實圖（輔上／主下合成一張 `畫面_上下.png`）＋觸發方式；最後一欄是 Ramp up 後的認碟結果。
  - 其他 Test ID（5／10／11／12／自訂 ARB）：一樣的通道對照，下面每個 test case 一列（Case 名稱照該 Test ID 的定義），一欄實圖＋認碟；同一個 case 跑好幾次就疊在同一格。
- 用 `u2core.htmlreport.write_summary` 既有的 `extra_html`，只用既有的 table／`figure.tblimg` class，共用 CSS 沒動。
- 測試：新增 `tests/test_report_power_seq.py`；用實機截圖確認圖片在表格裡正常顯示（每格 42 % 寬）。

## 0.028 接線改回主 C8 RSTn／輔 C1 VIN；PS_ON 放開 5 秒就開機（2026-12-04 使用者：「主 CH8 改回 RSTN；Slave ch1 改回 VIN」「USB relay … 改為 5 秒開機」）

- `rails.NAMES`：主 8208HD C8 = **RSTn**（主觸發，預設準位 0.9 V）、輔 6104B C1 = **VIN**；`rails.TRIG_NAME = "RSTn"`。上午存的「C8  VIN 1.65 V」設定讀回自動變「C8  RSTn 0.9 V」（通道換了訊號 → 準位改新訊號標稱的 50 %）。觸發改到 VIN／VBUS 時準位跟 ARB 電壓走的功能保留。
- `hostpower`：PS_ON# 放開 5 s 就拉低開機（不再等 pclink 偵測斷線）；開機後照樣要看到「斷線 → 連上」才算完成。
- 模擬：DUT UVLO 照 ARB 最高電壓等比例（3.3 V 的 M.2 也模擬得起來）。
- 測試：`test_trig_vin.py` 改成新接線（含舊設定轉換）；130 passed、gui_smoke_simple OK。

## 0.027 PS_ON 重開：要先看到斷線再連上才算開機完成（2026-12-04 本機）

- 實機兩次 PS_ON 重開：繼電器（USBRelay1 序號 959BI，CH1、NC）放開 40 s 內 pclink 一直顯示已連線（斷線偵測要 1 分多鐘），拉低後 35 s 才看到斷線，緊接著又短暫顯示已連線 → 被當成「開機完成」，馬上 rescan 失敗（主機其實 12:16:55 之後才連回）。
- `hostpower.cycle`：開機後一定要先看到「斷線」、再看到「連上」才算完成；一直沒斷 → 回報「繼電器可能沒接到 PS_ON#，或接法（NC／NO）設反」。
- 測試：`tests/test_host_reboot.py` 加「斷線偵測很慢」、「一直沒斷」兩項。

## 0.026 認不到 NVMe → PS_ON 繼電器重開測試主機（2026-12-04 使用者：「你可以透過 PS_ON relay 去讓主機重開」）

- 實機發現：測試主機重開後第一次斷電再上電（1.65／2.2／5 ms）認得回來，第二次（3.3／3.3／6 ms）rescan 就救不回來，跟 ramp 時間無關，要重開主機。
- 新增 `scope_wave_saver/hostpower.py`：用 All in Test 共用的 USB 繼電器設定（`usbrelay.backend／serial`、`spor.relay_ch／relay_wiring`，預設 CH1、NC）把 PS_ON# 放開 → 等主機連線斷掉（至少 10 s）→ 拉低開機 → 等 w2agent／u2agent 連回（最多 240 s）。DUT VIN 不動；任何情況結束前都把 PS_ON# 拉回開機。
- ④ 新增「⏻ 重開主機…」按鈕（確認後重開，回來自動 rescan）、「認不到 → PS_ON 繼電器重開測試主機再認」勾選（預設開）：
  - 開始前 rescan 認不到 → 重開主機再認，認到才開始。
  - case 後超過「最多等」還認不到（選「記 FAIL、繼續下一個」時）→ 這個 case 記 FAIL（說明加「PS_ON 重開測試主機後認到 OK／仍認不到」），重開後下一個 case 從乾淨狀態開始。
- 測試：新增 `tests/test_host_reboot.py`（繼電器順序、主機沒回來、例外時一定拉回開機；開始前／case 後重開流程）。

## 0.025 下電移到 arm 示波器之前；主觸發 Either 讀回不對改送 VBS（2026-12-04 本機 Test ID 3）

- 實機（0.024 之後）：case 1 先下電到 0.030 V、停 1 s，再 ramp up 到 3.3 V，DUT 真的斷電再上電，NVMe 認回 Gen5 x4 OK；但主還是沒觸發（強制擷取）。原因：下電是在 arm 兩台示波器**之後**才做，示波器先看到放電的下降沿。改成 arm 之前先下電（`capture._arb_prepare`），示波器抓的是 ARB 的 ramp。
- `_apply_trig`：斜率 Either 送 `TRIG_SLOPE WINDOW` 後讀回不是 Either → 改送 `VBS ... Slope = "Either"`（跟 `settings.write_trigger` 一樣）；還是不對就記一次警告。
- 測試：`tests/test_ramp_discharge.py` 加「下電在 arm 之前、ramp 有觸發（不是強制擷取）」，舊程式會失敗。

## 0.024 rail 平均算太久、Ramp up 前沒真的下電（2026-12-04 本機 Test ID 3 case 1）

- 實機跑 Test ID 3 case 1：波形 10:52 存完，之後 5 分鐘以上沒動（沒寫 summary、沒進認碟）。原因：`sequencing.steady_mean` 用「1 % 長度」的移動平均（1–2 M 點 → 1–2 萬點視窗），`np.convolve` 是 O(N×n)，12 個通道要算好幾分鐘。
- 改成累加和 O(N)（`sequencing.movavg_valid`，結果跟 convolve 一樣）；`waveview._movavg` 一起改。1 M／2 M 點 × 12 通道：約 40 s → 0.5 s（雲端機）。
- 強制擷取後 Auto scale：VIN／VBUS 範圍改成這組 ARB 的最高電壓（原本取 max(ARB, 12 V)，3.3 V 的 VIN 被設成 5 V/div）。
- **Ramp up 前先下電**：實機 case 1（Ramp up 1.65 ms）輸出原本開在 3.3 V，ARB 前只有 2 ms 0 V，DUT 電容放不掉：C8 VIN 只掉到 2.4 V、CORE 一直 0.745 V（DUT 沒斷電），主觸發 1.65 V 也沒過 → 強制擷取。現在 ARB 從 0 V 開始、而輸出可能還在高電壓時（第一個 case、上一個 case 停在 VIN），先設 0 V（輸出保持 ON 讓 N6705 主動放電）、讀回 ≤ 10 % 後再停 1 s（`n6705.discharge`），才跑 ARB。
- **Ramp down 之後不認碟**：ARB 停在 0 V 的 case（DUT 沒電）不做 NVMe rescan，不會被認碟關卡卡住。
- 測試：新增 `tests/test_movavg_speed.py`（結果跟 convolve 一致、全尺寸 analyze < 8 s）、`tests/test_ramp_discharge.py`（下電順序、Ramp down 不認碟）。

## 0.023 主 C8 改 VIN 當觸發、輔 C1 改 RSTn；認不到 NVMe 可記 FAIL 繼續（2026-12-04 使用者：「主 ch8 改 VIN 當 trigger，slave ch1 改為 rstn」「會看到 ramp 超出一定值就會認不到 nvme」）

- 接線（`rails.NAMES`）：主 8208HD C8 = **VIN**（主觸發）、輔 6104B C1 = **RSTn**；bus name、圖例、時序表、CSV、報告都照新接線。新增 `rails.TRIG_NAME`、`rails.find(name)`。
- 觸發準位：觸發在 VIN／VBUS 時跟 ARB 最高電壓走（PJ2 M.2 3.3 V → 1.65 V、12 V → 6 V）。開始擷取、開程式讀設定時檢查：準位不在 ARB 範圍 5–95 % 內就改成 50 %（例：舊設定 C8 RSTn 0.9 V、VIN 12 → 3.3 V 後的 6 V）。舊設定「C8  RSTn」自動換成「C8  VIN」。
- ④ 認碟關卡多一個選項「認不到 →」：**記 FAIL、繼續下一個**（預設）／停止（留現場）。ramp 太慢 DUT 認不到 NVMe 時可以一次跑完 26 個 case，找出界線；開始前沒認到一樣不開始。
- 模擬示波器（`lecroy.sim_*`）改成依訊號名產生波形再照接線放到通道。
- 測試：新增 `tests/test_trig_vin.py`；`test_nvme_gate.py` 加「記 FAIL、繼續」2 項；`test_slave_first.py` 改照 `rails.find` 放通道。
- 實機：未驗證（改完要重開程式，bus name 會重寫到兩台示波器）。

## 0.022 ARB 下載後切 VOLT:MODE ARB（2026-12-04 本機：+309 Cannot initiate … FIXed mode，26 個 case 一個都沒跑）

- 現象：Test ID 3（VIN 3.3 V）開始前認碟 OK，第一個 case 就停：`+309,"Cannot initiate, voltage and current in FIXed mode; No transient has been configured for group 3."`，N6705 安全中止、0／26。
- 原因：`u2core.arbmodule.download` 只下 ARB 參數（ARB:FUNC:TYPE／SHAP、形狀、ARB:COUN…），沒下 `[SOUR:]VOLT:MODE ARB`；通道還在 FIXed（電源手動 `set_dc` 會設 `VOLT:MODE FIX`、或前面板 DC）時 `INIT:TRAN` 就失敗。
- 修正（`n6705.download`）：下載完補 `VOLT:MODE ARB,(@ch)`（電流 ARB → `CURR:MODE ARB`），再讀 `SYST:ERR?`；模擬 N6705 也照實機：沒切 ARB 就 INIT → 回 +309。
- 測試：`test_real_default.ArbModeTest`（電源手動設過 FIX → 下載 → 啟動不再 +309；舊流程重現 +309）；`tests` 109 passed、`gui_smoke_simple` 8 passed。**實機未驗證。**
- All in Test（`u2core.arbmodule`）也沒下 `VOLT:MODE ARB`，那邊的 ARB 頁若通道在 FIXed 會一樣失敗，另外處理。

## 0.021 N6705 每 11 秒斷線一次：改成逐一偵測有模組的通道（2026-12-04 本機）

- 現象：N6705 連上約 11 秒就 `VI_ERROR_TMO` → 斷線 → 重連 → 再 11 秒斷線，一直循環，ARB 跑不了。紀錄每次都寫「模組通道：CH1、CH2、CH3、CH4」、模組型號是空的。
- 原因：12-02 用 `SYST:CHAN:LIST?` 找有模組的通道，實機讀不到 → 當成 4 個通道都有；燈條每 0.5 s 問 `OUTP? (@2)`／`(@4)`（沒插模組）不回應 → 10 s 逾時 → 斷線。
- 修正（`n6705.probe_channels`）：連上時逐一問 CH1–CH4 的 `SYST:CHAN:MOD? (@n)`（手冊 SYSTem:CHANnel:MODel?），讀不到再問 `OUTP? (@n)`；每個都用 1.5 s 短逾時，沒回應 = 沒插模組，逾時後 viClear＋`*CLS` 清掉卡住的讀取。之後燈條只問有模組的通道；模組型號也一起讀到（CH 按鈕顯示）。都沒回應才退回 4 個通道。
- 測試：`test_real_default.py` 改成實機情境（CH1、CH3 有模組，CH2／CH4 逾時）＋ `SYST:CHAN:MOD?` 不支援時改用 `OUTP?`；`tests` 107 passed、`gui_smoke_simple` 8 passed。**實機未驗證。**

## 0.020 關程式不卡死（2026-12-04 本機：6104B 重連卡在 VISA，按 ✕ 整個畫面卡住）

- 現象：N6705／6104B USB 反覆斷線（同時開著 Keysight Connection Expert 掃描），6104B 背景重連卡在 VISA；按 ✕ 關程式，主執行緒在 `close()` 等那條卡住的連線 → 畫面不動，只能工作管理員結束。
- 修正：關程式時關儀器、放開測試主機改在背景做，最多等 4 秒（`QUIT_WAIT_S`）；卡住也照樣關視窗，`mainloop` 結束後直接結束行程，紀錄檔寫一行原因。
- 測試：新增 `tests/test_quit_hang.py`（儀器 close 卡住 30 s，關程式 3 秒內回來）；`tests` 106 passed。**實機未驗證。**

## 0.019 PJ2 設計對照圖：各 rail 電壓、rail→rail 時序、SS time（2026-12-03 使用者：「把PJ2 each Vol mean/rail-rail時序/SS time 帶入ＵＩ說明（用圖片表示方便與實際對照)」）

- 右欄最上面多一個「**📐 PJ2 設計對照**」（跟〰 波形、📷 實機畫面切換）：一張圖，左邊是上電時序圖（時間以 CORE 開始為 0；實線 = 設計斜坡、虛線 = 實測波形，正規化後對齊實測 CORE 開始），右邊是對照表（設計 V typ／min–max vs **實測穩定平均 V**，在範圍內綠、超出紅；**開始時間** 設計｜實測；**SS（0–100 %）** 設計｜實測；電源來源）。
- 設計值一律從 Autotest_tool 讀（單一來源）：電壓 = `dut_power/M2_3V3_PowerIC_DesignSpec.json`（PJ2-GW3T84P 4AX schematic＋RT5147WSC-01 POR）；時間槽／soft-start／nRESET = `u2core.designspec` 的 `M2_START_MS`、`M2_SOFTSTART_RANGE_MS`、`M2_RSTN_DELAY_MS`。換算：CORE／PHYIO 0、DDRVPP +1.25、DDRIO +2.25、NFCORE +2.50、NFIO +3.00（NFCORE PG 後＋TPS62826 延遲）、RSTn +8.25 ms（CORE POK＋8 ms）；GPIO EN = P_SB，不在 RT5147 POR，看實測。讀不到 Autotest_tool 時用內建備用值並在圖上註明。
- 每次擷取存 `<序號>_PJ2設計對照.png`（在該次資料夾）；還沒擷取時只畫設計值。設計值非正式規格，只記錄對照、不判 PASS／FAIL。
- 新模組 `designref.py`（`load`、`measured`、`compare_rows`、`png`）。
- 測試：新增 `test_designref.py`（設計值讀自 Autotest_tool、時間換算、對照表在／超出範圍、開始時間與 SS 換算、出圖 1600×900）；`gui_smoke_simple.py`：擷取後對照圖是這次的、切到「📐 PJ2 設計對照」真的顯示；`gui_audit_text_clip.py` 1920×1080 → 0 處。`tests` 105 passed、GUI 8 passed。**示範模式的波形是 EQ1 12 V 模擬，實測欄會跟 PJ2 設計對不上（圖上標 DEMO）；實機未驗證。**

## 0.018 全面檢查：文字顯示不完整、流程問題（2026-12-02 使用者：「全面檢查是否有流程問題？文字顯示不完整」）

- **新增 `tests/gui_audit_text_clip.py`**（做法同 All in Test 的同名檢查）：走過開程式、每個 Test ID／自訂 ARB、CH2／CH4 展開、④ 認碟、擷取中、擷取完成、疊圖、實機畫面、case ARB 編輯對話框，找 Label／按鈕／勾選字被切掉、被外框切掉、表格表頭與內容放不下、唯讀欄位值放不下。修完 **1920×1080、1600×900 都 0 處**（1366×768 右欄太窄仍有幾處，主要解析度是 1920×1080）。
- 文字修正：
  - ② 自訂 ARB 面板改「預覽放下面、整寬」（ArbPanel `layout="narrow"`）：原本右邊預覽太窄，資訊列「峰值 0 V · 最低 0 V」「Last Arb Value」「Total Duration」等被切、「⤢ 放大」按鈕被外框切掉。
  - case ARB 編輯對話框：開成 1400×960（不超過螢幕）、同樣預覽放下面；點表「備註」欄加寬（「ON t · Immediate after ON (1)」放得下）。
  - 波形檢視資訊列縮短（操作說明移到滑鼠提示），窄時自動換行；NVMe 認碟一行、Rail 表說明窄時換行；「即時更新（擷取中自動暫停）」→「即時更新」＋提示。
- 流程修正：
  - ④ 只勾「開始前、每個 case 後都要認到 NVMe 才跑」、沒勾「ARB／上電擷取後自動 rescan 判定」→ 以前**認碟關卡整個被跳過**（開始前、每個 case 後都沒 rescan）；現在勾「認到才跑」就一定 rescan。
  - HTML 報告「測試主機」段以前只有 SSH 時代的主機名稱（w2agent 後常是空的 → N/A），現在加**作業系統、版本／核心、主機名稱、CPU、主機板**（w2agent `@sysinfo`／u2agent）。
  - 紀錄、進度、報告說明裡的「Linux 自動 rescan／Linux 認盤」改成「測試主機／自動 rescan」（Windows w2agent 也適用）。
- 測試：`tests` 102 passed；`gui_smoke_simple.py` 8 passed（新增：只勾認到才跑也會 rescan、每個 case 認碟 PASS、有 `nvme_開始前.json`、報告有測試主機作業系統）；`gui_audit_text_clip.py` 1920×1080、1600×900 → 0 處。**實機未驗證**（Windows 字型寬度跟 Linux 測試環境略有差異，實機請再看一次）。

## 0.017 波形檢視：整頁、自動縮放到觀察區（2026-12-02 使用者：「這個UI 要把整個waveform 放至整個頁面，正確觀察區域（auto scale)」「Wr8208 那支GitHub 程式有這個波形呈現功能」）

- 右欄最上面的卡改成「**〰 波形**／📷 實機畫面」切換，預設看波形：每次擷取後用 raw data 在 PC 畫（參考 WR8208_remote 的波形檢視 Viewer：示波器深色螢幕、全部通道、Fit、滾輪縮放、拖曳平移、概覽條），波形填滿整塊區域。
- **分軌**（預設，每個通道一條軌、各自自動縮放，左邊標名稱與範圍）／**疊圖**（真實電壓同一軸）。
- **⌖ 觀察區**（每次擷取自動套用）：找所有通道開始變化 → 最後變化的區間，前後留 25 %；**全部** = 整段。滾輪縮放、拖曳平移、雙擊 = 觀察區、點概覽條跳過去。
- 新模組 `waveview.py`（`WaveView`、`observe_window`、`change_span`、min/max 抽點保留突波）。實機畫面（SCREEN_DUMP）功能不變。
- 測試：新增 `test_waveview.py`（觀察區找得到 -2 ms 上電到 2 ms ramp 結束、沒變化 → 整段、抽點保留突波）；`gui_smoke_simple.py`：預設顯示波形、切實機畫面、擷取後 12 條軌、觀察區比整段窄、畫布真的填滿。`tests` 102 passed、GUI 8 passed。**實機未驗證。**

## 0.016 Rail 表加每個 rail 的電壓平均（只抓穩定值）（2026-12-02 使用者：「結果有每個rail voltage mean 值嗎」「要穩定值才抓」）

- 以前 Rail 時序整理只有 Rise／Fall time、Δt，沒有電壓。現在每次擷取多算各 rail **電壓**：**只抓穩定值**（使用者：「要穩定值才抓」）——ON 那一端（上電 = 波形後段、下電 = 前段）位準在 ±3 % 內、至少佔整段 5 %、頭尾差 ≤ 1 % 的穩定段才取平均；還在爬升／振盪／沒上電到位 → 空白、不算進平均（IBUS 是電流 A）。`sequencing.steady_mean`、`analyze` 的 `v_on`／`v_note`。
- 右欄 Rail 表多兩欄「V」（本次）、「平均 V」（這次連續擷取所有次數平均）；`rail_時序整理.csv` 多「電壓 平均／最小／最大 V、次數」；HTML 報告 Rail 表多「電壓 V」欄（平均（最小～最大））。
- 測試：`test_railstat.py` 新增電壓平均（VIN ≈ 12 V、跨次數平均＝各次平均、CORE 在標稱附近）＋只抓穩定值（一路爬升、慢慢爬、振盪、沒到門檻 → 不抓；穩定 → 抓 12.00 V）；`gui_smoke_simple.py` 擷取後 Rail 表 VIN 平均 V、報告有「電壓 V」。`tests` 100 passed、GUI 8 passed。**實機未驗證。**

## 0.015 開始前先認碟（2026-12-02 使用者：「每個test case跑前後都會認碟pass，再跑下個test case?」「開始前先認碟」）

- ④「認到 NVMe 才跑下一個 case」改成「**開始前、每個 case 後都要認到 NVMe 才跑**」：按 ⚡ ARB＋擷取 後先 rescan，認到（OK）才跑第一個 case；沒認到照同樣規則一直 rescan，超過「最多等」→ **不開始**（N6705 不下載 ARB、輸出不動），狀態列顯示「開始前認不到 NVMe → 沒有開始」。開始前的結果存 `nvme_開始前.json`，也當 link 基準。之後每個 case 跑完照舊認到才跑下一個。
- 程式：`capture._nvme_precheck`（cfg `nvme.pre`，GUI 跟著「認到才跑」勾選）、`_nvme_gate(pre=True)`。
- 測試：`test_nvme_gate.py` 新增 2 項（開始前第一次掉盤 → 再 rescan 認到才跑 case 1、2；開始前一直認不到 → 一個 case 都沒跑、N6705 沒下載）。`tests` 98 passed、`gui_smoke_simple.py` 8 passed。**實機未驗證。**

## 0.014 每個 case 的 ARB 匯出／編輯／匯入；④ 碟機資訊＋作業系統；CH 按鈕帶模組型號；拿掉擷取結果卡（2026-12-02 使用者：「每個test case arb 可匯出編輯跟匯入」「認碟後，碟機資訊show 在空白地方」「這個可以刪了」「不用在ui show」「CH1/Ch2/CH3/Ch4 那個輸出，模組名也要有」「作業系統資訊也要show」）

- **② case 表 ARB 匯出／編輯／匯入**：新按鈕「⇩ 匯出 CSV…」（每個 case 一個 N6705 CSV：`TestID11_Case01.csv`…）、「⇧ 匯入 CSV…」（可多選，用檔名的 Case 編號對回去；沒有編號 → 套到點選的那列）、「還原全部」；**雙擊一列**開對話框（u2core `ArbPanel`）直接編輯那個 case。表格多一欄「ARB」（Test ID 定義／✎ 已編輯，黃底）。匯入與編輯都過 `arbmodule.validate`。編輯內容存在 settings.json（`case_ovr`），跑 ARB 時 `arbtpl.build` 套用覆寫，`info.json` 註明 `edited`。新函式 `arbtpl.case_override`、`case_csv_name`、`case_no_from_name`；`case_rows` 多回傳「已編輯」。
- **④ 碟機資訊**：設定列右邊空白處放「碟機資訊」框：測試主機作業系統（OS、版本／核心、主機名稱、CPU、主機板；Windows `@sysinfo`、Linux os-release／uname／cpuinfo／DMI，連上就讀一次）＋每顆碟的型號、序號、韌體、容量、Link（Gen 寫法）、PCIe BDF、裝置，自動 rescan 時多「判定」。新函式 `nvmehost.host_os`、`os_rows`、`info_rows`。
- **② 輸出通道按鈕帶模組型號**：N6705 連上後讀 `SYST:CHAN:MOD?`（只問有模組的通道）→ 按鈕「CH3／N6762A」，沒插模組顯示「無模組」；「N6705 輸出」燈條也帶型號。新函式 `n6705.module_models`。
- **拿掉右欄「擷取結果」卡**：畫面不再顯示，存檔、summary、報告不變。
- 測試：`tests` 96 passed（新增 `test_case_arb_io.py`：檔名對應、覆寫只影響該 case、describe 標 edited、碟機資訊列、Windows／Linux 作業系統解析、模組型號）＋ `gui_smoke_simple.py` 8 項（新增：匯出 6 個 CSV → 改 Case 2 匯入 → 表格「✎ 已編輯」、雙擊對話框有顯示、autosave 存 case_ovr；碟機資訊與作業系統真的顯示在 ④ 右邊；CH 按鈕「CH3／N6762A」、沒插模組「無模組」；擷取結果卡不在畫面）。**實機（N6705 SYST:CHAN:MOD?、w2agent @sysinfo、匯入的 CSV 下載到 N6705）未驗證。**

## 0.013 認到 NVMe 才跑下一個 case（2026-12-02 使用者：「每個test case loop 認到nvme 後再跑下個test case loop 一直重復，並紀錄波形和report 可行嗎?」）

- ④ 新增「**認到 NVMe 才跑下一個 case**」（預設勾）＋「最多等 120 s」：每個 case 跑完照舊擷取、存波形，接著自動 rescan；判定不是 OK（掉盤／降速…）就一直再 rescan，**認到才跑下一個 case**，循環一直重複。超過最多等的秒數還認不到 → 停止擷取（波形與檔案保留、N6705 輸出不關，留現場），一樣產生 報告.html。
- 等待過程記錄：`summary.csv`／`報告.html` 的 NVMe 說明寫「第一次 掉盤，再 rescan k 次、等 x s 才認到」；`info.json` 的 `nvme.gate`（第一次結果、rescan 次數、等待秒數、是否逾時）。
- 測試：新增 `test_nvme_gate.py` 2 項（模擬：第一次掉盤 → 再 rescan 2 次認到 → 跑下一個 case；一直認不到 → 2 s 後停止、case 2 沒跑、報告照產生）。

## 0.012 Test ID case 表（勾選要跑的 case）；cmd 不再跳 findfont 警告（2026-12-02 使用者：「這個不是很多個test case」「不該跳出這個」）

- **② case 表**：選 Test ID 後下面列出每一個 case（跑｜Case｜條件｜Point｜ARB 長度 ms）。點「跑」欄 ☑／☐ 切換、「全選／全不選」；點一列 → 預覽只畫那個 case（再點一次回到全部）。⚡ ARB＋擷取只跑勾選的 case（循環 N 次 × 勾選數），TestID_結果.csv 的 Case 編號照原本；全部不勾會擋下來。新函式 `arbtpl.case_rows`、Capture `cfg["arb"]["cases"]`。
- **findfont 警告**：程式寫死 Linux 的「Noto Sans CJK JP」，Windows 沒有就每畫一次圖在 cmd 印一行。新模組 `mplfont.py`：只用這台電腦已安裝的字型（Microsoft JhengHei 優先），matplotlib 字型 logger 調到 ERROR。
- **run.bat 改用 pythonw 啟動**，cmd 視窗不再留著（紀錄照寫 `桌面\scope waveform\scope_wave_saver.log`）；要看主控台輸出用 `run.bat --console`。
- 測試：`tests` 89 passed（新增只用已安裝字型）＋ `gui_smoke_simple.py` 7 項（新增：Test ID 11 case 表 6 列、勾 1、3 → 實際只跑 Case 1、3）。

## 0.011 測試主機改用 w2agent／u2agent 自動連線；CH3 不帶電壓＋電源手動預設 0 V；HTML 放每個 ARB case 的實圖與波形（2026-12-02 使用者：「這裡用w2agent」「OS自動連線」「改CH3 不帶電壓，用人工去設定ARB或調整POWER SUPPLY VOLTAGE，DEFAULT 0V」「波形和實圖要放進HTML，且ARB CASE 也要有單一張波形」）

- **④ 自動認碟改走測試主機 agent**：拿掉 SSH 主機／埠／帳號／密碼欄。開程式就用 All in Test 共用的 `u2core.pclink` 背景自動連線（RJ45 優先 → USB 序列；Token 配對；設定在 `%APPDATA%\U2TestSuite\shared.json`，跟 All in Test 共用），Windows 走 **w2agent**、Linux 走 **u2agent**，自動判斷。① 多一個「測試主機」燈（顯示「Win11 · w2agent x.x」／「Linux · u2agent x.x」），④ 有「配對／帳密…」。
  - `nvmehost.AgentNvme`：Windows → `@rescan`（pnputil /scan-devices）、`nvme list -o json`、`@nvme_link`（BDF／link）、`nvme smart-log`、rescan 前 remove → `@remove_rescan nvmeK`；Linux → 原本的 `/sys/bus/pci/rescan`、`nvme list`、lspci。拿掉 SSH 連線（`connect`、`LinuxLink`、`probe`）。
  - requirements 加 `pyserial`；exe 收 `u2core.pclink`、`plp5.agent`、`lrc_win`、`serial`。
- **② CH3 不帶電壓**：按鈕、標籤只寫「CH3」（舊設定存的「VIN 12V」開程式改回 CH3）。新增「**電源手動**」列：電壓（**預設 0 V**，每次開程式從 0 V 開始）、限流 5 A、⤒ 設定／⏻ 輸出 ON／輸出 OFF、讀回電壓（`n6705.set_dc`：ABOR:TRAN → VOLT:MODE FIX → VOLT → CURR → OUTP → MEAS:VOLT?）。擷取中不能手動調；開程式、連線都不動輸出。自訂 ARB 預設電壓改 0 V。Test ID 的 VIN 標稱照 Test ID 定義（12 V）不變。
- **HTML 報告放回每一次擷取（每個 ARB case）一段**：判定（PC recognition 或認碟）、明細、兩台實圖、**這個 case 的 ARB 波形（單張）**、**各通道波形**（PC 用存下來的資料畫）、原始 CSV／.trc 連結；版面仍是 All in Test 的 `write_summary` 原樣呼叫。擷取時每次多存 `<序號>_ARB波形.png`、`<序號>_波形.png`（新模組 `figs.py`）。
- 測試：`tests` 88 passed（新增 `test_nvme_line.py` w2agent／u2agent 假 agent 5 項、電源手動指令與讀回；`test_custom_arb.py` 報告每個 case 3 張圖）＋ `gui_smoke_simple.py` 6 項（CH3 標籤、電源手動 ON／OFF 指令、自訂 ARB 預設 0 V、測試主機燈一直顯示、舊標籤改回 CH3）。實機模式在沒有儀器／測試主機的環境開過：測試主機顯示「等開機／自動連線中…」、不卡畫面。**實機（w2agent／u2agent 認碟、N6705 電源手動）未驗證。**

## 0.010 結束自動匯出 HTML 報告（All in Test 同版面）（2026-12-02 使用者：「最後export html」「Follow all in test report 排版方式」「每次截取不用秀到html」）

- 擷取全部結束（含 ■ 停止）→ run 資料夾自動產生 **`報告.html`**（單一檔）；工具列新增 **📄 匯出 HTML**（重產最近一次並用瀏覽器打開）。
- 版面＝All in Test：**原樣呼叫** Autotest_tool 共用的 `u2core.htmlreport.write_summary`（＋`reportlayout` 摘要頁），不改它的格式、不另寫渲染器。新模組 `scope_wave_saver/report.py` 只負責準備內容：
  - 報告表頭：受測裝置（最後一次認到的 NVMe 型號／序號／韌體／容量／Link）、陪測儀器（8208HD 主、6104B 輔、N6705＋ARB 通道）、Linux 測試主機、中控電腦（主機板／CPU／記憶體／OS）、Test ID 與開始／結束時間、模式（實機／DEMO）。
  - 數字卡（存波形、主觸發、強制擷取、沒存波形、認盤 OK／異常）→ ARB 與擷取設定 → Test ID 結果表（PC recognition 判定標籤、可只看 FAIL）→ Rail 時序整理（平均（最小～最大））。
  - 摘要頁關鍵量測：自動認碟、PC recognition、觸發次數、Rail 時序最慢／最大。總判定：認盤全 OK／PC recognition 全 PASS = PASS、有異常 = FAIL、都沒有 = N/A。
  - **不放每一次擷取的段落與實圖**（使用者要求；波形與實圖在各序號資料夾）。
- 開始擷取時寫 `run_info.json`（儀器 `*IDN?`、中控電腦資訊、ARB、觸發、時基），報告全部從 run 資料夾讀，事後可重產。
- `ScopeWaveSaver.spec` 收進 `u2core.htmlreport` 等報告模組與 logo（`assets/ssstc_logo_28.png`）。
- 測試：`tests` 83 passed（`test_custom_arb.py` 示範整段擷取後檢查 報告.html：All in Test 版面標記、報告表頭、陪測儀器、中控電腦、Rail 表、沒有每次擷取的實圖）＋ `gui_smoke_simple.py` 5 項（擷取後 📄 匯出 HTML 可按、看得到、報告有產生）。Chrome 無頭截圖確認摘要頁與附錄排版（`docs/img/10_HTML報告.png`）。**實機（真實 `*IDN?`、Windows 主機板／CPU 讀取）未驗證。**

## 0.009 Rail 時序整理表：各 rail Rise／Fall time、Δt、平均（2026-12-02 使用者：「再多一個表格整理：各rail rise/fall time/each rail delta time,mean」）

- 右欄新增「Rail 時序整理」表（每次擷取後更新，單位 ms）：每條 rail 一列（輔 VIN、VBUS、IBUS、BUSPG 在前，再主 CORE…RSTn），欄 = Rise（本次｜平均）、Fall（本次｜平均）、Δt 上電（本次｜平均）、Δt 下電（本次｜平均）、次數↑／↓。Δt = 該 rail 上／下電時間（高門檻 90 % 穿越；RSTn／BUSPG 用邏輯門檻 0.7 × 標稱）− 參考 rail（預設 VIN，表格左上可改）。IBUS 只有 Rise／Fall（峰值／起始電流 10–90 %）。
- 每次擷取後覆寫 `rail_時序整理.csv`（run 資料夾）：每條 rail 的 Rise／Fall／Δt 上電／Δt 下電 各自 平均、最小、最大、次數。
- 新模組 `scope_wave_saver/railstat.py`（`RailStats`）；計算沿用 `sequencing.analyze`（同一筆波形，PC 端）。
- **修正 `sequencing._smooth`**：平滑時頭尾補 0 → 一開始就在高電位的 rail 前幾點被拉低，誤判「第一個取樣點就穿越高門檻」→ Δt ≈ 0、Rise 空白。改成用端點值補齊；事件不在畫面內時改成空白（不是 0）。
- 示範新增 `--sim-window=-8,10`（上電、下電整段都在畫面內）；截圖、手冊（5.7 節、圖 9）、`samples/` 加 `rail_時序整理.csv`。
- 測試：`tests` 83 passed（新增 `test_railstat.py` 3 項：平均＝各次平均、輔機列在前、VIN 標參考、IBUS 沒有 Δt、CSV 欄位、畫面外事件空白不是 0；`test_custom_arb.py` 檢查 CSV 有產生）＋ `gui_smoke_simple.py` 5 項（新增：示範擷取 2 次後表格 12 列、`winfo_ismapped` = 1）。**實機未驗證**（示波器時基要涵蓋整段上／下電，否則該格空白）。

## 0.008 再簡化：只留 ARB＋兩台擷取＋自動認碟；新增 N6705 ARB 設定頁（不限 Test ID）（2026-12-02 使用者：「把雙示波器+6705 再簡化」「控制ARB 加兩台示波器波形抓取」「多一個自動認碟功能，因為Nvme rescan」「做一個6705 ARB 設定頁面 不局限test id」）

- **畫面只剩四塊**：① 儀器連線、② N6705 ARB 設定、③ 觸發＋擷取、④ 自動認碟；右欄 兩台實機畫面、Rail 時序整理、NVMe 認碟（啟用時；擷取結果卡 0.014 拿掉）。工具列主要按鈕改成 **⚡ ARB＋擷取**，另有 ■ 停止、▶ 只擷取（不跑 ARB）、⛔ N6705 安全中止、📷 存上下實圖。
- **② N6705 ARB 設定頁不限 Test ID**：Test ID 3／5／10／11／12 照舊，加「✎ 自訂 ARB」= Autotest_tool 共用的 N6705 ARB 模組（`u2core.arbmodule.ArbPanel`）：Step／Ramp／Staircase／Staircase Down＋Up／User Defined 點表／Sine／Pulse／Trapezoid／Exponential／Constant Dwell／Sequence，加 ON-OFF-ON、OFF-ON-OFF；參數同 N6705 前面板、可匯入／匯出 N6705 CSV、存預設集、看 SCPI。新範本 `arbtpl` `CUSTOM`（Continuous 不能配擷取 → 擋下）。CH 跟上方輸出通道連動。
- **④ 自動認碟**：原本藏在 ⑧ 裡的 Linux NVMe rescan 獨立成一塊；勾啟用後「ARB／上電擷取後自動 rescan 判定」預設開。`paramiko` 加進 `requirements.txt` 與 exe（原本排除，exe 不能 SSH）；`run.bat`／`build.bat` 舊 `.venv` 沒有 `paramiko` 會自動補裝。
- **拿掉**：DUT 規格／電源設計表判比（`speccmp.py`、`specs/`）、通道＋bus name 表與 V/div 讀寫、P1–P24、上電時序、突波雜訊（`noise.py`）、合一張、讀回／寫入儀器設定。擷取不再存 pmeas／時序／突波檔；`summary.csv` 只留 序號、時間、方向、觸發方式、輔觸發、檔案數、資料夾、備註、ARB、NVMe 欄。bus name、對時、主輔同步、Auto scale 仍在連線後背景自動做。
- ③ 新增「⤒ 套用到兩台」（`settings.write_trigger`：只寫時基＋主觸發＋主輔同步，不動通道 V/div、P）。
- **設定自動儲存**（`%APPDATA%\scope_wave_saver\settings.json`，密碼不存），包含自訂 ARB 波形。版面檔升 v3，舊的收合／順序／分隔條重設。
- 修正：Linux SSH 背景執行緒原本直接讀 Tk 變數（`RuntimeError: main thread is not in main loop`）→ 改讀主執行緒快照；擷取完成後進度條被 `stop()` 歸零。
- 文件：README、操作手冊（13 頁 PDF）、截圖全部重產；`docs/make_images.py` 改成真的開 GUI 截圖＋依 widget 座標裁切；`samples/` 換成 Test ID 11＋自動認碟的示範輸出。
- 測試：`python -m pytest tests` 80 passed（新增 `test_custom_arb.py` 7 項：自訂 ARB 各形狀、Continuous 擋下、示範模式整段 ARB＋擷取＋自動認碟、summary 不再有時序／規格欄、套用觸發不動 V/div；`test_nvme_line.py` 版面 v3 重設）＋ `tests/gui_smoke_simple.py` 4 項（Xvfb 1920×1080：四塊卡片、六個 ARB 按鈕、自訂 ARB 頁 `winfo_ismapped` = 1 且高度 > 0；切回 Test ID 自訂頁隱藏；④ 關閉時不佔空間；設定自動儲存往返）。示範模式 GUI 跑過自訂 ARB × 2、Test ID 11（6 case＋認盤 PASS／FAIL）。**實機（N6705 下載自訂波形、兩台擷取、Linux SSH 認碟）未驗證。**


## 0.007 實機試接修正：N6705 一直逾時斷線、畫面不再顯示假資料（2026-12-02）

- 實機模式一開始「合一張」不畫示範波形，改寫「尚未擷取」（原本實機也畫假波形，看起來像有量到）。
- 「兩台實機畫面」只要有一台連上就更新那一台的 SCREEN_DUMP（原本要兩台都連上才更新，另一台斷線時兩張都停在示意圖）。
- 右上「主 / 輔觸發」：實機要兩台都連上才顯示「已同步」；否則顯示「未連線」或「6104 未連」（原本固定寫已同步）。
- **N6705 每 11 秒逾時斷線（實機）**：右上「N6705 輸出」燈條每 0.5 s 問 CH1–CH4 的 `OUTP?`，但 N6705C 只有 CH1、CH3 有模組，問沒插模組的通道不會回應 → 10 s VISA 逾時 → 標成斷線重連，一直循環；擷取每次在 arm 時被打斷，ARB 從沒跑、DUT 沒上電，所以兩台都沒有波形。改成連線時先問 `SYST:CHAN:LIST?`，燈條只問有模組的通道（讀不到才問全部）；紀錄多一行「模組通道：CH 1、3」。
- 示波器 Date/Time 被鎖（SNTP 或權限）時，對時不再記成「失敗」，改記「示波器時鐘鎖住（差 N s），不改；存檔時間一律用中控電腦」（存檔時間本來就用中控電腦）。
- 測試：100 項通過（新增 N6705 只問有模組通道 2 項）；Xvfb 截圖確認實機模式未連線時顯示「未連線」、合一張無假波形。

## 0.006 預設改接實機、VISA 位址自動找（2026-12-02 使用者：「交給你去確認 8208 6104 連線控制問題」）

- **原因**：程式原本**預設是示範模式**，雙擊 `ScopeWaveSaver.exe` 或 `run.bat` 都只連模擬示波器，8208HD／6104B／N6705 實機**完全沒收到指令**。使用者的紀錄每一行都是「模擬示波器：DATE 略過」「SIM0000」；8208HD 螢幕上時鐘比中控電腦快約 20 分鐘、bus name 沒寫，也對得上。
- **改法**：
  - 預設接實機；`--demo` 才是示範模式（舊的 `--real` 照樣接受，等於預設）。`docs/make_images.py` 截圖改加 `--demo`。
  - 新增 `scope_wave_saver/visa.py`：先 NI-VISA／Keysight IO，沒有再 pyvisa-py；兩個都沒有 → 紀錄寫「找不到 VISA：請安裝 NI-VISA…」，不再只顯示 `Wrapper not found`。
  - 示波器／N6705 的 VISA 位址（USB 序號）找不到時，列出 USB 上同廠牌的儀器、用 `*IDN?` 找同型號（8208HD 與 6104B 同 VID／PID，只能靠 `*IDN?` 分辨），找到就用並寫進紀錄；USB 上沒有 → 寫清楚要檢查開機、USB 線、Remote 設成 USBTMC。連線失敗照舊背景每 1、2、4…30 s 重試。
  - `ScopeWaveSaver.spec` 補 `scope_wave_saver.visa`、`lecroy`（**exe 要重新打包**：`build.bat`）。
- 測試：新增 `tests/test_real_default.py` 7 項（預設實機、`--demo`、`--real` 舊參數；序號不同時依 `*IDN?` 找到 8208HD／6104B／N6705；USB 上沒有的錯誤訊息；沒有 VISA 的錯誤訊息）。全部 98 項通過。Xvfb 截圖確認不帶參數啟動時沒有「示範模式」字樣，① 顯示三台斷線＋原因並背景重試。
- **實機未驗證**：請在測試站用新版確認 ① 三個點變綠、8208HD 時鐘被對成中控電腦時間。

## 0.005 run.bat／build.bat 只用 ASCII（2026-11-30 使用者：「run/build 一樣有問題交給你修」）

- 原本 bat 裡有中文註解和訊息（UTF-8）。cmd.exe 是用位元組位置讀 bat，遇到中文會讀錯位置，把半行文字當指令執行，畫面出現一堆「'1' 不是內部或外部命令…」。
- run.bat／build.bat 改成全英文 ASCII，流程不變（自動找 Autotest_tool → 第一次建 .venv 裝套件 → 執行／打包）；失敗時停在畫面上顯示錯誤。
- **Windows 實機未驗證**。
## 0.004 LCD 大小改為自動偵測（2026-11-30 使用者：「lcd 大小改為自動偵測」）

- 以前視窗寫死 1920×1040、字型固定點數；螢幕不是 1920×1080，或 Windows 顯示比例不是 100 % 時版面會跑掉。
- 現在開程式時（新模組 `scope_wave_saver/screenfit.py`，做法同 All in Test tool 的 `u2core/uiscale`）：
  1. 建視窗前宣告 Windows DPI aware → 偵測到的是 LCD 實際像素（125 %／150 % 顯示比例不會被當成 1536×864）。
  2. UI 縮放 = 實際像素 ÷ 1920×1080（取寬高較小者），夾在 80 %～150 %：1920×1080 = 100 %、2560×1440 = 133 %、4K = 150 %、1366×768 = 80 %（其餘捲動）。
  3. 視窗大小跟著偵測到的螢幕（寬度用滿、高度留工作列），最小尺寸不超過螢幕；Windows 開最大化。
- 工具列右邊加「UI 縮放 ▾」（同 All in Test tool 的共用選單）：自動／80…150 %，存 `%APPDATA%\scope_wave_saver\ui_scale.json`，重新開啟後生效；滑鼠停留顯示「偵測到螢幕 W×H → UI xx %」。
- 驗證：`tests/test_screenfit.py`（倍數、視窗尺寸、手動設定存讀、Tk scaling）；`python -m pytest tests` 91 passed；Xvfb 三種螢幕實際開 GUI：1920×1080 → 100 %、視窗 1920×1040；2560×1440 → 133 %、2560×1387；1366×768 → 80 %、1366×728，三種「UI 縮放 ▾」「▶ 擷取＋存檔」「已同步」都 `winfo_ismapped` = 1、高度 > 0、沒有超出螢幕右緣。**實機 Windows（DPI aware、125 % 顯示比例）未驗證。**

## 0.003 觸發中、N6705 輸出中顯示流水燈條（2026-11-29 使用者：「Trigger 中 可以UI 秀bar lighting 流水燈」「6705 輸出時也要有bar lighting indicator」）

- 狀態列中間加兩條燈條（用 Autotest 共用元件 `u2core.breathbar.BreathBar`，跟 All in Test tool 同一條）：
  - **觸發**：已 arm 等觸發、N6705 ARB 跑中 → 青色光帶由左往右流動；左邊文字跟著狀態（arm 中／等觸發／ARB 跑中，等觸發／讀波形／存檔／等認盤／待命）。斷線暫停灰、錯誤停止橘。
  - **N6705 輸出**：每 0.5 s 讀一次各通道 `OUTP?`，任一通道 ON → 流動並標「ON CH3」；全部 OFF 淡灰；N6705 沒連線灰。
- 放在原本的狀態列同一行，不多佔一列，版面高度不變（截圖座標不受影響）。
- 檔案：`scope_wave_saver/gui.py`、`n6705.py`（`output_states`）；`tests/test_lightbar.py`（3 項）；操作手冊工具列表（新增 9、10）、`09_toolbar.png`、`01_overview.png` 與 PDF 更新。
- 驗證：Linux Xvfb 1920×1080 示範模式 `python -m pytest tests` 82 passed；兩條燈條 `winfo_ismapped` = 1、629×10 px；示範模式跑 Test ID 11 ARB，觸發燈條依序「arm 中 → ARB 跑中，等觸發 → 讀波形／存檔 → 待命」，N6705 燈條在輸出期間「ON CH3」流動、結束「全部 OFF」。**實機 N6705 `OUTP? (@n)` 回應格式未驗證。**

## 0.002 V/div 讀回／寫入（2026-11-29 使用者：「Auto scale 調出來的 V/div 弄一個讀回儀器設定跟寫入儀器」）

- **③ 通道表的 V/div、Offset 改成可編輯**（原本是寫死的示意文字），初值 = Auto scale 會設的值（`u2core.scopescale.best_vdiv`）。
- **③ 新增「⤓ 讀回 V/div」「⤒ 寫入 V/div」**（取代沒接功能的「⤒ 寫入 bus name」「⤓ 讀回」）：只讀／只寫每個通道的 V/div、Offset，寫完讀回比對，不一致列在狀態結果；電流通道（IBUS）走 VBS `VerScale`／`VerOffset`。對象跟工具列「兩台／主／輔」一樣。
- **Auto scale 做完自動讀回**：連線後的 Auto scale、⑧ ARB 強制擷取後的 Auto scale，調完都讀回 V/div、Offset 填進 ③ 表（capture 新增 `emit("vdiv")`）。
- 工具列 **⤒ 寫入儀器設定／⤓ 讀回儀器設定** 也帶 V/div、Offset（原本讀回有讀但沒填回畫面、寫入沒送）；寫 V/div 後「重連後重新套用」的設定一起更新。
- 示範模式：`SimScope` 記住寫入的 V/div、Offset 並可讀回；連線 Auto scale 在示範模式也真的送到模擬示波器。
- 檔案：`scope_wave_saver/settings.py`（`read_vdiv`、`write_vdiv`）、`gui.py`、`capture.py`、`lecroy.py`；刪除不再使用的 `demo_scale.py`；新增 `tests/test_vdiv_rw.py`（3 項）、`tests/test_testid_arb.py` 加 Auto scale 讀回檢查；操作手冊 5.4、圖 5-16（`05_channels_p.png`）、工具列表與 PDF 更新。
- 驗證：Linux Xvfb 1920×1080 示範模式 `python -m pytest tests` 79 passed；GUI 量測兩顆按鈕與 ③ 兩個分頁的 V/div、Offset 欄 `winfo_ismapped` = 1、高度 29 px；示範模式連線後表格自動填入 Auto scale 結果（CORE 0.2 V/div、−0.42 V），改值 → 寫入 → 讀回一致，填非數字會擋下並標失敗。**實機（兩台示波器的 `VOLT_DIV?`／`OFFSET?`、IBUS 的 VBS 讀寫）未驗證。**

## 0.001 ARB 只做 Test ID 3／5／10／11／12、沒觸發也存波形＋Auto scale、拿掉不需要的 UI（2026-11-29 使用者：「這個 Ui tool 定義給 3/5/10/11/12 用即可」「沒觸發也可存波形 +auto scale」「左下角記錄視窗可刪除 沒必要UI 呈現都可以刪除」）

- **⑧ ARB 改成五個 Test ID 按鈕**（取代 Ramp／Brownout margin／Instant ON-OFF-ON 三個範本按鈕；舊範本仍留在 `arbtpl.py`，`--arb-tpl RAMP` 等還能用）。波形直接呼叫 Autotest_tool `u2core.vinsv`／`resetprofile`，與 All in Test tool 同一套定義；每個 case 一次 ARB＝一次擷取：
  - Test ID 3：官方 13 個 t1（1.65 ms–5 s）× Ramp up／down = 26 case（`vinsv.ramp_config`；結束停在最後電壓，上／下交替不會先跳回 DC）
  - Test ID 5：Falling 階梯 12 → 4 V、Rising 階梯 0 → 9 V，0.5 V／階、每階 20 ms（STA；選 M.2 自動換 `resetprofile.PARAMS["M2"]`）
  - Test ID 10：80–120 % 九個準位（12 V 用表列 9.6–14.4 V），每準位停 3 s
  - Test ID 11：表上 case 1–6（t = 10／20／30／40／150／250 ms），每個 case 先 0 V 再 ON（t 從 ON 起算）→ 0 V 2 s → VIN；case 7–10 需 DUT UART 下 CAP test，本工具不跑，結果表列 N/A
  - Test ID 12：intermediate potential 4 個 pattern（6 V 維持 3 ms／3 s，含 cycle 10 次）
  - 主觸發斜率跟 Test ID：3、5 = Either，10、11、12 = Falling；Test ID 模式下「掃描」固定逐 case（選單停用）
- **`TestID_結果.csv`**：每個 case 一列（序號｜Test ID｜Case｜條件｜Point｜觸發｜PC recognition｜Notes｜資料夾）；PC recognition = 上電後自動 rescan 認盤（OK → PASS、掉盤／降速… → FAIL、沒啟用或 SSH 失敗 → N/A）。
- **沒觸發也存波形＋Auto scale**（⑧ 勾選框，預設開）：ARB 跑完主（C8 VIN）沒觸發 → 主送 `FRTR` 強制擷取（輔沒跟也送），照常存波形、算時序／突波；`summary.csv` 新增「觸發方式」欄（主觸發／未觸發 → 強制擷取／未觸發（沒存波形））；存完兩台 Auto scale（`u2core.scopescale.auto_scale_channels`，VIN／VBUS 範圍 = 這組 ARB 最高電壓，例如 Test ID 10 = 14.4 V）。取消勾選 = 舊行為。示範模式 `SimScope` 支援 `FRTR`。
- **拿掉不需要的 UI**：右欄「紀錄」面板（紀錄只寫 `桌面\scope waveform\scope_wave_saver.log`）、工具列沒接功能的「⟳ 實圖即時更新」「結果資料夾」「匯出 CSV／報告」、狀態列「子視窗：點 ▾/▸…」提示，以及各卡片裡的長說明文字（ARB 流程改成 ⚡ 按鈕的滑鼠提示）。左欄不再被長說明撐寬 → `left_ratio` 固定 1125／1920，版面同改版前。
- 檔案：`scope_wave_saver/arbtpl.py`（`TESTIDS`、`tid_cases`、`vmax`）、`capture.py`（強制擷取、Auto scale、Test ID 結果表）、`gui.py`、`lecroy.py`（`FRTR`）、`tests/test_testid_arb.py`（11 項，含示範模式整段擷取）；`docs/make_images.py` 跟新版面、28 張截圖與操作手冊 PDF（41 頁）重產；新截圖 `screenshots/ui_arb_testid.png`。
- 驗證：Linux Xvfb 1920×1080 示範模式，`python -m pytest tests` 76 passed；GUI 量測五個 Test ID 按鈕、參數欄、勾選框 `winfo_ismapped` = 1 且高度 > 0；示範模式 `--arb-tpl SV10／SV11／SV12 --arb 1` 整段跑完（Test ID 10 九個 case 全部「未觸發 → 強制擷取」並存波形）。**實機（N6705、兩台示波器 `FRTR`、Auto scale）未驗證。**


> 2026-11-29 使用者：GitHub repo 由 `8208-6104-Remote-Console` 改名為 `Dual-Scope-with-Power-Supply-Remote`。舊網址 GitHub 會自動轉址。

## 這個工具做什麼

| 功能 | 說明 |
|---|---|
| ① 儀器連線 | 8208HD（主）、6104B（輔）、N6705（ARB）USB VISA 背景自動連線、斷線重連；連上後自動對時、主 Aux Out → 輔 EXT 同步、bus name、Auto scale。N6705 不動輸出 |
| ② N6705 ARB 設定 | 輸出通道（預設 CH3，不帶電壓）＋ **電源手動**（預設 0 V）＋ Test ID 3／5／10／11／12 或 **自訂 ARB**（N6705 前面板全部形狀）；循環、結束後關輸出或維持、沒觸發也存波形 |
| ③ 觸發＋擷取 | 主觸發（預設 C8 VIN，準位 = ARB 最高電壓 50 %，斜率跟 Test ID）、T/div、Delay、只擷取次數、存檔位置、波形格式 |
| ④ 自動認碟 | 測試主機（開程式自動連線：Windows w2agent／Linux u2agent，同 All in Test）：PCIe rescan → `nvme list`／link／SMART → OK／掉盤／降速／降寬；ARB 每個 case 後自動跑 |
| 右欄 | 兩台 SCREEN_DUMP 上下接合（輔上主下）、**Rail 時序整理**（各 rail Rise／Fall time、Δt 對 VIN，本次＋平均）、擷取結果、NVMe 認碟表 |

| HTML 報告 | 結束自動產生 `報告.html`（All in Test 同版面：摘要頁＋完整附錄；表頭、Test ID 結果、Rail 時序整理、每個 ARB case 的實圖＋ARB 波形＋各通道波形） |

![Rail 時序整理表](screenshots/ui_rail_table.png)

![HTML 報告摘要頁](screenshots/report_html.png)

![自訂 ARB 設定頁（User Defined）＋ 自動認碟](screenshots/ui_arb_nvme.png)

### 一次 ⚡ ARB＋擷取

1. 套用主觸發 → 輔 arm → 主 arm（等 pre-trigger 填滿）。
2. N6705 下載這個 case 的 ARB → `OUTP ON` → `INIT:TRAN` → `*TRG`。
3. 等主觸發（逾時 = ARB 長度 + 1 s）；沒觸發且勾「沒觸發也存波形」→ 主送 `FRTR`（輔沒跟也送），存完兩台 Auto scale。
4. 讀兩台 SCREEN_DUMP、每通道 `Cn:WAVEFORM? ALL` → 存檔。
5. 啟用自動認碟 → ARB 跑完 settle 後背景 rescan → 判定寫進 `summary.csv`、`TestID_結果.csv`（PC recognition）、`info.json`、`nvme_check.log`。
6. ■ 停止／錯誤／關視窗 → N6705 `ABOR:TRAN` → `OUTP OFF`（或維持最後電壓）。

## 架構

```mermaid
flowchart TB
  subgraph ui ["介面"]
    GUI["gui.py　工具列／① 連線／② ARB 設定／③ 觸發＋擷取／④ 自動認碟／右欄實圖"]
    FOLD["foldui.py　收合／拖移／分隔條"]
    PANEL["u2core.arbmodule.ArbPanel　自訂 ARB（N6705 全形狀）"]
  end
  subgraph ctrl ["流程"]
    CAP["capture.py　ARB＋擷取／強制擷取／存檔／summary.csv／TestID_結果.csv"]
    TPL["arbtpl.py　Test ID 3／5／10／11／12 ＋ CUSTOM"]
    SET["settings.py　套用觸發、主輔同步"]
    LNK["link.py　每台一把鎖、心跳、USB 重連"]
    NVC["nvmecheck.py　自動認碟判定（背景）"]
  end
  subgraph inst ["儀器"]
    LEC["lecroy.py　8208HD／6104B（示範 SimScope）"]
    N67["n6705.py　N6705（示範 SimN6705）"]
    NVH["nvmehost.py　測試主機 agent（w2agent／u2agent）"]
    PCL["u2core.pclink　測試主機自動連線（RJ45／USB）"]
  end
  CMP["composite.py　兩台實圖上下接合"]
  U2["Autotest_tool u2core（theme／ui／arbmodule／vinsv／scopescale／timesync）"]
  GUI --- FOLD
  GUI --> PANEL
  GUI --> TPL
  GUI --> CAP
  GUI --> SET
  GUI --> LNK
  GUI --> PCL
  NVH --> PCL
  CAP --> TPL
  CAP --> LNK
  CAP --> CMP
  CAP --> NVC --> NVH
  CAP --> RST["railstat.py　Rise／Fall／Δt 平均"]
  CAP --> REP["report.py　報告.html"] -.-> U2
  LNK --> LEC
  LNK --> N67
  TPL -.-> U2
  PANEL -.-> U2
```

## 儀器與通道

| 角色 | 機型 | 通道 |
|---|---|---|
| MASTER | WaveRunner 8208HD | C1–C8 = CORE、DDRVPP、GPIO、DDRIO、PHYIO、NFIO、NFCORE、**VIN（主觸發）** |
| SLAVE | HDO6104B | C1 RSTn、C2 VBUS、C3 BUSPG、C4 IBUS（電流 A） |
| 主 → 輔 | BNC | 8208HD Aux Out（TriggerOut）→ 6104B EXT（EX10、0.5 V、↑） |
| ARB 電源 | N6705 | 預設 CH3 = DUT VIN；CH1 可選，CH2／CH4 在進階 |

## 執行（Windows）

需要：Python 3.10–3.13（64 位元）、NI-VISA 或 Keysight IO Libraries、Autotest_tool（放同一層會自動找到，例 `C:\SSD_Tool\Autotest_tool`）。套件見 `requirements.txt`（numpy、matplotlib、pillow、pyvisa、pyvisa-py、pyserial、paramiko）。測試主機要裝 w2agent（Windows）或 u2agent（Linux），配對設定跟 All in Test 共用。

**雙擊 `run.bat`**（第一次建 `.venv` 裝套件；舊 `.venv` 缺 paramiko／pyserial 會補裝；用 pythonw 啟動、不留 cmd 視窗，除錯用 `run.bat --console`）。預設接實機；示範模式：`run.bat --demo`。本機 clone 只要 `git pull`。

```bat
py -3 -m pip install -r requirements.txt
py -3 -m scope_wave_saver.gui            REM 接實機
py -3 -m scope_wave_saver.gui --demo     REM 示範（模擬示波器＋N6705＋測試主機）
```

### 啟動參數

| 參數 | 說明 |
|---|---|
| `--demo` | 示範模式（舊參數 `--real` 照樣接受，等於預設） |
| `--arb-tpl SV3\|SV5\|SV10\|SV11\|SV12\|CUSTOM` | 開啟時選好 ARB |
| `--arb-ch 1\|2\|3\|4` | ARB 輸出通道（預設 3） |
| `--arb N` | 開啟後自動 ⚡ ARB＋擷取，循環 N 次 |
| `--capture N` | 開啟後自動只擷取 N 次（0 = 直到停止） |
| `--nvme` | 開啟時啟用自動認碟 |
| `--nvme-fail-rate 0.2`、`--nvme-sim-seq ok,drop,…` | 示範：認碟情境 |
| `--folder <資料夾>` | 存檔位置 |
| `--settings <檔或 ->`、`--layout <檔或 ->` | 設定檔／版面檔；`-` = 不讀不寫 |
| `--fold`、`--unfold` | 測試／截圖：強制收合／展開（`conn,arb,trig,nvme_cfg,shots,saved,nvme`） |
| `--unplug 6104B:4@3` | 示範：模擬拔 USB |
| `--sim-window=-8,10` | 示範：模擬波形時間窗（ms）；預設 -2,8 只看得到 RSTn 前後 |
| `--shot <png>`、`--shot-after 秒` | 截圖後關閉 |

## 輸出

```
桌面\scope waveform\<前綴>_<日期時間>_連續\
├── summary.csv          序號、觸發時間、方向、觸發方式、輔觸發、檔案數、資料夾、備註、ARB 欄、NVMe 欄
├── TestID_結果.csv      Test ID：Case｜條件｜Point｜觸發｜PC recognition｜Notes
├── rail_時序整理.csv    各 rail Rise／Fall／Δt 上電／Δt 下電 的平均、最小、最大、次數（ms）
├── 報告.html            HTML 報告（u2core.htmlreport 版面；結束自動產生）
├── run_info.json        報告用：儀器型號、中控電腦、ARB、觸發
├── nvme_check.log       啟用自動認碟才有
└── 0001_<時分秒>\        畫面_上下.png、兩台實圖、每通道 .trc／CSV（／NPZ）、info.json
```

範例：`samples/ARB_TestID11_自動認碟_示範/`（示範模式；case 3、6 模擬掉盤；含 `報告.html`、`rail_時序整理.csv`）。

## 測試

```bat
py -3 -m pytest tests
REM GUI 煙霧測試（要有畫面；Linux 用 Xvfb）：
py -3 -m pytest tests/gui_smoke_simple.py
```

目前 `tests` 83 項＋ GUI 5 項。

## 打包 exe

雙擊 **`build.bat`** → `dist\ScopeWaveSaver\ScopeWaveSaver.exe`（打包前後保留 `portable`）。`ScopeWaveSaver.spec` 從 Autotest_tool 收 `u2core`（含 `arbview` 給自訂 ARB 頁），測試主機自動連線（`u2core.pclink`、`plp5.agent`、`lrc_win`、pyserial、paramiko）一起打包。**exe 要重新打包**。

## 目錄清單

```
.
├── README.md / README_zh-TW.md        說明（後者指向本檔）
├── requirements.txt                   執行依賴（含 pyserial、paramiko）
├── run.bat / build.bat                啟動／打包（只用 ASCII）
├── run_gui.py / ScopeWaveSaver.spec   exe 入口／PyInstaller 設定
├── scope_wave_saver/
│   ├── gui.py                         主視窗：工具列、① 連線、② ARB 設定、③ 觸發＋擷取、④ 自動認碟、右欄
│   ├── capture.py                     ARB＋擷取流程、強制擷取＋Auto scale、存檔、summary.csv、TestID_結果.csv
│   ├── arbtpl.py                      Test ID 3／5／10／11／12（u2core.vinsv）＋ CUSTOM 自訂 ARB
│   ├── n6705.py                       N6705 下載／啟動／安全中止、SimN6705
│   ├── lecroy.py                      LeCroy VISA、SimScope
│   ├── link.py                        每台儀器一把鎖、心跳、USB 自動重連
│   ├── visa.py                        NI-VISA／pyvisa-py 後端、依 *IDN? 找位址
│   ├── settings.py                    主輔同步、套用觸發（write_trigger）、讀寫 V/div（Auto scale 讀回用）
│   ├── busname.py / pmeas.py          bus name 寫入；觸發通道解析（P 量測 UI 已拿掉）
│   ├── sequencing.py / rails.py       上／下電方向、各 rail 10–90 % 與上／下電時間；通道名與標稱
│   ├── railstat.py                    Rail 時序整理表：Rise／Fall time、Δt、平均（rail_時序整理.csv）
│   ├── report.py                      HTML 報告內容（交給 u2core.htmlreport.write_summary 排版）、中控電腦資訊
│   ├── nvmehost.py / nvmecheck.py     測試主機 agent（w2agent／u2agent）NVMe rescan；自動認碟判定
│   ├── figs.py                        報告圖：每個 ARB case 的 ARB 波形、各通道波形
│   ├── composite.py / demo_screens.py 兩台實圖上下接合；示範示意圖
│   ├── foldui.py / tkfit.py / screenfit.py  收合版面；文字不截斷；LCD 自動縮放
│   ├── tooldir.py                     找 Autotest_tool
│   └── assets/                        示範 PLACEHOLDER 實圖
├── tests/                             離線測試（假儀器、假主機）＋ gui_smoke_simple.py
├── docs/
│   ├── 操作手冊.md / 操作手冊.pdf      圖文版操作手冊
│   ├── img/                           手冊截圖（make_images.py 產生）
│   ├── make_images.py                 開 GUI（示範模式）截圖、依 widget 座標裁切
│   └── build_pdf.py                   Markdown → PDF（Chrome 無頭列印）
├── samples/                           示範輸出
└── screenshots/                       README 截圖
```

程式紀錄寫在 `桌面\scope waveform\scope_wave_saver.log`。

## 待辦事項

| # | 優先 | 項目 | 要做什麼 | 狀態 |
|---|---|---|---|---|
| 1 | 高 | 實機：自訂 ARB 下載 | N6705 實機確認各形狀（User Defined、Staircase、Pulse…）下載與輸出波形一致 | 未實機（只在模擬 N6705 驗證過） |
| 2 | 高 | 實機：兩台擷取 | arm 順序、主觸發、輔跟隨、`FRTR` 強制擷取、SCREEN_DUMP 格線區（`composite.GRID_FRAC`） | 未實機 |
| 3 | 高 | 實機：測試主機自動認碟 | Win11 w2agent：`@rescan`、`nvme list`、`@nvme_link`、`@remove_rescan`；Linux u2agent：rescan、`nvme list`／`smart-log`；settle／逾時是否夠；跟 All in Test 同時開時 COM 不要互搶 | 未實機（只在假 agent／模擬驗證過） |
| 3b | 高 | 實機：電源手動 | N6705 CH3 設 0 V／其他電壓、輸出 ON／OFF、MEAS:VOLT? 讀回 | 未實機 |
| 4 | 中 | exe 重新打包 | `build.bat`，確認 paramiko、`u2core.arbview`、`u2core.htmlreport` 與 logo 有收進去，自訂 ARB 頁、HTML 報告可用 | 未打包 |
| 5 | 中 | Windows 畫面 | 微軟正黑體字寬、最大化、125 %／150 % 顯示比例下 ② 自訂 ARB 頁排版 | 只在 Linux Xvfb 1920×1080 驗證過 |
| 6 | 中 | 時基涵蓋 ARB 事件 | Test ID 3（最長 5 s ramp）、Test ID 12（3 s hold）、長的自訂 ARB 要調 T/div、Delay | 使用者確認 |
| 7 | 低 | Test ID 11 case 7–10 | 需 DUT UART 下 CAP test，本工具不跑，結果表 N/A | 不做（用 All in Test tool） |
| 8 | 低 | Test ID 5 階梯 | 實機確認 RSTn 有越過、每階 20 ms 夠 reset IC 反應 | 未實機 |

## 參考（Autotest_tool）

| 功能 | 模組 |
|---|---|
| ARB 設定頁、驗證、SCPI、CSV | `u2core.arbmodule`（`ArbPanel`、`validate`、`download`）、`u2core.arbview` |
| Test ID 波形 | `u2core.vinsv`、`u2core.resetprofile` |
| 實圖／波形 | `u2core/scope8208.py`（`SCREEN_DUMP`）、`u2tools/timing/scope_hdo.py`（`Cn:WAVEFORM? ALL`） |
| 主從觸發 | `u2core/scope2.py`（`AUXILIARY_OUTPUT TRIGGER_OUT`、`EX10`） |
| Auto scale／對時 | `u2core/scopescale.py`、`u2core/timesync.py`／`scopeext.py` |
| HTML 報告版面 | `u2core/htmlreport.py`（`write_summary`）、`u2core/reportlayout.py`（原樣呼叫，不改） |

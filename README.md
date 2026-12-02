# Dual Scope with Power Supply Remote（ScopeWaveSaver）

## 更新紀錄

## 0.009 下電 case 不再每個 rail 都判「低於設計 min」（2026-12-02 實機 Test ID 3 全 26 組）

- **換上另一台 HDO6104B**：原本那台四個通道不接探棒、GND 耦合仍負向飽和（硬體／校正資料故障，待重灌 MAUI 或送修）。程式依 `*IDN?` 自動找到新的 6104，不用改位址。
- **實機 Test ID 3 全 26 組都觸發**（T/div 5 ms、Delay +10 ms、觸發斜率 Either）：上電 13 組、下電 13 組，主觸發 → Aux Out → 輔 EXT 都有跟上。
- **下電判定錯誤**：設計表比對的「穩態值」原本固定取窗口最後 25 %（或 t_on 之後）——下電時那段已經關電是 0 V，所以 CORE～NFCORE 全部「低於設計 min」。改成下電取 **關電之前**（高門檻往下穿越之前，沒有穿越就取窗口最前 25 %）；窗口開始前就已關電（開頭低於標稱一半）→ N/A，不判 FAIL。上電不變。
- 測試：106 項通過（新增 `tests/test_steady_down.py` 5 項）。

## 0.008 N6705 不再被判斷線、8208HD bus name 讀回確認（2026-12-02 實機）

- **N6705 每 11 s 斷線的真正原因**：這台 N6705C 的 CH1 是 **Double Wide** 模組（佔 CH1＋CH2 兩格），CH4 是電子負載；問 `OUTP? (@2)` 不回應，`SYST:CHAN:LIST?` 也不回應（§0.007 的改法沒用）。改成燈條每個通道最多等 2 s、沒回應的通道記下來以後不再問、清掉 VISA 緩衝，**不再把整條連線判成斷線**；燈條讀不到不影響擷取／ARB。
- **8208HD 通道名稱沒變**（使用者：「8208 ch name 沒改」「6104 是有變的」）：原本寫 Alias 後不檢查就回報 OK。改成寫完 `VBS? 'return=app.Acquisition.Cn.Alias'` 讀回比對，對不上 → 改寫波形 Label，紀錄寫出哪幾個 CH 讀回不符。
- **ARB 下載誤報錯誤**（實機：`-222 Data out of range；-420 Query UNTERMINATED`）：其實是燈條問 CH2 留在錯誤佇列的舊錯誤，下載後讀 SYST:ERR? 就被當成下載失敗。改成燈條問失敗時、ARB 下載前都先 `*CLS`。
- **6104 跳「Reference clock unlock」**：All in Test tool 雙示波器同步會把參考時脈設成 External（10 MHz），本工具不接 10 MHz → 連線時兩台都設回 Internal（`app.Acquisition.Horizontal.ReferenceClock`）。**只在讀回是 EXT 時才寫**：實機每次連線都寫，6104 在 1 s 內 USB 斷線（VI_ERROR_NCIC），重連又寫又斷。
- ARB 下載回報錯誤時，逐條重送並讀 SYST:ERR?，紀錄寫出是哪個指令出錯（實機查到：先前的 -222／-420 是燈條問 CH2 留下的舊錯誤，下載前 *CLS 後就沒了）。
- **ARB 啟動 `+309 Cannot initiate, voltage and current in FIXed mode`**：下載後補送 `VOLT:MODE ARB,(@ch)`（`u2core.arbmodule` 沒送；plp5 有）；安全中止時 `ABOR:TRAN` 後切回 `VOLT:MODE FIX`。
- **存下來的圖中文變方框**（實機 Windows 沒有 Noto Sans CJK，終端機一直刷 `findfont … not found`）：新增 `scope_wave_saver/fonts.py`，只挑這台電腦有裝的 CJK 字型（Windows 為 Microsoft JhengHei），上電時序圖、合一張、突波圖都改用它。
- **實機第一次跑通**（11:21，M.2 3.3 V、Test ID 3 t1 3.3 ms）：8208HD 在 RSTn 上升觸發，存到 GPIO／DDRIO／NFIO／NFCORE 上升與 RSTn（t = +0.18 ms）；6104B 沒跟著觸發（待查 Aux Out → EXT BNC）。
- 測試：101 項通過（N6705 沒回應通道 1 項、bus name 讀回 2 項）。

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
- **沒觸發也存波形＋Auto scale**（⑧ 勾選框，預設開）：ARB 跑完主（C8 RSTn）沒觸發 → 主送 `FRTR` 強制擷取（輔沒跟也送），照常存波形、算時序／突波；`summary.csv` 新增「觸發方式」欄（主觸發／未觸發 → 強制擷取／未觸發（沒存波形））；存完兩台 Auto scale（`u2core.scopescale.auto_scale_channels`，VIN／VBUS 範圍 = 這組 ARB 最高電壓，例如 Test ID 10 = 14.4 V）。取消勾選 = 舊行為。示範模式 `SimScope` 支援 `FRTR`。
- **拿掉不需要的 UI**：右欄「紀錄」面板（紀錄只寫 `桌面\scope waveform\scope_wave_saver.log`）、工具列沒接功能的「⟳ 實圖即時更新」「結果資料夾」「匯出 CSV／報告」、狀態列「子視窗：點 ▾/▸…」提示，以及各卡片裡的長說明文字（ARB 流程改成 ⚡ 按鈕的滑鼠提示）。左欄不再被長說明撐寬 → `left_ratio` 固定 1125／1920，版面同改版前。
- 檔案：`scope_wave_saver/arbtpl.py`（`TESTIDS`、`tid_cases`、`vmax`）、`capture.py`（強制擷取、Auto scale、Test ID 結果表）、`gui.py`、`lecroy.py`（`FRTR`）、`tests/test_testid_arb.py`（11 項，含示範模式整段擷取）；`docs/make_images.py` 跟新版面、28 張截圖與操作手冊 PDF（41 頁）重產；新截圖 `screenshots/ui_arb_testid.png`。
- 驗證：Linux Xvfb 1920×1080 示範模式，`python -m pytest tests` 76 passed；GUI 量測五個 Test ID 按鈕、參數欄、勾選框 `winfo_ismapped` = 1 且高度 > 0；示範模式 `--arb-tpl SV10／SV11／SV12 --arb 1` 整段跑完（Test ID 10 九個 case 全部「未觸發 → 強制擷取」並存波形）。**實機（N6705、兩台示波器 `FRTR`、Auto scale）未驗證。**

> 2026-11-29 使用者：GitHub repo 由 `8208-6104-Remote-Console` 改名為 `Dual-Scope-with-Power-Supply-Remote`（雙示波器 8208HD＋6104B ＋ N6705 電源遠端控制）。舊網址 GitHub 會自動轉址。

中控電腦上的雙示波器遠端工具：主 **Teledyne LeCroy WaveRunner 8208HD（MASTER，8 CH）** ＋ 輔 **HDO6104B（SLAVE，4 CH）**。
設定觸發與 bus name、P1–P24 量測，連線後在背景自動對時、Auto scale，並把主 **Aux Out → 輔 EXT** 設成主從觸發（不用 10 MHz 同步）。兩台 **SCREEN_DUMP 實圖**上下無縫接合顯示，波形與量測存到中控電腦。

電源方面接 Keysight **N6705**，ARB 只做 **Test ID 3／5／10／11／12**（波形同 All in Test tool `u2core.vinsv`），套到**一個**選中的輸出通道（CH1／CH3 選擇，**預設 CH3 VIN**；CH2／CH4 在進階）。選用 Linux SSH 做 NVMe rescan；U.2／M.2 電源設計表可與實測做判比。

> **目前狀態：預設接實機**（USB VISA；2026-12-02 起，§0.006）。加 `--demo` 才是示範模式（模擬示波器 `SimScope` ＋ 模擬 N6705 `SimN6705`，畫面上的示波器圖是 PLACEHOLDER 示意圖）。連續擷取、上／下電時序、USB 重連、ARB＋擷取都已在示範模式跑過；**實機流程尚未完整驗證**。

> **📘 操作手冊（圖文版，給測試人員）：[docs/操作手冊.md](docs/操作手冊.md)　｜　[PDF](docs/操作手冊.pdf)**
> 安裝與啟動、畫面總覽（編號標註）、儀器接線、每個功能的步驟流程、輸出檔案說明與常見問題。

![主畫面（1920×1080，示範模式）](screenshots/ui_1080p.png)

![上電時序：輔機訊號 VIN／VBUS／IBUS／BUSPG 列在前](screenshots/ui_seq_powerup.png)

## 架構圖

### 1. 模組與資料流

箭頭＝實際的 `import`／呼叫（已對照程式碼）；虛線＝延遲載入或回呼。

```mermaid
flowchart TB
  subgraph ui ["介面"]
    GUI["gui.py　主視窗／工具列／①–⑩／指令列"]
    FOLD["foldui.py　收合／拖移／分隔條／ui_layout.json"]
  end

  subgraph ctrl ["流程控制"]
    CAP["capture.py　連續擷取／ARB＋擷取／存檔／summary.csv"]
    SET["settings.py　讀回／寫入儀器設定"]
    TPL["arbtpl.py　Test ID 3／5／10／11／12"]
    LNK["link.py　每台一把鎖、心跳、USB 自動重連"]
    NVC["nvmecheck.py　上電後自動認盤＋判定（背景執行緒）"]
  end

  subgraph inst ["儀器層（USB VISA）"]
    LEC["lecroy.py　LeCroyScope／示範 SimScope"]
    N67["n6705.py　N6705／示範 SimN6705"]
    VISA["pyvisa／pyvisa-py"]
    HW["8208HD 主／6104B 輔／N6705"]
  end

  subgraph lnx ["選用 Linux NVMe"]
    NVME["nvmehost.py　rescan／認碟／SMART"]
    PK["paramiko（僅實機 SSH 才載入）"]
    HOST["Linux 主機"]
  end

  subgraph ana ["PC 分析（純計算）"]
    RAILS["rails.py　通道名／標稱／列序 SIGNAL_ORDER"]
    BUS["busname.py　通道 Alias／Label"]
    PME["pmeas.py　P1–P24（示波器／PC）"]
    SEQ["sequencing.py　上下電時序／slew／Δt"]
    NZ["noise.py　過衝／欠衝／漣波／RMS"]
    SPC["speccmp.py　U.2／M.2 設計規格判比"]
    CMP["composite.py　上下實圖接合"]
  end

  FILES["輸出：PNG／.trc／CSV／NPZ／info.json／summary.csv／nvme_check.log"]
  U2["Autotest_tool u2core（U2_TOOL_DIR）"]

  GUI --- FOLD
  GUI -->|"建立並使用"| LNK
  GUI --> CAP
  GUI --> SET
  GUI --> TPL
  GUI --> NVME
  GUI --> SEQ
  GUI --> NZ
  GUI --> SPC
  GUI --> CMP
  GUI --> PME
  GUI --> BUS
  LNK -->|"包住每台儀器"| LEC
  LNK --> N67
  LEC --> VISA
  N67 --> VISA
  VISA --> HW
  N67 --> TPL
  CAP --> LNK
  CAP --> CMP
  CAP --> PME
  CAP --> SEQ
  CAP --> NZ
  CAP --> NVC
  CAP --> NVME
  CAP -.->|"ARB（延遲載入）"| N67
  CAP -.->|"套觸發（延遲載入）"| SET
  CAP -.->|"spec_compare 回呼"| SPC
  NVC --> NVME
  NVME --> PK --> HOST
  SET --> BUS
  SET --> PME
  SET --> LEC
  LEC --> RAILS
  SEQ --> RAILS
  NZ --> RAILS
  NZ <-.-> SPC
  SPC -.-> RAILS
  CAP --> FILES
  GUI -.-> U2
  TPL -.-> U2
  SPC -.-> U2
```

資料流摘要：`gui.py` 為每台儀器建立 `link.Link`（裡面包 `LeCroyScope`／`N6705`，示範模式換成 `SimScope`／`SimN6705`），連線、對時、Auto scale 與重連都在背景。擷取流程在 `capture.py`：先輔 arm、再主 arm，ARB 時再叫 N6705 啟動，等主觸發後讀波形，交給 `pmeas`／`sequencing`／`noise` 在 PC 計算；規格判比由 GUI 以回呼（`spec_compare`）交給 `speccmp`（它會用到 `noise` 的結果）。Linux NVMe 是選用路徑，未勾選時不連線、也**不 import paramiko**；「上電後自動 rescan」由 `capture.py` 在上電事件後交給 `nvmecheck.py` 在背景執行緒判定，不卡畫面。版型與電源設計表優先使用 Autotest_tool 的 `u2core`（`U2_TOOL_DIR`），沒有時改用隨附 `specs/`。

### 2. 一次擷取的流程（連線 → 設定 → 觸發 RSTn → 擷取 → 分析 → 認盤 → 存檔）

```mermaid
flowchart LR
  subgraph s1 ["1 連線與設定（背景自動）"]
    A["USB 連線<br/>link.py"] --> B["對時／Auto scale<br/>主 Aux Out → 輔 EXT"]
    B --> C["套用觸發<br/>C8 RSTn 0.9 V<br/>斜率 Rising／Falling／Either"]
  end
  subgraph s2 ["2 擷取（capture.py）"]
    D["輔先 arm、主後 arm"] --> E{"ARB？"}
    E -->|"是"| F["N6705 下載 ARB<br/>OUTP ON → INIT:TRAN → *TRG"]
    E -->|"否"| G["等 DUT 上／下電"]
    F --> H["等主 C8 觸發<br/>輔跟隨（逾時仍存主）"]
    G --> H
    H --> I["讀 SCREEN_DUMP<br/>＋ Cn:WAVEFORM?"]
  end
  subgraph s3 ["3 PC 分析"]
    J["P 量測<br/>pmeas.py"] --> K["時序／slew／Δt<br/>sequencing.py"] --> L["突波／雜訊<br/>noise.py"]
  end
  subgraph s4 ["4 選用：自動認盤"]
    N["背景：settle → rescan → 輪詢 → 判定<br/>nvmecheck.py → nvmehost.py"]
  end
  subgraph s5 ["5 規格判比與存檔"]
    M["規格判比<br/>speccmp.py"] --> O["存 PNG／.trc／CSV／NPZ<br/>時序、突波雜訊、pmeas.csv、info.json<br/>summary.csv 加一列、nvme_check.log"]
  end
  C --> D
  I --> J
  K -.->|"判定為上電或 ARB"| N
  L --> M
  N --> M
```

### 3. 擷取時序圖（誰在什麼時候做什麼）

```mermaid
sequenceDiagram
  autonumber
  participant U as 測試人員
  participant G as gui.py
  participant L as link.py（每台一個 Link）
  participant S as 6104B 輔
  participant M as 8208HD 主
  participant P as N6705
  participant C as capture.py
  participant A as 分析模組
  participant X as nvmecheck → Linux
  U->>G: 開程式（run.bat／ScopeWaveSaver.exe，預設接實機）
  G->>L: 建立 Link，背景連線
  L->>S: 連線、對時、Auto scale
  L->>M: 連線、對時、Auto scale、Aux Out 接輔 EXT
  L->>P: 連線、*CLS、對時（不動輸出）
  U->>G: 按 ▶ 擷取＋存檔 或 ⚡ ARB＋擷取
  G->>C: start（設定、回呼）
  loop 每一次擷取
    C->>M: 套用觸發（C8 RSTn、0.9 V、斜率）
    C->>S: arm SINGLE（輔先）
    C->>M: arm SINGLE（主後）
    opt ARB
      C->>P: 下載 ARB、OUTP ON、INIT:TRAN、*TRG
    end
    M-->>C: 主觸發（INR? 輪詢）
    S-->>C: 輔跟隨觸發（Aux Out → EXT）
    C->>S: SCREEN_DUMP、Cn:WAVEFORM?
    C->>M: SCREEN_DUMP、Cn:WAVEFORM?
    C->>A: P 量測、時序與 slew、突波雜訊
    opt 上電後自動認盤
      C-)X: 背景：settle、rescan、輪詢、判定
      X--)C: 結果（OK、掉盤、降速、降寬、SMART）
    end
    C->>A: 規格判比（spec_compare 回呼）
    C->>C: 存 PNG、CSV、info.json，summary.csv 加一列
    C-->>G: captured 事件，更新右欄
  end
```

## 儀器與通道

| 角色 | 機型 | 硬體通道（寫入示波器的對應不變） |
|---|---|---|
| MASTER | WaveRunner 8208HD | C1–C8 = CORE、DDRVPP、GPIO、DDRIO、PHYIO、NFIO、NFCORE、RSTn |
| SLAVE | HDO6104B | C1 VIN、C2 VBUS、C3 BUSPG、C4 IBUS（電流，單位 A） |

列表列序（時序表／圖／時序 CSV、⑨ 規格表、合一張圖例、`summary.csv` 欄位、P 量測列表）是 **輔機訊號在前**：VIN、VBUS、IBUS、BUSPG，再主機 CORE…RSTn。時序「順序」欄仍依上／下電發生時間編號（相對參考 rail，預設 VIN）。示波器端 P 編號不變（8208HD P1–P12、6104B P1–P8；其餘 P 在 PC 計算）。

主觸發預設 **C8 RSTn、準位 0.9 V**（50% × 1.8 V）；斜率 Rising／Falling／Either。換 ARB 範本時斜率會跟著改（Ramp = Rising，Brownout／ON-OFF-ON = Falling），仍可手動改。輔機由主 Aux Out（Trigger Out）經 BNC 接到 EXT（EX10、0.5 V、Rising），連線後背景自動設定。

## 主要功能

**① 儀器連線** — 單列狀態條（色點 ＋ 8208HD／6104B／N6705；啟用 NVMe 時加 Linux 主機）。開程式自動連線；VISA 位址收在 ⚙。對時與 Auto scale 在背景做，只寫紀錄；失敗或斷線才顯示紅字。

**② 觸發** — 來源／準位／斜率／模式、T/div、Delay。主從同步固定寫入，UI 不另顯示，失敗才提示。

**③ 通道 ＋ bus name** — 寫入示波器 Alias／Label（ASCII）。

**④ P1–P24** — 每列標「示波器」或「PC 計算」。超過該台 P／數學通道上限，或型號不支援的參數，不送示波器，改用同一筆波形在 PC 算，寫入前會提醒。

| | WaveRunner 8208HD | HDO6104B |
|---|---|---|
| 示波器量測 P | P1–P12 | P1–P8 |
| 數學通道（V×I 用 Product） | F1–F12 | F1–F8 |
| 參數（兩台 datasheet 都有） | Max、Min、Mean、PkPk、Rise、Fall、Width、Frequency、Delay、Δ Time@level | 同左 |
| 實機確認（Autotest_tool） | Rise、Fall、Max、Min、Mean、PkPk、Delay | 尚無紀錄 |

**⑤ 存檔** — 預設 `桌面\scope waveform\<前綴>_<日期時間>\`。可存上下接合 PNG、兩台原始實圖、.trc／CSV／NPZ、P 量測 CSV、時序 CSV＋PNG、`info.json`。格線區先自動偵測，偵測不到改用 `composite.GRID_FRAC`（實機 MAUI 畫面位置待確認）。

**⑥ 連續擷取** — 觸發次數 N（0 = 直到 ■ 停止）、等觸發逾時。每次一個序號子資料夾，外加跨次數的 `summary.csv`。流程：輔先 arm → 主再 arm → 等主觸發 → 等輔跟隨（逾時仍存主的，並記錄提醒檢查 BNC）。

**⑦ 上／下電時序 ＋ slew rate（PC 計算）** — 用存下來的波形（共同時間軸，t = 0 = 主觸發）。可自動判斷上電或下電。電壓轨報 10↔90% 時間與 slew（V/ms）；RSTn／BUSPG 用邏輯門檻（預設 0.7 × 標稱）；IBUS 報峰值與 A/ms。可選每條 rail 的上／下電延遲上下限 → PASS／FAIL。ARB 每次擷取也走同一套時序（含 slew 與對參考的 Δt）。

**USB 自動重連（`link.py`）** — VISA 錯誤或逾時標成斷線並背景重試（退避 1–30 s）；重連後先重做背景設定。閒置每 3 s 心跳。連續擷取中斷線會暫停，重連後重做該序號。示範可用 `--unplug 6104B:4@3` 或 ⚙ 裡的「模擬拔 USB」。

**⑧ N6705 ARB（Test ID 3／5／10／11／12）** — 五個 Test ID 按鈕，一次只套一個通道（預設 CH3 VIN；選 U.2 時標稱 12 V，選 M.2 時 3.3 V）。每個 case 一次 ARB＝一次擷取，「⇄逐 case」欄位用 / 分隔：

| Test ID | 每個 case 的波形 | 預設 case | 下載成 | 觸發斜率 |
|---|---|---|---|---|
| 3 Voltage ramp | 0 V ↔ VIN，Ramp up／down 各一次，結束停在最後電壓 | t1 = 官方 13 個（1.65 ms–5 s）→ 26 case | RAMP | Either |
| 5 Reset IC | Falling 階梯 VIN → 結束 V、Rising 階梯 0 → 結束 V | 12 → 4 V／0 → 9 V，0.5 V、20 ms／階（M.2：3.3 → 2.3 V／0 → 3.3 V，0.1 V） | Staircase | Either |
| 10 Voltage margin | VIN 設到準位並停留 | 80–120 % 九個（12 V 用表列 9.6–14.4 V），3 s | User Defined | Falling |
| 11 Instant ON/OFF | 0 V → VIN 維持 t → 0 V 2 s → VIN | 表上 case 1–6（7–10 需 DUT UART → N/A） | User Defined | Falling |
| 12 Brownout | VIN → 6 V（50 %）維持 3 ms／3 s → VIN，含 cycle | Pattern 1–4，cycle 10 | User Defined | Falling |

流程：兩台 arm → 下載這個 case 的 ARB → `OUTP ON` → `INIT:TRAN`（只對選中通道）→ `*TRG` → 等主觸發（逾時 = ARB 長度 + 1 s）。**沒觸發**（例如 Test ID 10 準位、6 V brownout 沒 reset）→ 勾「沒觸發也存波形」（預設）時主送 `FRTR` 強制擷取，照常存檔與分析，`summary.csv`「觸發方式」= 未觸發 → 強制擷取，存完兩台 Auto scale；強制擷取存的是當下畫面那一段，時基要涵蓋 ARB 事件。每個 case 一列寫進 `TestID_結果.csv`。■ 停止、錯誤或關視窗會 `ABOR:TRAN` 並可視需要 `OUTP OFF`。N6705 同樣走自動連線與重連；連線後只做 `*CLS` 與對時，**不動輸出**。

示範模式裡，模擬 N6705 的 VIN 會帶動模擬 DUT（VIN ≥ 9.6 V 依序上電、< 9.0 V 依序下電），主觸發看 C8 RSTn；Test ID 10 的準位在模擬中不會 reset → 全部強制擷取。實機 reset IC 行為需另確認。

**Linux NVMe rescan（選用，預設關閉）** — 在 ⑧ 勾選後才展開。啟用後 ① 連線列顯示 Linux 主機（綠／灰／紅點，背景探詢與重連），① 下方一行碟機摘要，完整表在可收合的認碟卡。實機 SSH 需要另行安裝 `paramiko`（不在 `requirements.txt`，exe 也未打包）。示範模式用模擬資料。`--nvme` 可在示範裡立刻啟用。

**上電後自動 rescan 認盤（選用，預設關閉）** — 在 Linux NVMe 區塊勾「上電後自動 rescan 認盤」（Linux 主機沒填就不能勾）。每次**上電事件**後在**背景執行緒**做：等 settle（預設 3 s）→ PCIe rescan（沿用 `nvmehost`：`echo 1 > /sys/bus/pci/rescan`）→ 每秒輪詢 `/dev/nvme*`（逾時預設 15 s；沒認到就再 rescan，重試預設 2 次）→ 收型號／序號／韌體／容量／PCIe 速度與寬度（`nvme list`／sysfs `current_link_*`／`lspci` LnkSta），有 nvme-cli 再讀 `nvme smart-log` 的 `critical_warning`。

| 觸發時機 | 何時開始 |
|---|---|
| 上電擷取（方向判定為上電） | 主觸發後 settle |
| ARB（Test ID 3／5／10／11／12） | 這個 case 的 ARB 跑完後 settle（含沒觸發、強制擷取的那一次） |

判定：**OK**（認到、link 正常）／**掉盤**（沒認到，或比基準少顆）／**降速**、**降寬**、**降速降寬**（低於預期值）／**SMART 警告**（`critical_warning` ≠ 0）／**連線失敗**（SSH 問題，不算掉盤）。預期 link 可填 `Gen4 x4` 之類；空白 = 以**第一次 OK** 為基準，之後比基準低才算。結果會顯示在 ① 下方一行碟機摘要（綠 OK／黃 降速降寬 SMART／紅 掉盤）、認碟表、存檔清單，並寫進 `summary.csv`（`NVMe 數`、`NVMe 判定`、`NVMe 速度`、`NVMe 寬度`、`NVMe SMART`、`NVMe 嘗試`、`NVMe 說明`、`NVMe 觸發`，加上裝置／型號／序號／容量／韌體／BDF／Link）、`info.json` 與該次資料夾旁的 `nvme_check.log`。

選項：**掉盤時停止連續擷取**（保留該次波形與檔案；N6705 只 `ABOR:TRAN`、**不關輸出**，現場留給你）。**rescan 前先 remove 舊裝置**（預設關，較抓得到「重新上電後沒回來」的碟，但會把該 NVMe 從 Linux 卸除，**系統碟勿用**）。沒勾自動 rescan 時，擷取不會再自動 rescan（只剩 ↻ 手動）。示範可用 `--nvme-auto`、`--nvme-fail-rate 0.2`（機率出現掉盤／晚到／降速／降寬／SMART）或 `--nvme-sim-seq ok,drop,down_speed` 指定情境。
**⑩ 突波／雜訊量測（PC 計算，不佔示波器 P 欄位）** — 擷取（含 ARB）後，每條**電源 rail** 用存下來的波形算：

| 項目 | 定義 |
|---|---|
| 穩態 Vss | 穩態窗口內的**中位數**（不被 ripple、單點雜訊帶偏） |
| 過衝 | 最後一次到達穩態之後，最高點 − Vss（V 與佔 Vss 的 %） |
| 欠衝 | 最後一次到達穩態之後，Vss − 最低點（V、%）；ARB ON-OFF-ON 先掉到 0 V 的設計動作不算欠衝 |
| 漣波／雜訊 Vpp | 穩態窗口內**去掉線性漂移**後的 max − min（V、%），另有 RMS 雜訊 |
| 頻寬限制（選用） | 數位低通（零相位移動平均，−3 dB ≈ 0.443／(N·dt)）：關閉／20／100／200 MHz，對 Vss、過衝／欠衝、漣波一起生效 |

穩態窗口的找法：取波形後段中位數，容許帶 = max(1 %·V、3.5σ)（可調），窗口 = 最後一次跑出容許帶之後再多等「穩態等待」（預設 0.5 ms）；後段不是穩態（下電、結尾 0 V）改用前段；兩段都離標稱超過 30 % 或窗口太短 → 標「無穩態：原因」，不判。RSTn／BUSPG 不量；IBUS（電流）只記錄（過衝欄 = 峰值 − 穩態 A），不判 PASS／FAIL。受限於示波器取樣點數，高頻漣波（例如開關頻率 MHz 級）的 Vpp 會偏低，要精準量漣波請縮短時基或用示波器端量測。

**限值與判定** — 每條 rail 三個限值（過衝、欠衝、漣波 Vpp，皆佔 Vss；漣波另可填 mV），任一項超過 → FAIL。來源優先順序：**使用者**（⑩ 每條 rail 欄位，或改過的全域值）＞ **設計表 JSON** 選填欄位（`ovs_pct`／`uns_pct`／`ripple_pct`／`ripple_mv`，目前隨附兩份設計表都沒有）＞ **預設**。

| 預設限值（**預設／待確認**，不是正式規格） | 值 |
|---|---|
| 過衝 | ≤ 5 % Vss |
| 欠衝 | ≤ 5 % Vss |
| 漣波 Vpp | ≤ 2 % Vss |

預設限值得到的 PASS／FAIL **預設不計入 ⑨ 規格總判定**（⑩ 勾選才計；使用者或設計表的限值一律計入）；沒有限值的項目標 **待填**。結果顯示在三處：⑨ 判比表的「突波／雜訊」區段、右欄「突波／雜訊量測結果」（表格 ＋ 最差 rail 波形，點列可看該 rail；淡藍 = 穩態窗口、▲ 過衝、▼ 欠衝、★ 最差）、以及每次擷取的 `突波雜訊.csv`／`突波雜訊.png` 和 `summary.csv`（每條 rail 的過衝 %、欠衝 %、漣波 Vpp ＋ 一欄「突波雜訊判定」）。列序同全工具：VIN、VBUS、IBUS，再 CORE…。

示範模式的模擬波形帶 ripple、雜訊與負載暫態，讓這個功能看得到東西：DDRVPP 過衝約 7 %（FAIL）、NFIO 漣波約 2.9 %（FAIL）、其餘 PASS；示範擷取時 NFCORE 因示範 NFCORE 標稱（0.9 V）與 U.2 設計表（2.5 V）不一致而標「無穩態：標稱差太多」。

**DUT 規格（最上方固定列）＋ ⑨ 設計規格判比** — U.2／U.3（VIN 12 V）或 M.2（VIN 3.3 V）與電源設計表下拉、總判定，放在 ① 之上、不收合。⑨ 是可收合的實測 vs 設計範圍表。跟隨 Autotest_tool（`u2core.dutspec`／`powerprofile`／`designspec.compare`）；沒有 `U2_TOOL_DIR` 時改用隨附副本 `scope_wave_saver/specs/dut_power/`。設計值標明「非正式規格」。公開輸入另列、不與設計表混寫：U.2 12V ±8%（11.04–12.96 V；設計表 VIN 為 11.4–13.2）、M.2 3.3V ±5%（3.135–3.465 V）。缺 min–max 的軌標 **待填**，不臆造（見下方待辦）。

**版面** — 視窗針對 1920×1080，預設約 **1920×1040**（留工作列）；程式會在 Windows 上試 `state("zoomed")` 最大化（尚未在實機 Windows 確認）。①–⑩ 與右欄各區可收合、拖標題改順序、拉分隔條、⧉ 拆成獨立視窗；狀態存 `%APPDATA%\scope_wave_saver\ui_layout.json`（Linux：`~/.config/scope_wave_saver/ui_layout.json`）。工具列：▶ 擷取＋存檔、■ 停止、⚡ ARB＋擷取、📷 存上下實圖、⤓ 讀回／⤒ 寫入儀器設定（11-29 拿掉沒接功能的按鈕與「紀錄」面板）。

突波／雜訊畫面：`ui_noise_main.png`（⑩ 設定 ＋ 結果表／最差 rail 波形）、`ui_noise_spec.png`（⑨ 的突波／雜訊區段）、`ui_noise_arb.png`（ARB 擷取後）、`noise_capture_突波雜訊.png`（每次擷取存的圖）。

更多畫面說明見 `screenshots/`（例如 `ui_arb_RAMP.png`、`ui_folded.png`、`ui_spec_U2.png`、`ui_nvme_line.png`、`ui_nvme_auto_settings.png`、`ui_nvme_auto_drop_stop.png`）。

## 執行（Windows）

需要：Python 3.10–3.13（64 位元）、NI-VISA 或 Keysight IO Libraries，以及 Autotest_tool 的 `u2core`（版型與元件共用，不放在本 repo）。套件見 `requirements.txt`：numpy、matplotlib、pillow、pyvisa、pyvisa-py。示範模式在 Linux 也可以跑（不需 VISA）；實機 USB 與打包以 Windows 為主。

**最簡單：雙擊 `run.bat`**（第一次會建 `.venv` 並裝套件）。Autotest_tool 路徑會**自動尋找**：`U2_TOOL_DIR` → 本工具同層 `Autotest_tool`（例：`C:\SSD_Tool\Autotest_tool`）→ 同層 `Autotest_tool-main` → `C:\SSD_Tool\Autotest_tool` → `D:\0.Project\Github_project\Autotest_tool`。兩個資料夾放同一層就不用設定；放別處才需 `set U2_TOOL_DIR=...`。

```bat
git clone https://github.com/Jacky56-wei/Dual-Scope-with-Power-Supply-Remote.git
cd Dual-Scope-with-Power-Supply-Remote
py -3 -m pip install -r requirements.txt
REM Autotest_tool 放同層會自動找到；不在同層才需要：set U2_TOOL_DIR=D:\你的路徑\Autotest_tool
py -3 -m scope_wave_saver.gui
REM 上面就是接實機（預設）；示範模式（模擬示波器）：py -3 -m scope_wave_saver.gui --demo
REM 或：run.bat --demo
```

實機 Linux NVMe 另需：`py -3 -m pip install paramiko`。

### 指令列參數

| 參數 | 說明 |
|---|---|
| `--demo` | 示範模式（模擬示波器＋模擬 N6705，不碰實機）。**預設是接實機**（USB VISA）；舊參數 `--real` 照樣接受 |
| `--view stack\|merge\|seq` | 開在上下實圖／合一張／上／下電時序（預設 `stack`） |
| `--capture N` | 啟動後自動擷取 N 次（0 = 直到停止） |
| `--arb N` | 啟動後自動 ⚡ ARB＋擷取，循環 N 次 |
| `--arb-tpl SV3\|SV5\|SV10\|SV11\|SV12` | 示範／測試：選 Test ID（舊範本 `RAMP／BROWNOUT／ONOFFON` 仍可用） |
| `--arb-ch 1\|2\|3\|4` | ARB 輸出通道（預設 3） |
| `--form U2\|M2` | DUT 規格 |
| `--profile <名稱>` | 電源設計表名稱 |
| `--nvme` | 啟用 Linux NVMe rescan（示範為模擬資料） |
| `--nvme-auto` | 同上，並勾「上電後自動 rescan 認盤」 |
| `--nvme-fail-rate 0.2` | 示範：自動 rescan 出狀況的機率 0–1 |
| `--nvme-sim-seq ok,drop,…` | 示範：依序循環情境 `ok／drop／late／down_speed／down_width／smart` |
| `--nvme-stop-on-drop` | 勾「掉盤時停止連續擷取」 |
| `--sim-window T0,T1` | 示範／截圖：模擬波形時間窗（ms），例如 `--sim-window=-8,10`（預設 −2,8） |
| `--spec-scroll 0..1` | 截圖用：⑨ 右欄判比表捲到的位置（1 = 最底，看突波／雜訊區段） |
| `--unplug 6104B:4@3` | 示範：模擬拔 USB |
| `--folder <資料夾>` | 存檔位置 |
| `--save-to <資料夾>` | 測試：把目前畫面存到此資料夾 |
| `--layout <檔或 - >` | 版面 json；`-` = 不讀不寫 |

重產示意圖：`py -3 -m scope_wave_saver.demo_screens`。

## 測試

```bat
py -3 -m unittest discover -s tests
```

目前 82 項（含 `test_lightbar.py`：N6705 各通道輸出狀態、觸發燈條流動時機；`test_vdiv_rw.py`：V/div、Offset 讀回／寫入、Auto scale 結果讀回；`test_testid_arb.py`：Test ID 3／5／10／11／12 case 數與波形同 `u2core.vinsv`、沒觸發強制擷取＋Auto scale、Test ID 11 case 7–10 N/A；`test_tkfit.py`：表格欄寬自動依內容、說明文字跟框寬換行、圖表底／頂留固定像素），涵蓋規格判比、版面遷移、NVMe 示範連線列、輔機訊號列序（VIN、VBUS、IBUS、BUSPG 在前），自動認盤的判定邏輯（OK／掉盤／降速／降寬／SMART、基準與預期值、輪詢與重試、SSH 失敗、示範情境、一行摘要、remove／smart 指令），以及突波／雜訊的量測數學（Vss、過衝／欠衝、漣波 Vpp／RMS、頻寬限制、前／後段窗口、無穩態原因）、限值優先順序與判定、設計表選填欄位、⑨ 整合與 CSV 欄位。

## 打包成 exe（Windows）

**雙擊 `build.bat`** → `dist\ScopeWaveSaver\ScopeWaveSaver.exe`（目標電腦不需 Python，但仍需 NI-VISA／Keysight IO）。

```bat
REM Autotest_tool 放同層會自動找到；不在同層才需要：set U2_TOOL_DIR=D:\你的路徑\Autotest_tool
py -3 -m pip install -r requirements.txt pyinstaller
py -3 -m PyInstaller --noconfirm --clean ScopeWaveSaver.spec
```

`ScopeWaveSaver.spec` 入口為 `run_gui.py`；打包時從 `U2_TOOL_DIR` 收進用到的 `u2core` 與 `scope_wave_saver\assets`。PySide6、scipy、**paramiko** 等排除在外（exe 內的 NVMe 實機 SSH 不可用，除非另行調整 spec）。`dist\`、`build\`、`.venv\` 不進 git。

## 目錄清單

```
.
├── README.md                          本說明（架構、目錄、待辦與操作）
├── README_zh-TW.md                    指向 README.md
├── .gitignore                         忽略 dist／build／.venv／__pycache__ 等
├── requirements.txt                   執行依賴（不含選用的 paramiko）
├── run.bat                            Windows 啟動（預設接實機；可附加 --demo 等參數）
├── build.bat                          Windows 以 ScopeWaveSaver.spec 打包 exe
├── run_gui.py                         PyInstaller／直接執行的入口
├── ScopeWaveSaver.spec                PyInstaller 設定（一併打包 u2core）
├── scope_wave_saver/                  主套件
│   ├── __init__.py                    套件版本
│   ├── __main__.py                    python -m scope_wave_saver → gui
│   ├── gui.py                         主視窗、工具列、①–⑩、指令列
│   ├── foldui.py                      子視窗收合／拖移／分隔條／ui_layout.json
│   ├── tkfit.py                       文字不被截斷：FitTree 自動欄寬＋水平捲軸、說明 Label 跟框寬換行、圖表留邊
│   ├── capture.py                     連續擷取與 ARB＋擷取流程、沒觸發強制擷取＋Auto scale、存檔、summary.csv、TestID_結果.csv
│   ├── lecroy.py                      LeCroy VISA 與示範 SimScope
│   ├── link.py                        每台儀器一把鎖、心跳、USB 自動重連
│   ├── n6705.py                       N6705 ARB 下載／啟動／安全中止與 SimN6705
│   ├── arbtpl.py                      Test ID 3／5／10／11／12 ARB（u2core.vinsv）＋舊的三種參數式範本
│   ├── settings.py                    讀回／寫入觸發、時基、通道（含 V/div、Offset）、P、主從同步；read_vdiv／write_vdiv
│   ├── busname.py                     通道 Alias／Label
│   ├── rails.py                       通道名、標稱、SIGNAL_ORDER 列序
│   ├── sequencing.py                  上／下電時序、slew、Δt、PASS／FAIL
│   ├── pmeas.py                       P1–P24 示波器與 PC 計算
│   ├── speccmp.py                     U.2／M.2 設計規格判比
│   ├── noise.py                       突波／雜訊：過衝、欠衝、漣波 Vpp／RMS、限值判定、CSV／PNG
│   ├── composite.py                   兩台 SCREEN_DUMP 上下無縫接合
│   ├── nvmehost.py                    選用 Linux SSH NVMe rescan、認碟、SMART 讀取
│   ├── nvmecheck.py                   上電後自動 rescan：判定（OK／掉盤／降速／降寬）、重試、背景執行
│   ├── demo_screens.py                示範用示波器示意圖
│   ├── assets/                        示範 PLACEHOLDER 實圖
│   │   ├── placeholder_8208HD.png
│   │   └── placeholder_6104B.png
│   └── specs/                         隨附設計表（與 Autotest origin/main 同檔）
│       ├── README.md                  來源與「待填」原則
│       ├── public_input.json          公開輸入預設（與設計表分開）
│       ├── timing_ref.json            soft-start／RSTn typ（只記錄）
│       └── dut_power/
│           ├── U2_12V_PowerIC_DesignSpec.json
│           └── M2_3V3_PowerIC_DesignSpec.json
├── tests/
│   ├── test_speccmp.py                規格判比、版面遷移、NVMe 示範列
│   ├── test_slave_first.py            輔機訊號列序
│   ├── test_noise.py                  突波／雜訊量測數學、限值、判定、⑨ 整合
│   ├── test_nvmecheck.py              自動認盤判定、輪詢／重試、示範情境
│   ├── test_testid_arb.py             Test ID 3／5／10／11／12 波形、沒觸發強制擷取＋Auto scale、TestID_結果.csv
│   ├── test_vdiv_rw.py                V/div、Offset 讀回／寫入（settings.read_vdiv／write_vdiv）
│   └── test_lightbar.py               N6705 輸出狀態（output_states）、觸發燈條流動時機
├── docs/                              文件
│   ├── 操作手冊.md                    圖文版操作手冊（繁體中文，給測試人員）
│   ├── 操作手冊.pdf                   同上的 PDF（含圖與中文字型）
│   ├── img/                           手冊用圖（28 張：編號標註的示範模式截圖、接線圖）
│   ├── make_images.py                 用示範模式在 xvfb 重產截圖並標註（Pillow）
│   ├── _geom.py                       截圖時順便倒出元件座標，供標註對位
│   └── build_pdf.py                   Markdown → HTML → Chrome 無頭列印成 PDF（mermaid 先轉 PNG）
├── samples/                           示範模式範例輸出
│   ├── 畫面_上下.png、主_8208HD_實圖.png、輔_6104B_實圖.png
│   ├── 連續擷取_示範/                  上電＋下電各一次及 summary.csv
│   ├── ARB_Brownout_示範/             含未觸發的淺 brownout 列
│   └── ARB_ON-OFF-ON_示範/
└── screenshots/                       示範模式 UI 截圖（26 張；ui_arb_testid.png = ⑧ Test ID 畫面）
```

擷取過程紀錄另外寫到 `桌面\scope waveform\scope_wave_saver.log`。

## 待辦事項

- [x] **文字顯示檢查（2026-11-28）**：1920×1080 示範模式逐一展開每張卡片稽核。修正：所有結果表（規格判比、時序、突波／雜訊、P 量測、NVMe、左側規格表）欄寬依內容自動調、不再把字切掉，表比框寬時用水平捲軸；寫死 `wraplength` 的說明改跟框寬換行（原本 780／900 px，框較窄就被切）；實圖標題列先排按鈕，原本「⤢ 放大」被擠成一半、「📷 存這張」與 SCREEN_DUMP 時間被擠出畫面；時序／合一張／突波／ARB 圖表的 x 軸標籤在畫布變矮時不再被切。實機 Windows（微軟正黑體）字寬與 Linux（Noto Sans CJK）略不同，要在實機看一次。
- [x] **操作手冊接手（2026-11-29）**：合併 main、移除誤提交的示範擷取結果（`C:\Users\Jacky\Desktop\scope waveform/`，170 個檔）並由 `.gitignore` 擋掉；修 11-28 文字換行造成「合一張」卡片一直重排（示範模式卡住）；`docs/make_images.py` 改一次一個截圖（4 個同時跑時左側卡片標題來不及畫）、`all` 會一併裁切標註、截圖前把滑鼠移開（提示框不再擋圖）；28 張截圖與 PDF（40 頁）用目前畫面重產。
- [ ] **實機驗證**（預設已接實機，2026-12-02）。示範模式已跑過連線 → 背景設定 → arm → ARB → 觸發 → 讀／存 → 時序 → 斷線重連；實機 USB VISA 流程尚未測過。
- [x] **工具列三個保留按鈕**（2026-11-29）：「⟳ 實圖即時更新」「結果資料夾」「匯出 CSV／報告」沒接功能，連同右欄「紀錄」面板一起拿掉（使用者：「沒必要 UI 呈現都可以刪除」）。操作手冊 Q14 已改。
- [ ] **操作手冊截圖來自示範模式**：實機畫面（真實 SCREEN_DUMP、示波器 P 值欄）接上儀器後要再補拍；畫面改版後用 `docs/make_images.py` 重產。
- [ ] **Windows 最大化**：程式在 1920×1080 會設約 1920×1040 並呼叫 `state("zoomed")`，尚未在實機 Windows 確認。
- [ ] **實機 SSH／Linux NVMe rescan**：連線列狀態、一行碟機資訊、認碟表、擷取後更新；目前只有示範模擬資料。
- [ ] **實機驗證自動 rescan 認盤**（尚未對真實 Linux 主機跑過）：sudo 免密碼（`sudo -n tee /sys/bus/pci/rescan`）、`nvme list`／`smart-log` 輸出格式、sysfs `current_link_*` 與 `lspci` 的 link 字串、settle／逾時預設值是否夠長、「先 remove 再 rescan」在實機的行為、掉盤時是否真的認不到（而不是殘留舊節點）。
- [ ] **讀回／寫入儀器設定**（`settings.py` 註明為草稿，尚未實機測試）。
- [ ] **實機 SCREEN_DUMP 格線區**：`composite.GRID_FRAC` 尚未對實機 MAUI 畫面確認（自動偵測優先）。
- [ ] **6104B P 量測實機讀回比對**：8208HD 在 Autotest_tool 已確認 Rise／Fall／Max／Min／Mean／PkPk／Delay；6104B 尚無紀錄；其餘參數依手冊，寫入後需讀回比對。
- [ ] **規格欄位待填**（有值才判比，不臆造）：
  - U.2 設計表無 min–max：PHYIO、VBUS、BUSPG、RSTn
  - M.2 設計表無 min–max：VBUS、BUSPG、RSTn（PHYIO 在 M.2 表已有範圍）
  - U.2／M.2：**IBUS max**（設計表與 `timing_ref.json` 皆為空；Autotest 僅有 MP5519 預充 150 mA 註記）
  - U.2 公開輸入：**3.3Vaux** 上下限
  - **slew／Δt 正式上下限**（⑦ 由使用者自填；設計參考只記錄 soft-start／RSTn typ，不計入總判定）
- [ ] **突波／雜訊預設限值待確認**：目前用「過衝 ≤ 5 %、欠衝 ≤ 5 %、漣波 Vpp ≤ 2 %」（佔 Vss）的工程預設，**不是正式規格**；請依實際規格改 ⑩，或在設計表 JSON 加 `ovs_pct`／`uns_pct`／`ripple_pct`／`ripple_mv`。確認前預設限值的判定不計入 ⑨ 總判定。
- [ ] **突波／雜訊實機驗證**：目前只用示範波形驗證。實機要確認取樣點數／時基夠不夠（高頻漣波會偏低）、示波器頻寬限制設定與 ⑩ 數位低通是否一致、探棒（彈簧接地）量到的雜訊，以及穩態窗口（等待時間、容許帶）在真實上電波形上抓得對。
- [ ] **Test ID 3／5／10／11／12 實機驗證**（只在示範模式跑過）：N6705 下載 RAMP／STA／User Defined 的實際波形、Test ID 11 前段 0 V 與 2 s OFF、Test ID 12 cycle 點數；兩台示波器 `FRTR` 強制擷取（輔是否會跟、要不要另外送）、強制擷取後 Auto scale 的 V/div（現在可用 ③「⤓ 讀回 V/div」看、「⤒ 寫入 V/div」改）；時基要涵蓋 ARB 事件（Test ID 3 最長 5 s ramp、Test ID 12 3 s hold）。
- [ ] **Test ID 11 case 7–10**：需要 DUT UART 下「CAP test」（127 s 級），本工具沒有 DUT UART，結果表列 N/A；要做就加 UART 連線，或改在 All in Test tool 跑。
- [ ] **Test ID 5 階梯門檻（RSTn 門檻由使用者人工確認，2026-11-29）**：U.2 預設照 `resetprofile.PARAMS["U2"]`（Falling 12 → 4 V、Rising 0 → 9 V、0.5 V／階、20 ms／階：每階停留是工具預設，非規範值），實機要確認 RSTn H→L／L→H 有越過、每階時間夠 reset IC 反應。

## 參考（Autotest_tool／All in Test tool）

| 功能 | 參考模組 |
|---|---|
| 實圖 | `u2core/scope8208.py`：`HARDCOPY_SETUP` → `SCREEN_DUMP` |
| 波形 | `u2tools/timing/scope_hdo.py`：`Cn:WAVEFORM? ALL`、WAVEDESC |
| bus name | `u2core/scopesync.py`：Alias／LabelsText |
| P1–P24 | `u2core/pmtable.py` |
| Auto scale | `u2core/scopescale.py` |
| 主從觸發 | `u2core/scope2.py`：`AUXILIARY_OUTPUT TRIGGER_OUT`、SLAVE `TRIG_SELECT EDGE,SR,EX10` |
| 觸發／Either | `u2core/trigpanel.py` |
| 對時 | `u2core/timesync.py`／`scopeext.py` |
| 自動連線 | `u2core/autoconn.py`；位址 `u2core/instruments.py` KNOWN_ADDR |
| ARB／電源設計表 | `u2core.arbmodule`、`u2core.powerprofile`、`u2core.dutspec`、`u2core.designspec` |

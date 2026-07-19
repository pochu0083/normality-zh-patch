# Normality（1996）繁體中文化補丁

把你自己的 GOG 版《Normality》就地轉換成繁體中文版：全文翻譯（5,200+ 條字串）、
16×16 細明體點陣中文字型、選單中文化、開場旁白中文字幕（引擎原生繪製）。

**本補丁不包含任何原始遊戲檔案，也完全不修改影片。** 所有輸出（中文字串表、字型）都在
你的電腦上，用「你已擁有的遊戲檔案 + 本補丁的翻譯資料」即時重建，事前事後皆以 SHA-256
驗證，並自動保留 `.zhbak` 備份，隨時可還原原版。

> **關於開場字幕**：遊戲引擎其實內建了一套影片字幕系統（原版為無音效卡玩家設計、
> 出廠即被停用，連字幕時間軸都還在執行檔裡）。本補丁把它重新啟用並接上中文翻譯，
> 三段開場旁白（INTRO1/2/3）即時繪製中文字幕——不重新編碼影片、不動 `NORMAL.GOG`。
> 兩張無旁白的過場標題卡（「ONE DAY...」與片尾標題）維持原版英文畫面。

## 需求

- **GOG 版 Normality**，檔案未經修改（補丁會驗證，不符會安全中止）
- Windows 10/11（打包版 EXE），或任何有 Python 3.9+ 的系統（原始碼版，純標準函式庫）
- 執行只需數秒，改動的檔案不到 2MB

## 使用方式

### 打包版（推薦）

到本專案的 [Releases](../../releases) 頁面下載 `NormalityZH.exe`，放進遊戲資料夾
（`Normality\` 那層或其上層皆可）雙擊執行即可，不需另裝 Python。

### 原始碼版

```
python patch_normality.py <遊戲根目錄>
```

（不需要 pip 安裝任何套件。）完成後用 GOG 內建的 DOSBox 正常啟動即可。想切回英文：
把 `Normality\CONFIG.INI` 的 `Language=Chinese` 改回 `Language=English`
（中英可共存，隨時互切）。

### 還原原版

把所有 `.zhbak` 檔改回原檔名即可（影片與 `NORMAL.GOG` 從未被修改）。

## 自行打包 EXE

```
pip install pyinstaller
pyinstaller --onefile --name NormalityZH ^
    --add-data "data;data" --add-data "engine;engine" ^
    patch_normality.py
```

成品在 `dist\` 下。

## 專案內容

| 路徑 | 內容 |
|---|---|
| `patch_normality.py` | 補丁主程式（驗證 → 備份 → 修補 → 重建 → 驗證） |
| `engine/` | MGL 字型解壓、LANG.DAT 字串表重建（本專案自製，純 Python） |
| `data/` | 翻譯字串（Big5）、中文字型點陣、EXE 程式碼差分、檔案雜湊 |
| `tools/make_patch_data.py` | 從開發環境重新產生 `data/`（一般使用者不需要） |
| `tools/check_patch_data.py` | 檢查 `data/` 是否與目前的建置同步（發布前執行；一般使用者不需要） |
| `TECH_NOTES.md` | 逆向工程與翻譯過程的技術筆記（設計決策、引擎知識、已知限制） |

## 已知限制（詳見 TECH_NOTES.md）

- 只支援 GOG 版（其他版本的檔案雜湊不同；歡迎回報）
- 建議使用預設的高解析度（SVGA）模式
- 兩張無旁白的過場標題卡（「ONE DAY...」與片尾標題）維持英文
  （引擎的原生字幕在這兩段特殊編碼的影片上無法顯示；完整的影片燒錄版本
  保留在本專案的 `burn-in` 分支）

## 致謝與版權

翻譯、字型點陣、注入程式碼與工具鏈為本專案成果。《Normality》遊戲本體版權屬
Gremlin Interactive／現行權利人所有；請使用自己合法購買的遊戲拷貝。

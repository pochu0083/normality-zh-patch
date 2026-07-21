# Normality（1996）繁體中文化補丁

> **這是 `burn-in`（影片燒錄）分支**：五段開場影片全數內嵌中文字幕，但需要重新編碼影片、
> 並就地修改 `NORMAL.GOG` 光碟映像（約增大 26MB），且需要 numpy + imageio-ffmpeg。
> 主線（`main`）採用不修改任何影片的引擎原生字幕方案，一般使用者請用主線版本。

把你自己的 GOG 版《Normality》就地轉換成繁體中文版：全文翻譯（5,200+ 條字串）、
16×16 細明體點陣中文字型、選單中文化、開場影片內嵌中文字幕。

**本補丁不包含任何原始遊戲檔案。** 所有輸出（中文字串表、字型、字幕影片）都在你的
電腦上，用「你已擁有的遊戲檔案 + 本補丁的翻譯資料」即時重建，事前事後皆以 SHA-256
驗證，並自動保留 `.zhbak` 備份，隨時可還原原版。

## 需求

- **GOG 版 Normality**，檔案未經修改（補丁會驗證，不符會安全中止）
- Windows 10/11（打包版 EXE），或任何有 Python 3.9+ 的系統（原始碼版）
- 遊戲資料夾約 100MB 剩餘空間（重建影片；影片字幕會就地寫進 `NORMAL.GOG`，約增大 26MB）
- 影片重新編碼約需數分鐘（一次性）

> **關於影片**：GOG 完整版把過場影片放在 `Normality\NORMAL.GOG`（遊戲當成 CD 掛載的
> ISO 映像）。補丁會直接把字幕燒進映像裡的 5 段開場影片並就地替換（附帶一個很小的
> `NORMAL.GOG.zhundo` 還原檔，不需要 430MB 完整備份）。若你的安裝是把 CD 內容展開成
> `CD\GDV\INTRO\` 資料夾，補丁也會自動偵測、改對資料夾內的影片動作。

## 使用方式

### 打包版（推薦）

到本專案的 [Releases](../../releases) 頁面下載 `NormalityZH.exe`，放進遊戲根目錄
（含 `Normality\` 與 `CD\` 的那層）雙擊執行即可（單一檔案，已內含 ffmpeg，不需另裝 Python）。

### 原始碼版

```
pip install numpy imageio-ffmpeg
python patch_normality.py <遊戲根目錄>
```

完成後用 GOG 內建的 DOSBox 正常啟動即可。想切回英文：把 `Normality\CONFIG.INI`
的 `Language=Chinese` 改回 `Language=English`（中英可共存，隨時互切）。

### 還原原版

- 一般檔案：把所有 `.zhbak` 檔改回原檔名即可。
- 影片（`NORMAL.GOG`）：**再執行一次補丁會自動先還原映像**再重做；或用 GOG 內建的
  「驗證/修復」重新下載 `NORMAL.GOG`。（還原資訊存在同資料夾的 `NORMAL.GOG.zhundo`。）

## 自行打包 EXE

```
pip install pyinstaller numpy imageio-ffmpeg
pyinstaller --onefile --name NormalityZH ^
    --add-data "data;data" --add-data "engine;engine" ^
    --collect-all imageio_ffmpeg ^
    patch_normality.py
```

`--collect-all imageio_ffmpeg` 會把 ffmpeg 執行檔一起打包進去，成品才能離線重編影片
（少了它，打包出來的 EXE 會在影片步驟找不到 ffmpeg）。成品約 50MB，在 `dist\` 下。

## 專案內容

| 路徑 | 內容 |
|---|---|
| `patch_normality.py` | 補丁主程式（驗證 → 備份 → 修補 → 重建 → 驗證） |
| `engine/` | GDV 影片編解碼、MGL 解壓、LANG.DAT 重建（本專案自製，純 Python） |
| `data/` | 翻譯字串（Big5）、中文字型點陣、字幕文字與字形遮罩、EXE 程式碼差分、檔案雜湊 |
| `tools/make_patch_data.py` | 從開發環境重新產生 `data/`（一般使用者不需要） |
| `tools/check_patch_data.py` | 檢查 `data/` 是否與目前的建置同步（發布前執行；一般使用者不需要） |
| `TECH_NOTES.md` | 逆向工程與翻譯過程的技術筆記（設計決策、引擎知識、已知限制） |

## 已知限制（詳見 TECH_NOTES.md）

- 只支援 GOG 版（其他版本的檔案雜湊不同；歡迎回報）
- 建議使用預設的高解析度（SVGA）模式
- 過場影片字幕為畫格內嵌，個別場景有輕微編碼噪點

## 致謝與版權

翻譯、字型點陣、注入程式碼與工具鏈為本專案成果。《Normality》遊戲本體版權屬
Gremlin Interactive／現行權利人所有；請使用自己合法購買的遊戲拷貝。

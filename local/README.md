# local/：選配本機匯入工具（Google Takeout 與 iPhone 加密備份）

此目錄存放「需在個人電腦端解壓或解密」的選配工具。原始匯出檔與明文 SQLite **不會進入 Git**，處理完的資料庫（`google_v2.db`、`health_v2.db`、`health_medical_v2.db` 或 `line_export.json`）再複製到 `data/processed/` 或 `data/raw/line/` 即可。

## 1. Google Takeout（`local/google_takeout/`）
設定環境變數 `PDI_TAKEOUT_DIR` 指向你的 Takeout 工作目錄後依序執行：
1. `inventory_zips.py`：列出 zip 內容與大小
2. `extract_non_video.py`：解壓縮（略過影片檔，自動處理過長檔名）
3. `batch1_extract.py`、`batch1b_uploads_apps.py`、`activity_json_extract.py`、`trips_from_timeline.py`
4. `build_google_v2.py`：彙整產出 `google_v2.db`，放到專案 `data/processed/google_v2.db` 後，可選執行 `python3 src/ingest/google_interests.py` 產生每月摘要。

## 2. iPhone 加密備份（`local/iphone_backup/`，進階選配）
若你只需匯入一般 LINE 對話，建議直接使用較簡單的 **LINE 官方 `.txt` 匯出**（放進 `data/raw/line_txt/` 即可）。
若需要從 iPhone 加密備份提取完整 LINE 歷史或 Apple Health：
- 安裝選配套件：`pip install -r requirements-optional.txt`
- 設定環境變數 `PDI_IPHONE_BACKUP_DIR` 指向你的備份工作目錄
- LINE：`line_probe.py` → `line_export.py`（產出 `line_export.json` 放到 `data/raw/line/`）
- Apple Health：`health_probe.py` → `build_health_v2.py`（可選設 `PDI_FIT_CUTOFF_DATE=YYYY-MM-DD` 截斷異常區間，產出 `health_v2.db` 與 `health_medical_v2.db`）

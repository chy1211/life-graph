# 各平台原始資料匯出指南

本指南說明如何從各聊天與生活平台取得原始資料，並放到 `life-graph` 對應的目錄中。
你不需要一次準備完所有平台——**只要先匯出任一個聊天平台（最推薦先從 LINE `.txt` 開始）**，就能跑完整套人生圖譜管線。

> **隱私提醒**：所有匯出檔都只放在你本機的 `data/raw/`（已在 `.gitignore` 中排除），請勿上傳或提交到任何公開倉庫。

---

## 1. LINE 官方文字檔（最推薦、門檻最低）

適合想快速上手、或不想解密手機備份的人。

1. 打開手機或電腦版 LINE，進入想匯入的聊天室（私訊或群組皆可）。
2. 點選右上角 **選單（≡）→ 設定 → 傳送聊天紀錄**（電腦版為右上角 `⋯` → **儲存聊天**）。
3. 存成純文字檔（`.txt`），檔名可保持預設（例如 `[LINE] 與王小明的聊天.txt`）。
4. 將所有匯出的 `.txt` 放進專案目錄的：
   ```text
   data/raw/line_txt/
   ```
5. **注意事項**：
   - 確認 `config.yaml` 中的 `owner.self_names` 包含你在 LINE 裡顯示的名稱（若曾經改過名字，把舊名稱也列進去），系統才能正確判斷哪些訊息是你自己發的。
   - 支援常見台灣／日文／英文日期標頭格式（例如 `2024/05/01（三）`、`2024.05.01 Wednesday`）。

---

## 2. Facebook Messenger 與 Instagram（Meta 官方 JSON）

Meta 兩大平台都在同一個「帳號管理中心」下載：

1. 前往 **Meta 帳號管理中心** → **你的資訊和權限** → **下載你的資訊** → **下載或移轉資訊**。
2. 勾選要匯出的 Facebook 與／或 Instagram 帳號。
3. 選擇 **部分資訊**，至少勾選 **訊息（Messages）**。
4. 關鍵設定（務必確認）：
   - **日期範圍**：選 **所有時間（All time）**。
   - **格式**：務必選 **JSON**（不要選 HTML，解析器只讀 JSON）。
   - **媒體品質**：選 **低** 即可（本系統只分析文字與時間，不依賴高畫質影片）。
5. 收到下載通知後，將壓縮檔解壓縮到：
   ```text
   data/raw/meta/<你的帳號資料夾>/
   ```
   （保留解壓後的 `your_facebook_activity/messages/inbox/` 或 `messages/inbox/` 結構即可，程式會自動遞迴掃描。）
6. **常見雷區**：
   - Facebook 匯出的 JSON 中文常呈現亂碼（Latin-1 雙重編碼），**不需要手動轉檔**，`src/utils/decoder.py` 會在匯入時自動還原成正確 UTF-8 中文。

---

## 3. Discord（`DiscordChatExporter` JSON）

Discord 官方資料包較難對應完整對話脈絡，建議使用開源工具 [DiscordChatExporter](https://github.com/Tyrrrz/DiscordChatExporter)：

1. 下載並安裝 `DiscordChatExporter`（提供圖形介面 GUI 與命令列 CLI）。
2. 匯出你要分析的私訊（DM）或群組頻道，**輸出格式選擇 `Json`**。
3. 將匯出的 `.json` 檔案放進：
   ```text
   data/raw/discord/
   ```
4. **安全提醒**：使用 `DiscordChatExporter` 時請妥善保管自己的帳號 Token，切勿把 Token 貼進設定檔、腳本或任何 AI 對話中。

---

## 4. LINE 完整歷史：iPhone 加密備份（進階選配）

如果你有大量 LINE 對話不想一個個點匯出，且使用的是 iPhone，可以從本機加密備份一次取出完整對話資料庫：

1. 用傳輸線連接 iPhone 與電腦（macOS Finder 或 Windows「Apple 裝置 / iTunes」）。
2. 勾選 **「替本機備份加密」** 並設定一組備份密碼（未加密備份無法取得完整 App 資料），執行一次完整本機備份。
3. 安裝本專案選配套件：`pip install -r requirements-optional.txt`。
4. 依照 `local/README.md` 的步驟，設定 `PDI_IPHONE_BACKUP_DIR` 後依序執行 `local/iphone_backup/line_probe.py` 與 `line_export.py`，將產出的 `line_export.json` 放到 `data/raw/line/`。

---

## 5. 選配生活資料模組（沒有也不影響主流程）

以下資料皆為選配，未匯入時 Web 介面與 MCP Server 會自動隱藏或降級，不會報錯：

- **Spotify 播放紀錄**：前往 Spotify 網頁版「帳戶 → 隱私權設定」，申請 **Extended Streaming History**（完整播放紀錄，通常需等待數天到數週）。解壓後在匯入時加上 `python3 pdi.py ingest --spotify <解壓資料夾>`。
- **Google 地圖時間軸**：在手機 Google 地圖 App 進入「設定 → 個人內容 → 匯出時間軸資料」，取得 `Timeline.json` 後放入 `data/raw/maps_timeline/`，執行 `python3 pdi.py ingest --maps`。
- **Google Takeout（搜尋／YouTube／旅行）與 Apple 健康**：請參考 `local/README.md`，使用 `local/google_takeout/` 與 `local/iphone_backup/` 內附腳本在本機轉成 `google_v2.db`、`health_v2.db`、`health_medical_v2.db` 後放到 `data/processed/`。

---

## 匯出完成後的快速確認

資料放妥後，執行以下兩條指令確認系統有成功讀到訊息與人物：

```bash
python3 pdi.py ingest
python3 pdi.py identity
```

若終端機顯示 `TOTAL messages=...` 且 `identity_v2.json` 已建立，即代表 L0 匯入成功，可以繼續執行後續萃取管線。

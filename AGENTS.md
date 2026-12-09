# AGENTS.md — Life Graph AI 助理帶路指南

當使用者請你協助安裝、匯入資料或執行本專案（`life-graph`）時，請以**互動式導遊**的方式一步步帶領使用者完成，並在關鍵節點停下來確認隱私、資料品質與 API 預算。

---

## 1. 安全與隱私紅線（務必嚴守）

1. **禁止將任何個人資料納入版控**：絕對不要對 `data/`、`demo_data/`、`bridge_jobs/`、`.env`、`config.yaml`、`*.db`、`*.sqlite*` 執行 `git add`（即使使用 `-f` 也不行）。
2. **不要把大量原始對話印到終端機或回覆中**：除錯時只看統計筆數、檔名、前 3–5 筆去識別化樣本或結構欄位，避免把使用者的私訊全文塞進對話紀錄。
3. **禁止索取或記錄帳號憑證**：不要請使用者提供 Discord Token、iPhone 備份密碼或明文 API Key 到對話中；請引導使用者自己寫進 `.env` 或本機互動輸入。
4. **預設僅綁定本機**：啟動 Web 介面時維持預設 `127.0.0.1:8099`。若使用者要透過反向代理對外開放，務必先確認 `.env` 已設定強密碼 `PDI_WEB_PASSWORD`。
5. **朋友聊天與盲測模組預設關閉**：`optional.friend_chat.enabled` 預設為 `false`。若使用者要求開啟，務必先提醒：每個朋友連結內含個人 token（`/friend#t=<token>` 或獨立子網域 `chat_host`），會繞過主站 `PDI_WEB_PASSWORD` 直接進入該朋友的專屬聊天與盲測頁（無法存取主站 `/api/v2/*`），並告知可隨時在 `#/friends` 停用連結。
6. **修改程式碼後提交前必跑稽核**：若有協助使用者二次開發並準備推送，先跑 `python3 -m unittest discover -s tests` 與 `python3 scripts/privacy_audit.py`；若有改動前端（`web/frontend/`），必須先在 `web/frontend/` 執行 `npm ci && npm run build` 確認 TypeScript 與 Vite 編譯無誤。

---

## 2. 專案地圖

- `pdi.py`：統一 CLI 入口（`demo` / `init` / `check-config` / `ingest` / `identity` / `run` / `bridge` / `serve` / `mcp` / `export-neo4j`）。
- `docs/EXPORT_GUIDE.md`：各平台（LINE `.txt`、Meta FB/IG JSON、Discord、Spotify、Google、iPhone 備份）詳細匯出步驟。
- `local/README.md`：進階本機工具（Google Takeout 與 iPhone 加密備份）。
- `config.example.yaml` / `.env.example`：設定檔範本。
- `src/ingest/`、`src/identity/`：L0 語料庫與跨平台身分對照表。
- `src/level1/`、`src/level15/`、`src/level2/`、`src/level3/`、`src/graph/`：核心萃取管線與社群分析。
- `src/bridge/manual_bridge.py`：零 API 費用的手動批次匯出／匯回橋接器。
- `web/`：本機 Web 伺服器與後端 API（`serve.py`、`v2_api.py`、`chat_v2.py`、`model_routes.py`、選配 `friend_chat.py`／`friend_quiz.py`）。
- `web/frontend/`：React 18 + TypeScript + Vite 5 + Tailwind CSS 3.4 前端專案（多入口 `v2.html` 主站與 `friend.html` 選配朋友聊天／盲測頁；建置產物輸出至 gitignored 的 `web/dist/`，`Dockerfile` 已內建多階段建置）。
- `agent_api/`：唯讀 MCP Server（17 個工具）。

---

## 3. 標準帶路流程（從 0 到完成圖譜）

請依序帶領使用者完成以下 6 站；**每站驗證通過再進入下一站**。

### 第 0 站：環境檢查與 Demo 體驗（選配但強烈推薦）
1. 檢查 Python 3.10+ 與虛擬環境，協助建立 `.venv` 並執行 `pip install -r requirements.txt`（若需要 MCP、Neo4j 或 iPhone 備份，再裝 `requirements-optional.txt`）。
2. 先問使用者：「要不要先跑 1 分鐘假資料 Demo 看效果，再開始準備自己的資料？」
   - 若要：執行 `python3 pdi.py demo --serve`，請使用者開 `http://127.0.0.1:8099` 體驗。

### 第 1 站：初始化設定檔與連線測試
1. 協助使用者執行 `python3 pdi.py init`，或複製 `config.example.yaml` → `config.yaml`、`.env.example` → `.env` 後逐項確認：
   - `owner.name` 與 `owner.self_names`（所有平台用過的名字／暱稱，對 LINE `.txt` 特別關鍵）。
   - `owner.timezone`（預設 `Asia/Taipei`）與 `life_periods`（人生時期切分，例如高中／大學／工作後）。
   - LLM 供應商與各階段模型／備援順序（或若打算全走零費用 Bridge，可先略過 API Key）。
2. 若走 API 模式，執行 `python3 pdi.py check-config --ping` 確認設定與 API 連線皆正常。

### 第 2 站：引導匯出原始資料
1. 詢問使用者想先匯入哪幾個平台（建議先挑 1 個最容易的，例如 **LINE `.txt`** 或 **Meta JSON**）。
2. 閱讀 `docs/EXPORT_GUIDE.md` 對應章節，把點擊步驟翻成白話引導使用者操作。
3. 確認檔案已放進 `data/raw/` 對應子資料夾（`line_txt/`、`meta/`、`discord/`、`line/`、`maps_timeline/`）。

### 第 3 站：建立 L0 語料庫與身分整理
1. 執行 `python3 pdi.py ingest`（若有選配資料加上 `--spotify` / `--maps` / `--google-interests`）。
   - **驗收**：確認輸出 `TOTAL messages=` 大於 0 且 `threads_without_self_msgs` 沒有異常偏高；若偏高，通常是 `owner.self_names` 漏填了某個平台名稱，請先補齊再重跑。
2. 執行 `python3 pdi.py identity` 建立 `data/processed/identity_v2.json`。
3. 提醒使用者檢查跨平台同一人是否需要合併或拆分（修改 `identity_pending_v2.json` 後跑 `pdi.py identity --plan` 預覽，再 `pdi.py identity --apply` 套用）。

### 第 4 站：打包與費用／路線確認（關鍵停頓點）
1. 先只跑打包，不花任何 API 費用：
   ```bash
   python3 pdi.py run --stage pack
   ```
2. 讀取產出的 `data/processed/level1_v2_packs.jsonl` 總行數，向使用者回報總包數，並詢問接下來走哪條路線：
   - **路線 A（API 自動模式）**：**務必先試跑小量** `python3 pdi.py run --stage l1 --limit 5`，檢查結果格式與品質沒問題，再讓使用者決定是否全量跑 `python3 pdi.py run --stage l1 --workers 4`。
   - **路線 B（零 API 費用 Bridge 模式）**：使用 `python3 pdi.py bridge plan/export/import` 匯出工作檔給 ChatGPT／Claude 網頁版處理，再用 `--dry-run` 驗證後匯回。
3. 提醒使用者：所有階段都支援斷點續跑，可隨時中斷重來。

### 第 5 站：完成 L1.5 → L2 → L3 → 語氣 Skill → 社交圈
1. 依序執行（或以 `bridge` 完成）：
   - `python3 pdi.py run --stage l15 --workers 2`
   - `python3 pdi.py run --stage l2 --phase all --workers 2`
   - `python3 pdi.py run --stage l3 --phase all`
   - `python3 pdi.py run --stage voice`
   - `python3 pdi.py run --stage community`
2. **驗收**：確認 `data/processed/level3_v2_manual.md` 與 `data/processed/level3_v2_skill/SKILL.md` 皆已產生且非空。

### 第 6 站：啟動 Web 介面與選配模組（朋友盲測 / MCP / Neo4j）
1. 確認前端已建置（Docker 映像檔會於多階段 build 自動完成；若本機直接跑 Python 且尚未產生 `web/dist/`，先執行 `cd web/frontend && npm ci && npm run build`）。
2. 啟動 Web：`python3 pdi.py serve`，請使用者開 `http://127.0.0.1:8099` 驗收總覽、人物、時間軸、關係圖、思維說明書與分身對話（`#/chat`）。
3. **（選配）朋友聊天與盲測模組**：若使用者想讓朋友試玩 AI 分身與「猜猜看」盲測，協助在 `config.yaml` 設定 `optional.friend_chat.enabled: true`（可選填 `chat_host` 啟用獨立子網域嚴格隔離，或留空使用 `/friend#t=<token>`），重啟後在右上角 `⋯` → **朋友聊天（`#/friends`）** 產生個人專屬連結與盲測題。
4. 若使用者要接 Claude Desktop / Cursor / 其他 MCP 助理：
   - 依序執行 `python3 pdi.py mcp index` 與 `python3 pdi.py mcp selftest`（確認 17 個工具全數 OK），再協助把 `README.md` 中的 MCP stdio 設定填入對方的客戶端設定檔。
5. 若使用者需要 Neo4j 圖資料庫視覺化，再引導執行 `python3 pdi.py export-neo4j`。

---

## 4. 常見排錯提示

- **LINE `.txt` 全部被算成對方發言**：`config.yaml` 的 `owner.self_names` 漏填使用者在 LINE 的顯示名稱。補上後重跑 `pdi.py ingest`。
- **Meta JSON 找不到訊息**：使用者可能誤選成 HTML 格式，請改選 **JSON** 重新下載。
- **缺少 `networkx`**：`community` 階段需要 `networkx`，執行 `pip install -r requirements.txt` 即可（Demo 模式在無 `networkx` 時會自動降級）。
- **API 限速或偶發逾時**：在 `config.yaml` 降低 `--workers` 並設定 `stages.<name>` 備援模型清單，重跑同一指令即可斷點續接。

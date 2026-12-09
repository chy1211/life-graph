# 人生圖譜（Life Graph）

把你多年累積的聊天紀錄與生活軌跡，整理成一套**完全掌握在自己本機**的人物關係圖譜、人生時間軸、個人思維說明書、語氣分身 `SKILL.md`，以及可給 AI 助理安全查詢的唯讀 MCP Server。

## 核心特色

- **全本地、零上傳隱私設計**：語料庫、分析結果與 Web 介面都跑在你自己的電腦或主機上；Web 預設僅綁定 `127.0.0.1:8099`，支援選配 `PDI_WEB_PASSWORD` 登入密碼鎖，聊天匯入與 MCP 查詢會自動遮蔽疑似密碼與驗證碼。
- **多平台聊天匯入**：原生支援 Meta（Facebook／Instagram 官方 JSON）、Discord（`DiscordChatExporter` JSON）、**LINE 官方聊天室匯出 `.txt`**，以及選配的 LINE iPhone 加密備份萃取腳本（`local/iphone_backup/`）。
- **多層次萃取管線（L0 → L1 → L1.5 → L2 → L3 → 語氣 Skill）**：
  - **L0**：統一 SQLite 語料庫（含 FTS5 全文檢索）與跨平台身分對照表（`identity_v2.json`）。
  - **L1**：對話自動打包與事件／情感摘要。
  - **L1.5**：跨對話人物與暱稱補完。
  - **L2**：年度大事記與個別人物關係演變檔案。
  - **L3**：分階段與全時期「個人思維說明書」（Markdown）＋ 個人語氣指南 `SKILL.md`。
- **API 與零費用橋接雙軌**：支援任何標準 OpenAI-compatible API（OpenAI、OpenRouter、Gemini、Ollama、vLLM 等，支援每階段自動備援）；不想花 API 費用也可用 `pdi.py bridge` 匯出工作檔給 ChatGPT／Claude 網頁版處理再匯回。
- **選配生活模組自動偵測**：支援匯入 Spotify 播放紀錄、Google Maps 時間軸、Google Takeout（搜尋／YouTube／旅行／地圖照片）與 Apple 健康；沒匯入的模組不會報錯，介面與 MCP 會自動降級顯示。
- **唯讀 MCP Server**：內建 17 個唯讀工具，讓支援 MCP（stdio）的 AI 助理（如 Claude Desktop、Cursor、Hermes Agent 等）能安全查詢你的生活脈絡。

---

> **想讓 AI 幫你一步步裝完？** 直接把這個資料夾交給你的 Coding Agent（如 Claude Code、Codex、Cursor、Gemini CLI 等），它會自動讀取根目錄的 [`AGENTS.md`](AGENTS.md)，一步步教你匯出資料、檢查設定、控管 API 費用並跑完整套圖譜。

## 1 分鐘快速體驗（Demo 模式）

不用準備任何真實個資，直接產生一套 100% 虛構角色「林小森」的完整假資料並啟動網頁：

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python3 pdi.py demo --serve
```

開啟瀏覽器前往 `http://127.0.0.1:8099`，即可體驗總覽、人物、個人檔案、時間軸、關係圖、思維說明書、現況卡與模型設定。Demo 資料會獨立放在 `demo_data/`，不會影響你未來的正式資料。

---

## 安裝方式

### 方式 A：Python 虛擬環境（推薦，CLI + Web + MCP 全功能）

```bash
git clone <你的 repo URL> life-graph
cd life-graph
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 選配：若要使用 MCP Server、Neo4j 匯出或 iPhone 加密備份解密
pip install -r requirements-optional.txt
```

### 方式 B：Docker Compose

```bash
cp config.example.yaml config.yaml
cp .env.example .env
# 編輯 config.yaml 與 .env 後啟動（預設僅綁定 127.0.0.1:8099）
docker compose up -d --build
```

若需要選配的 Neo4j 資料庫，改用：

```bash
docker compose --profile neo4j up -d
```

---

## 初始化設定

執行互動式精靈產生 `config.yaml` 與 `.env`：

```bash
python3 pdi.py init
```

接著檢查設定與模型供應商連線：

```bash
python3 pdi.py check-config --ping
```

主要設定檔說明：
- **`config.yaml`**：設定你的姓名／暱稱、時區、人生時期切分（例如高中／大學／工作後）、自訂 L3 思考問題、以及各階段使用的 LLM 供應商與備援順序。
- **`.env`**：放置各供應商的 API Key（例如 `OPENAI_API_KEY`、`OPENROUTER_API_KEY`）與選配的 `PDI_WEB_PASSWORD`（設定後 Web 介面會啟用密碼登入頁）。


---

## 匯入你的個人資料

將各平台匯出的檔案放到 `data/raw/` 對應資料夾（詳細的各平台點擊步驟與常見雷區請看 [`docs/EXPORT_GUIDE.md`](docs/EXPORT_GUIDE.md)）：

| 資料來源 | 放置位置 | 匯出方式 |
| --- | --- | --- |
| **LINE 官方文字檔（最簡單）** | `data/raw/line_txt/*.txt` | LINE 聊天室右上角 → 設定 → 傳送聊天紀錄（`.txt`） |
| **Facebook / Instagram** | `data/raw/meta/<帳號>/...` | Meta 帳號管理中心 → 下載你的資訊（選 **JSON** 格式） |
| **Discord** | `data/raw/discord/*.json` | 使用 `DiscordChatExporter` 匯出為 JSON |
| **LINE iPhone 備份（選配）** | 見 `local/README.md` | 本機解密 iPhone 備份後匯出 `line_messages.json` |
| **Spotify（選配）** | 任意路徑，以 `--spotify` 指定 | Spotify 隱私權頁面申請 Extended Streaming History |
| **Google 地圖時間軸（選配）** | `data/raw/maps_timeline/` | 手機 Google 地圖匯出時間軸 JSON |
| **Google Takeout / Apple 健康（選配）** | 見 `local/README.md` | 使用 `local/google_takeout/` 與 `local/iphone_backup/` 腳本轉成 SQLite |

放好資料後，建立 L0 語料庫與身分對照表：

```bash
# 建立語料庫（加上 --spotify / --maps / --google-interests 可一併匯入選配模組）
python3 pdi.py ingest

# 建立跨平台身分對照表（identity_v2.json）
python3 pdi.py identity

# 若有手動編輯 identity_pending_v2.json 合併或拆分人物，先預覽再套用
python3 pdi.py identity --plan
python3 pdi.py identity --apply
```

---

## 執行萃取管線

### 路線 1：API 自動批次模式

```bash
# 建議先跑 pack + 小量試跑 L1（例如先跑 5 包確認格式與花費）
python3 pdi.py run --stage pack
python3 pdi.py run --stage l1 --limit 5

# 確認沒問題後跑完各階段（支援斷點續跑，可隨時中斷重來）
python3 pdi.py run --stage l1 --workers 4
python3 pdi.py run --stage l15 --workers 2
python3 pdi.py run --stage l2 --phase all --workers 2
python3 pdi.py run --stage l3 --phase all
python3 pdi.py run --stage voice
python3 pdi.py run --stage community
```

也可以直接一條指令依序跑完全部：

```bash
python3 pdi.py run --stage all
```

### 路線 2：零 API 費用橋接模式（使用現有 ChatGPT / Claude 訂閱）

不想花 API 費用時，可以把 `l15`、`l2_parts`、`l2_years`、`l2_persons`、`l3_notes`、`l3_periods`、`l3_final` 的待跑任務匯出成文字檔，貼給網頁版 ChatGPT／Claude 處理後再匯回：

```bash
# 1. 查看還有幾件待處理
python3 pdi.py bridge plan --stage l2_years

# 2. 匯出成批次工作檔（預設放在 bridge_jobs/<stage>/）
python3 pdi.py bridge export --stage l2_years --batch-size 5

# 3. 把網頁版回傳的 JSON 存成 *_response.json 後，先試驗證再寫入正式結果
python3 pdi.py bridge import --stage l2_years --dry-run
python3 pdi.py bridge import --stage l2_years
```

---

## 啟動 Web 介面與分身對話

本機直接執行前，請先建置前端（`docker compose up -d --build` 會透過多階段 `Dockerfile` 自動建置）：

```bash
cd web/frontend && npm ci && npm run build && cd ../..
python3 pdi.py serve
# 預設僅監聽 http://127.0.0.1:8099
```

- 瀏覽器開啟 `http://127.0.0.1:8099`，可在右上角 `⋯` 選單進入 **我的現況（`#/status`）**、**模型設定（`#/models`）**、**萃取進度（`#/progress`）**，以及已匯入的 **Google 紀錄 / 健康 / 音樂** 頁面。
- **遠端存取安全**：若要透過反向代理對外開放，請務必在 `.env` 設定 `PDI_WEB_PASSWORD=<強密碼>`，系統會自動啟用 `/login` 登入頁與 `HttpOnly` Cookie 驗證。
- **選配：朋友聊天與盲測模組（預設關閉）**：在 `config.yaml` 設定 `optional.friend_chat.enabled: true` 後，主站選單會出現 **朋友聊天（`#/friends`）**，可為指定朋友產生專屬連結、檢視對話與糾正分身語氣，並從歷史私訊抽出 10 題「猜猜看」盲測讓朋友分辨本人與 AI 分身。留空 `chat_host` 時透過 `/friend#t=<token>` 存取；設定 `chat_host`（如 `chat.example.com`）則該子網域會嚴格隔離，僅開放朋友頁與 `/api/friend/*`。

---

## 唯讀 MCP Server（串接 AI 助理）

先建立加速索引並執行自測：

```bash
python3 pdi.py mcp index
python3 pdi.py mcp selftest
```

確認全部工具通過後，在支援 MCP（stdio）的客戶端（例如 Claude Desktop、Cursor）加入設定：

```json
{
  "mcpServers": {
    "life-graph": {
      "command": "/path/to/life-graph/.venv/bin/python3",
      "args": ["/path/to/life-graph/pdi.py", "mcp", "serve"]
    }
  }
}
```

MCP Server 全程唯讀、不呼叫任何外部 LLM，且會自動遮蔽疑似密碼／驗證碼的原始訊息。

---

## 選配：匯出到 Neo4j

核心功能完全不依賴 Neo4j。如果你另外安裝了 `neo4j` 套件並啟動 Neo4j 服務，可在 `.env` 設定 `NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD` 後執行：

```bash
python3 pdi.py export-neo4j          # 先 dry run 預覽
python3 pdi.py export-neo4j --apply  # 備份舊圖並匯出
```

---

## 隱私與授權

- `data/`、`demo_data/`、`logs/`、`bridge_jobs/`、`.env`、`config.yaml` 皆已列入 `.gitignore`，避免個人資料與金鑰被誤推到 Git。
- 本專案採用 [Apache-2.0](LICENSE) 授權條款釋出。

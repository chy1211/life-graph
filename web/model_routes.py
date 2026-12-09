"""
Web 介面模型設定（#/models），統一讀寫 data/processed/model_routes_v2.json，
並直接讀取 config.yaml 中設定的 OpenAI-compatible 供應商（src/config.py + src/llm/client.py）。
"""
import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config
from src.llm.client import LLMClient

STAGES = [
    ("mirror_plan", "分身鏡像對話（#/chat）", "規劃查詢", "讀對話，決定要查哪些事件、月摘要、Google 或健康資料；需輸出穩定 JSON"),
    ("mirror_answer", "分身鏡像對話（#/chat）", "回話", "用你的語氣回覆（建議選中文口語自然、指令跟隨穩定的模型）"),
    ("mirror_check", "分身鏡像對話（#/chat）", "事實校對", "對照查到的資料，刪改講錯的主詞或未查證的細節"),
    ("friend_plan", "朋友聊天與盲測（選配）", "規劃查詢", "幫朋友聊天決定要查哪些共同事件；未設時沿用鏡像規劃模型"),
    ("friend_answer", "朋友聊天與盲測（選配）", "回話", "以你平常對該朋友的語氣回覆；未設時沿用鏡像回話模型"),
    ("friend_check", "朋友聊天與盲測（選配）", "事實校對", "檢查朋友回覆是否洩漏第三人私事或編造細節；未設時沿用鏡像校對模型"),
    ("quiz_generate", "朋友聊天與盲測（選配）", "產生盲測題", "為舊對話產生分身回覆作為盲測選項；未設時沿用鏡像回話模型"),
    ("quiz_check", "朋友聊天與盲測（選配）", "盲測題校對", "校對盲測題分身選項避免超前洩漏資訊；未設時沿用鏡像校對模型"),
    ("recent_draft", "我的現況（#/status）", "最近近況草稿", "從最近幾週你自己的訊息整理近況摘要"),
    ("level1", "萃取管線（CLI）", "L1 對話事件萃取", "批次抽取每段對話的事件與情感摘要"),
    ("level15", "萃取管線（CLI）", "L1.5 跨對話身分比對", "比對跨頻道同一人物與暱稱"),
    ("level2", "萃取管線（CLI）", "L2 年度／人物整理", "整合年度大事與人物關係演變"),
    ("level3", "萃取管線（CLI）", "L3 思維說明書", "歸納核心特質、思考路徑與各時期變化"),
    ("voice_skill", "萃取管線（CLI）", "語氣 Skill 產出", "從真實語料萃取個人語氣與口頭禪規則"),
    ("google_interests", "Google 紀錄", "月摘要（批次程式）", "從 Google 搜尋、YouTube、地圖紀錄整理每月關心主題"),
]
STAGE_KEYS = {k for k, _, _, _ in STAGES}

_lock = threading.RLock()
_cache = {"path": "", "mtime": None, "data": {}}
_models_cache = {"t": 0.0, "ids": [], "notes": {}, "errors": []}


def _cfg() -> Config:
    return Config.load()


def _paths(cfg: Config | None = None):
    c = cfg or _cfg()
    proc = c.data_dir / "processed"
    proc.mkdir(parents=True, exist_ok=True)
    return proc / "model_routes_v2.json", proc / "model_routes_history.jsonl"


def _read(cfg: Config | None = None) -> dict:
    path, _ = _paths(cfg)
    try:
        m = path.stat().st_mtime
    except OSError:
        return {}
    with _lock:
        if _cache["path"] != str(path) or _cache["mtime"] != m:
            try:
                _cache["data"] = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                _cache["data"] = {}
            _cache["path"] = str(path)
            _cache["mtime"] = m
        return _cache["data"]


FRIEND_STAGES = {"friend_plan", "friend_answer", "friend_check", "quiz_generate", "quiz_check"}
STAGE_FALLBACK = {
    "friend_plan": "mirror_plan",
    "friend_answer": "mirror_answer",
    "friend_check": "mirror_check",
    "quiz_generate": "mirror_answer",
    "quiz_check": "mirror_check",
}


def _default_chain(stage: str, cfg: Config | None = None) -> list[str]:
    c = cfg or _cfg()
    # 讀 config.yaml 的 llm.stages，不讀覆寫檔
    raw = (c.raw.get("llm") or {}).get("stages") or {}
    val = raw.get(stage)
    if not val and stage in STAGE_FALLBACK:
        val = raw.get(STAGE_FALLBACK[stage])
    if isinstance(val, list) and val:
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    return next((list(v) for v in c.stages.values() if v), [])


def get(stage: str, cfg: Config | None = None) -> list[str]:
    c = cfg or _cfg()
    chain = _read(c).get(stage)
    if isinstance(chain, list) and chain:
        return list(chain)
    return _default_chain(stage, c)


def models(refresh: bool = False, cfg: Config | None = None):
    c = cfg or _cfg()
    if refresh or time.time() - _models_cache["t"] > 300 or not _models_cache["ids"]:
        client = LLMClient(c)
        ids = set()
        notes = {}
        errors = []
        # 先把 config.yaml 裡已設定的模型放進去，確保就算供應商不支援 /v1/models 也能選
        for st_models in ((c.raw.get("llm") or {}).get("stages") or {}).values():
            if isinstance(st_models, list):
                ids.update(str(m).strip() for m in st_models if str(m).strip())
            elif isinstance(st_models, str) and st_models.strip():
                ids.add(st_models.strip())
        for name, prov in c.providers.items():
            notes[name] = prov.base_url
            try:
                listed = client.list_models(name)
                for mid in listed:
                    ids.add(f"{name}/{mid}" if not mid.startswith(f"{name}/") else mid)
            except Exception as e:
                errors.append(f"{name}: {e}")
        _models_cache.update(t=time.time(), ids=sorted(ids), notes=notes, errors=errors)
    return _models_cache["ids"], _models_cache["notes"], _models_cache["errors"]


def page(q):
    cfg = _cfg()
    saved = _read(cfg)
    ids, notes, errors = models(refresh=True, cfg=cfg)
    err = "；".join(errors) if (errors and not ids) else ""
    tz_offset = 8 * 3600
    return {
        "fetched_at": time.strftime("%H:%M:%S", time.gmtime((_models_cache["t"] or time.time()) + tz_offset)),
        "combos": [],
        "listed_count": len(ids),
        "show_all": True,
        "stages": [
            {
                "key": k,
                "group": g,
                "step": s,
                "help": h,
                "default": _default_chain(k, cfg),
                "current": get(k, cfg),
                "custom": k in saved,
            }
            for k, g, s, h in STAGES
            if cfg.friend_chat_enabled or k not in FRIEND_STAGES
        ],
        "models": ids,
        "notes": notes,
        "error": err,
        "warnings": errors,
    }


def post_save(body):
    cfg = _cfg()
    stage = body.get("stage")
    chain = [str(m).strip() for m in body.get("models") or [] if str(m).strip()]
    if stage not in STAGE_KEYS:
        return 400, {"error": "沒有這個流程"}
    if not 1 <= len(chain) <= 4 or len(set(chain)) != len(chain):
        return 400, {"error": "要選 1～4 個不重複的模型"}
    path, history = _paths(cfg)
    default_chain = _default_chain(stage, cfg)
    with _lock:
        data = dict(_read(cfg))
        old = data.get(stage)
        if chain == default_chain:
            data.pop(stage, None)
        else:
            data[stage] = chain
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        _cache["mtime"] = None
        with open(history, "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "stage": stage, "old": old, "new": chain},
                               ensure_ascii=False) + "\n")
    return 200, {"ok": True, "stage": stage, "current": get(stage, cfg), "unlisted_tested": []}


def post_reset(body):
    cfg = _cfg()
    stage = body.get("stage")
    return post_save({"stage": stage, "models": _default_chain(stage, cfg)})


def post_test(body):
    cfg = _cfg()
    m = str(body.get("model") or "").strip()
    if not m:
        return 400, {"error": "沒有模型"}
    client = LLMClient(cfg)
    res = client.test_model(m)
    return 200, res


ROUTES = {"models": page}
POST_ROUTES = {"model_save": post_save, "model_reset": post_reset, "model_test": post_test}

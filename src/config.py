"""Central configuration loader for Life Graph (config.yaml + .env)."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_QUESTIONS: list[dict[str, str]] = [
    {"key": "care", "prompt": "這個時期{owner}最在意什麼？時間和情緒花在哪些事上？"},
    {"key": "close", "prompt": "{owner}怎麼對待親近的人？怎麼表達關心、生氣、道歉？"},
    {"key": "conflict", "prompt": "遇到衝突或壓力時，{owner}第一反應是什麼？事後怎麼處理？"},
    {"key": "decide", "prompt": "重要的決定（升學、感情、工作等）{owner}怎麼做？會問誰、看什麼、怎麼權衡？"},
    {"key": "audience", "prompt": "對不同的人，{owner}說話的方式和透露的程度差多少？"},
    {"key": "love", "prompt": "感情：{owner}怎麼開始、投入、相處、面對衝突、結束一段感情？有什麼反覆出現的模式？"},
    {"key": "work", "prompt": "工作：{owner}做事的方式、對同事／主管／客戶的態度、責任感與界線？"},
    {"key": "research", "prompt": "學習與研究：{owner}怎麼學東西、怎麼研究問題、對知識和難題的態度？"},
]

DEFAULT_PERIODS: list[dict[str, str]] = [
    {"name": "求學前期", "start": "0000", "end": "2018-07"},
    {"name": "大學時期", "start": "2018-07", "end": "2022-07"},
    {"name": "研究所與職場", "start": "2022-07", "end": "9999"},
]

KNOWN_STAGES: tuple[str, ...] = (
    "l1", "l15", "l2", "l3_notes", "l3_think",
    "mirror_plan", "mirror_answer", "mirror_check",
    "friend_plan", "friend_answer", "friend_check",
    "quiz_generate", "quiz_check",
    "recent_draft", "rerun_l15", "rerun_l2", "google_interests",
)

_ENV_LOADED = False
_CACHE_LOCK = threading.RLock()
_CACHE: dict[str, Any] = {"path": None, "mtime": None, "cfg": None}


def load_dotenv(env_path: Path | None = None, override: bool = False) -> None:
    """Minimal .env loader (no external dependency required)."""
    global _ENV_LOADED
    path = env_path or (ROOT / ".env")
    if not path.is_file():
        _ENV_LOADED = True
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if override or key not in os.environ:
            os.environ[key] = val
    _ENV_LOADED = True


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    base_url: str
    api_key_env: str = ""
    api_key_inline: str = ""
    timeout: int = 300
    stream: bool = False
    no_temperature: bool = False
    extra_body: dict[str, Any] = field(default_factory=dict)
    note: str = ""

    @property
    def api_key(self) -> str:
        if self.api_key_env:
            val = os.environ.get(self.api_key_env, "").strip()
            if val:
                return val
        return self.api_key_inline.strip()


@dataclass
class Config:
    root: Path
    config_path: Path
    is_example_fallback: bool
    raw: dict[str, Any]

    data_dir: Path
    raw_dir: Path
    processed_dir: Path
    logs_dir: Path
    backups_dir: Path
    bridge_dir: Path

    owner_name: str
    owner_aliases: list[str]
    tz_name: str
    tz: ZoneInfo
    life_periods: list[tuple[str, str, str]]

    meta_accounts_cfg: list[dict[str, str]]
    discord_self_id: str
    discord_dir: Path
    line_txt_dir: Path
    line_backup_export: Path

    l3_questions_raw: list[dict[str, str]]
    providers: dict[str, ProviderConfig]
    stages: dict[str, list[str]]
    optional: dict[str, Any]

    web_host: str
    web_port: int
    web_password: str

    @property
    def all_self_names(self) -> set[str]:
        names = {self.owner_name} | {a.strip() for a in self.owner_aliases if a.strip()}
        self_ids_file = self.processed_dir / "self_identities.json"
        if self_ids_file.is_file():
            try:
                extra = json.loads(self_ids_file.read_text(encoding="utf-8")).get("names", [])
                names |= {str(x).strip() for x in extra if str(x).strip()}
            except (OSError, ValueError):
                pass
        return names

    @property
    def period_names(self) -> list[str]:
        return [name for name, _, _ in self.life_periods]

    @property
    def friend_chat_enabled(self) -> bool:
        env = os.environ.get("PDI_FRIEND_CHAT", "").strip().lower()
        if env in ("1", "true", "yes", "on"):
            return True
        if env in ("0", "false", "no", "off"):
            return False
        fc = self.optional.get("friend_chat")
        return bool(isinstance(fc, dict) and fc.get("enabled"))

    @property
    def friend_chat_host(self) -> str:
        env = os.environ.get("PDI_FRIEND_CHAT_HOST", "").strip()
        if env:
            return env
        fc = self.optional.get("friend_chat")
        return str(fc.get("chat_host") or "").strip() if isinstance(fc, dict) else ""

    @property
    def friend_public_base_url(self) -> str:
        env = os.environ.get("PDI_FRIEND_PUBLIC_URL", "").strip()
        if env:
            return env.rstrip("/")
        fc = self.optional.get("friend_chat")
        return str(fc.get("public_base_url") or "").strip().rstrip("/") if isinstance(fc, dict) else ""

    def period_of(self, date_str: str | None) -> str | None:
        if not date_str or len(date_str) < 7:
            return None
        ym = date_str[:7]
        for name, start, end in self.life_periods:
            if start <= ym < end:
                return name
        return None

    def render_l3_questions(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for q in self.l3_questions_raw:
            key = str(q.get("key", "")).strip()
            prompt = str(q.get("prompt", "")).replace("{owner}", self.owner_name).strip()
            if key and prompt:
                out.append((key, prompt))
        return out

    def discover_meta_accounts(self) -> list[tuple[str, str, str]]:
        if self.meta_accounts_cfg:
            out = []
            for item in self.meta_accounts_cfg:
                label = str(item.get("label", "")).strip()
                platform = str(item.get("platform", "")).strip().lower()
                rel = str(item.get("path", "")).strip()
                if label and platform in ("facebook", "instagram") and rel:
                    out.append((label, platform, rel))
            return out

        discovered: list[tuple[str, str, str]] = []
        if not self.raw_dir.is_dir():
            return discovered
        for child in sorted(self.raw_dir.iterdir()):
            if not child.is_dir():
                continue
            low = child.name.lower()
            if low.startswith("facebook"):
                sub = child / "your_facebook_activity"
                rel = f"{child.name}/your_facebook_activity" if sub.is_dir() else child.name
                discovered.append((child.name, "facebook", rel))
            elif low.startswith("instagram"):
                sub = child / "your_instagram_activity"
                rel = f"{child.name}/your_instagram_activity" if sub.is_dir() else child.name
                discovered.append((child.name, "instagram", rel))
        return discovered

    def get_stage_models(self, stage: str) -> list[str]:
        override_path = self.processed_dir / "model_routes_v2.json"
        if override_path.is_file():
            try:
                overrides = json.loads(override_path.read_text(encoding="utf-8"))
                chain = overrides.get(stage)
                if isinstance(chain, list) and chain:
                    return [str(x).strip() for x in chain if str(x).strip()]
            except (OSError, ValueError):
                pass
        return list(self.stages.get(stage, []))

    def resolve_provider_model(self, spec: str) -> tuple[ProviderConfig, str]:
        if "/" not in spec:
            raise ValueError(f"模型格式必須為 '<provider>/<model_id>'，收到：{spec!r}")
        prov_name, model_id = spec.split("/", 1)
        prov_name, model_id = prov_name.strip(), model_id.strip()
        if prov_name not in self.providers:
            known = ", ".join(sorted(self.providers)) or "(無)"
            raise KeyError(f"找不到 LLM provider '{prov_name}'（目前設定：{known}）")
        if not model_id:
            raise ValueError(f"模型名稱不可為空：{spec!r}")
        return self.providers[prov_name], model_id

    def validate(self) -> tuple[list[str], list[str]]:
        errors: list[str] = []
        warnings: list[str] = []

        if self.is_example_fallback:
            warnings.append("尚未建立 config.yaml，目前暫時讀取 config.example.yaml；請先執行 `python3 pdi.py init`。")
        if not self.owner_name:
            errors.append("owner.name 不可為空。")
        if not self.life_periods:
            errors.append("life_periods 至少需定義一個人生時期。")
        else:
            seen_names: set[str] = set()
            for name, start, end in self.life_periods:
                if not name:
                    errors.append("life_periods 包含空白名稱。")
                if name in seen_names:
                    errors.append(f"life_periods 時期名稱重複：{name}")
                seen_names.add(name)
                if start >= end:
                    errors.append(f"life_periods '{name}' 的起訖順序不正確：{start} >= {end}")

        if not self.providers:
            errors.append("llm.providers 尚未設定任何模型提供者。")

        used_providers: set[str] = set()
        for stage, chain in self.stages.items():
            if not chain:
                warnings.append(f"階段 '{stage}' 未設定模型。")
                continue
            for spec in chain:
                try:
                    prov, _ = self.resolve_provider_model(spec)
                    used_providers.add(prov.name)
                except (ValueError, KeyError) as exc:
                    errors.append(f"階段 '{stage}' 的模型設定無效：{exc}")

        for pname in sorted(used_providers):
            prov = self.providers[pname]
            if not prov.base_url:
                errors.append(f"Provider '{pname}' 缺少 base_url。")
            is_local = any(h in prov.base_url for h in ("127.0.0.1", "localhost"))
            if not prov.api_key and not is_local:
                env_hint = prov.api_key_env or "api_key"
                warnings.append(f"Provider '{pname}' 尚未設定金鑰（環境變數 {env_hint} 為空）。")

        if self.web_host not in ("127.0.0.1", "localhost", "::1") and not self.web_password:
            warnings.append(
                f"網站綁定在 {self.web_host}:{self.web_port} 但未設定 PDI_WEB_PASSWORD；"
                "若無外部 SSO 保護，建議設定密碼或改回 127.0.0.1。"
            )
        return errors, warnings


    @classmethod
    def load(cls, config_path=None) -> "Config":
        import os as _os
        cp = config_path or _os.environ.get("PDI_CONFIG")
        if cp:
            cpath = Path(cp).resolve()
            return load_config(cpath, root=cpath.parent, force_reload=True)
        return load_config(None)


def _build_config(data: dict[str, Any], cfg_path: Path, is_example: bool, root: Path) -> Config:
    owner = data.get("owner") or {}
    owner_name = str(owner.get("name") or "").strip()
    owner_aliases = [str(x).strip() for x in (owner.get("aliases") or []) if str(x).strip()]
    tz_name = str(owner.get("timezone") or "Asia/Taipei").strip()
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz_name = "Asia/Taipei"
        tz = ZoneInfo(tz_name)

    periods_raw = data.get("life_periods") or DEFAULT_PERIODS
    life_periods = [
        (str(p.get("name", "")).strip(), str(p.get("start", "0000")).strip(), str(p.get("end", "9999")).strip())
        for p in periods_raw if isinstance(p, dict)
    ]

    sources = data.get("sources") or {}
    data_dir = Path(os.environ.get("PDI_DATA_DIR") or (root / "data")).resolve()
    raw_dir, processed_dir = data_dir / "raw", data_dir / "processed"

    l3_cfg = data.get("level3") or {}
    l3_questions_raw = list(l3_cfg.get("questions") or DEFAULT_QUESTIONS)

    llm_cfg = data.get("llm") or {}
    providers: dict[str, ProviderConfig] = {}
    for pname, pval in (llm_cfg.get("providers") or {}).items():
        if not isinstance(pval, dict):
            continue
        providers[str(pname).strip()] = ProviderConfig(
            name=str(pname).strip(),
            base_url=str(pval.get("base_url", "")).rstrip("/"),
            api_key_env=str(pval.get("api_key_env", "")).strip(),
            api_key_inline=str(pval.get("api_key", "")).strip(),
            timeout=int(pval.get("timeout", 300)),
            stream=bool(pval.get("stream", False)),
            no_temperature=bool(pval.get("no_temperature", False)),
            extra_body=dict(pval.get("extra_body") or {}),
            note=str(pval.get("note", "")).strip(),
        )

    stages: dict[str, list[str]] = {}
    for sname, svals in (llm_cfg.get("stages") or {}).items():
        if isinstance(svals, str):
            stages[str(sname)] = [svals.strip()] if svals.strip() else []
        elif isinstance(svals, list):
            stages[str(sname)] = [str(x).strip() for x in svals if str(x).strip()]

    return Config(
        root=root,
        config_path=cfg_path,
        is_example_fallback=is_example,
        raw=data,
        data_dir=data_dir,
        raw_dir=raw_dir,
        processed_dir=processed_dir,
        logs_dir=root / "logs",
        backups_dir=root / "backups",
        bridge_dir=root / "bridge_jobs",
        owner_name=owner_name,
        owner_aliases=owner_aliases,
        tz_name=tz_name,
        tz=tz,
        life_periods=life_periods,
        meta_accounts_cfg=list(sources.get("meta_accounts") or []),
        discord_self_id=str(sources.get("discord_self_id") or "").strip(),
        discord_dir=raw_dir / str(sources.get("discord_dir") or "discord"),
        line_txt_dir=raw_dir / str(sources.get("line_txt_dir") or "line_txt"),
        line_backup_export=raw_dir / str(sources.get("line_backup_export") or "line/line_export.json"),
        l3_questions_raw=l3_questions_raw,
        providers=providers,
        stages=stages,
        optional=dict(data.get("optional") or {}),
        web_host=os.environ.get("PDI_HOST", "127.0.0.1").strip() or "127.0.0.1",
        web_port=int(os.environ.get("PDI_PORT", "8099") or "8099"),
        web_password=os.environ.get("PDI_WEB_PASSWORD", "").strip(),
    )



def load_config(
    config_path: str | Path | None = None,
    *,
    allow_example: bool = True,
    root: Path | None = None,
    force_reload: bool = False,
) -> Config:
    base_root = (root or ROOT).resolve()
    if not _ENV_LOADED or force_reload:
        load_dotenv(base_root / ".env")

    explicit = config_path or os.environ.get("PDI_CONFIG")
    is_example = False
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"找不到指定的設定檔：{path}")
    else:
        primary = base_root / "config.yaml"
        example = base_root / "config.example.yaml"
        if primary.is_file():
            path = primary
        elif allow_example and example.is_file():
            path = example
            is_example = True
        else:
            raise FileNotFoundError(f"找不到 {primary}。請先執行 `python3 pdi.py init` 建立設定檔。")

    mtime = path.stat().st_mtime
    with _CACHE_LOCK:
        if not force_reload and _CACHE["path"] == path and _CACHE["mtime"] == mtime and _CACHE["cfg"] is not None:
            return _CACHE["cfg"]
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError(f"設定檔格式錯誤（頂層必須是 YAML 對應表）：{path}")
        cfg = _build_config(raw, path, is_example, base_root)
        _CACHE["path"], _CACHE["mtime"], _CACHE["cfg"] = path, mtime, cfg
        return cfg

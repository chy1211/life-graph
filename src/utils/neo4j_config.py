"""Optional Neo4j connection helper (only used when running export-neo4j)."""

import os
from pathlib import Path
from src.config import load_dotenv


def neo4j_settings() -> tuple[str, str, str]:
    load_dotenv()
    keys = ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD")
    values = {k: os.environ.get(k, "").strip() for k in keys}
    if not all(values.values()):
        env_file = Path.home() / ".config/pdi/neo4j.env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                k, sep, v = line.partition("=")
                k = k.strip()
                if sep and k in keys and not values[k]:
                    values[k] = v.strip()
    missing = [k for k in keys if not values[k]]
    if missing:
        raise RuntimeError("缺少 Neo4j 設定（請在 .env 填入）：" + ", ".join(missing))
    return values["NEO4J_URI"], values["NEO4J_USER"], values["NEO4J_PASSWORD"]


def neo4j_driver(uri=None, auth=None):
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise RuntimeError("未安裝 neo4j 套件，請先執行：pip install -r requirements-optional.txt") from exc
    if uri is None or auth is None:
        cfg_uri, user, pwd = neo4j_settings()
        uri = cfg_uri if uri is None else uri
        auth = (user, pwd) if auth is None else auth
    return GraphDatabase.driver(uri, auth=auth)

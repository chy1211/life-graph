#!/usr/bin/env python3
"""Life Graph unified CLI entrypoint."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config
from src.llm import get_client


def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        val = input(f"{label}{suffix}: ").strip()
    except EOFError:
        val = ""
    return val or default


def cmd_init(args: argparse.Namespace) -> int:
    cfg_path = ROOT / "config.yaml"
    env_path = ROOT / ".env"
    example_cfg = ROOT / "config.example.yaml"
    example_env = ROOT / ".env.example"

    if cfg_path.exists() and not args.force:
        print(f"[!] {cfg_path} 已存在。若要覆蓋請加上 --force。")
        return 1

    base = yaml.safe_load(example_cfg.read_text(encoding="utf-8"))

    if args.non_interactive:
        owner_name = args.name or base["owner"]["name"]
        aliases = [a.strip() for a in (args.aliases or "").split(",") if a.strip()] or base["owner"]["aliases"]
        tz_name = args.timezone or base["owner"]["timezone"]
        provider = args.provider or "openai"
        fast_model = args.fast_model or "gpt-4o-mini"
        strong_model = args.strong_model or "gpt-4o"
    else:
        print("=== Life Graph 初始化設定精靈 ===")
        owner_name = _prompt("1. 你的主要稱呼（會出現在分析與網站）", base["owner"]["name"])
        aliases_str = _prompt("2. 你在各平台用過的暱稱（逗號分隔，可留空）", ", ".join(base["owner"]["aliases"]))
        aliases = [a.strip() for a in aliases_str.split(",") if a.strip()]
        tz_name = _prompt("3. 時區（IANA 格式）", base["owner"]["timezone"])
        print("4. 主要 LLM Provider 選項：openai / openrouter / gemini / ollama / custom")
        provider = _prompt("   選擇主要 Provider", "openai")
        if provider not in base["llm"]["providers"]:
            print(f"   [提示] '{provider}' 不在預設清單內，請之後在 config.yaml 補上 base_url。")
        default_fast = {"openai": "gpt-4o-mini", "openrouter": "google/gemini-2.5-flash", "gemini": "gemini-2.5-flash", "ollama": "qwen2.5:14b"}.get(provider, "gpt-4o-mini")
        default_strong = {"openai": "gpt-4o", "openrouter": "anthropic/claude-sonnet-4", "gemini": "gemini-2.5-pro", "ollama": "qwen2.5:32b"}.get(provider, "gpt-4o")
        fast_model = _prompt("5. 便宜／快速模型（用於 L1 / L1.5 / L2 / 校對）", default_fast)
        strong_model = _prompt("6. 推理／對話主力模型（用於 L3 思考 / 分身回話）", default_strong)

    base["owner"]["name"] = owner_name
    base["owner"]["aliases"] = aliases
    base["owner"]["timezone"] = tz_name

    fast_spec = f"{provider}/{fast_model}"
    strong_spec = f"{provider}/{strong_model}"
    for stage in ("l1", "l15", "l2", "l3_notes", "mirror_plan", "mirror_check", "recent_draft", "rerun_l15", "rerun_l2", "google_interests"):
        base["llm"]["stages"][stage] = [fast_spec]
    for stage in ("l3_think", "mirror_answer"):
        base["llm"]["stages"][stage] = [strong_spec, fast_spec]

    cfg_path.write_text(yaml.safe_dump(base, allow_unicode=True, sort_keys=False), encoding="utf-8", newline="\n")
    print(f"[OK] 已建立 {cfg_path}")

    if not env_path.exists() or args.force:
        shutil.copyfile(example_env, env_path)
        print(f"[OK] 已建立 {env_path}（請填入對應的 API Key）")
    else:
        print(f"[略過] {env_path} 已存在，保留原內容。")

    for sub in ("data/raw", "data/processed", "logs", "backups", "bridge_jobs"):
        (ROOT / sub).mkdir(parents=True, exist_ok=True)
    print("[完成] 接下來請編輯 .env 填入 API Key，並執行 `python3 pdi.py check-config` 驗證設定。")
    return 0


def cmd_check_config(args: argparse.Namespace) -> int:
    try:
        cfg = load_config(args.config, force_reload=True)
    except Exception as exc:
        print(f"[錯誤] 無法載入設定檔：{exc}")
        return 1

    print(f"設定檔：{cfg.config_path}" + ("（範例檔回退）" if cfg.is_example_fallback else ""))
    print(f"本人稱呼：{cfg.owner_name}（別名：{', '.join(cfg.owner_aliases) or '無'}）｜時區：{cfg.tz_name}")
    print("人生時期：" + " / ".join(f"{n}({a}~{b})" for n, a, b in cfg.life_periods))
    print(f"L3 問題數：{len(cfg.render_l3_questions())} 題")
    print(f"網站位址：http://{cfg.web_host}:{cfg.web_port}（密碼鎖：{'已啟用' if cfg.web_password else '未啟用'}）")

    errors, warnings = cfg.validate()
    if warnings:
        print("\n[提醒]")
        for w in warnings:
            print(f"  - {w}")
    if errors:
        print("\n[錯誤]")
        for e in errors:
            print(f"  - {e}")
        return 1

    if args.ping:
        client = get_client(cfg)
        models = client.list_models()
        print(f"\n[Provider 連線測試] 共取得 {len(models)} 個可用模型。")
        if models:
            print("  範例：" + ", ".join(models[:8]))

    print("\n[OK] 設定檢查通過。")
    return 0




def cmd_ingest(args: argparse.Namespace) -> int:
    cfg = load_config(args.config, force_reload=True)
    if args.only in (None, "corpus"):
        from src.ingest.build_corpus import build_corpus
        build_corpus(cfg)
    if args.spotify or args.only == "spotify":
        import subprocess
        cmd = [sys.executable, str(ROOT / "src/ingest/build_spotify.py")]
        if args.spotify:
            cmd += ["--input", args.spotify]
        return subprocess.run(cmd, check=False).returncode
    if args.maps or args.only == "maps":
        import subprocess
        return subprocess.run([sys.executable, str(ROOT / "src/ingest/maps_timeline.py")], check=False).returncode
    if args.google_interests or args.only == "google-interests":
        from src.ingest.google_interests import run_google_interests
        run_google_interests(redo=args.redo, cfg=cfg)
    return 0


def cmd_identity(args: argparse.Namespace) -> int:
    cfg = load_config(args.config, force_reload=True)
    if args.plan or args.apply:
        from src.identity.identity_apply import run_apply
        return run_apply("apply" if args.apply else "plan", cfg=cfg)
    from src.identity.build_identity import build_identity
    build_identity(cfg)
    return 0




def cmd_run(args: argparse.Namespace) -> int:
    cfg = load_config(args.config, force_reload=True)
    stages = ["pack", "l1", "l15", "l2", "l3", "voice", "community"] if args.stage == "all" else [args.stage]
    for st in stages:
        if st == "pack":
            import subprocess
            rc = subprocess.run([sys.executable, str(ROOT / "src/level1/packer.py")], check=False).returncode
            if rc != 0:
                return rc
        elif st == "l1":
            from src.level1.run_level1 import run_level1
            only = {x.strip() for x in args.only.split(",") if x.strip()} if args.only else None
            run_level1(cfg=cfg, workers=args.workers, only_units=only, limit=args.limit)
        elif st == "l15":
            from src.level15.run_level15 import run_level15
            run_level15(cfg=cfg, workers=args.workers, only_person=args.only)
        elif st == "l2":
            from src.level2.run_level2 import run_level2
            run_level2(phase=args.phase or "all", cfg=cfg, workers=args.workers, only_person=args.only)
        elif st == "l3":
            from src.level3.run_level3 import run_level3
            run_level3(phase=args.phase or "all", cfg=cfg, workers=args.workers)
        elif st == "voice":
            from src.level3.voice_skill import compose_voice_skill
            compose_voice_skill(cfg=cfg)
        elif st == "community":
            import subprocess
            rc = subprocess.run([sys.executable, str(ROOT / "src/graph/community_v2.py")], check=False).returncode
            if rc != 0:
                return rc
    return 0


def cmd_bridge(args: argparse.Namespace) -> int:
    cfg = load_config(args.config, force_reload=True)
    from src.bridge.manual_bridge import bridge_export, bridge_import, bridge_plan
    wdir = Path(args.work_dir) if args.work_dir else None
    if args.action == "plan":
        bridge_plan(args.stage, cfg=cfg)
    elif args.action == "export":
        bridge_export(args.stage, out_dir=wdir, batch_size=args.batch_size, cfg=cfg)
    else:
        res = bridge_import(args.stage, in_dir=wdir, dry_run=args.dry_run, cfg=cfg)
        return 1 if (res["rejected"] > 0 and res["accepted"] == 0) else 0
    return 0


def _not_implemented(phase_hint: str):
    def _handler(args: argparse.Namespace) -> int:
        print(f"[開發中] 指令 `{args.command}` 將於 {phase_hint} 完成並接上。")
        return 0
    return _handler



def cmd_serve(args: argparse.Namespace) -> int:
    if args.config:
        os.environ["PDI_CONFIG"] = args.config
    web_dir = str(Path(__file__).resolve().parent / "web")
    if web_dir not in sys.path:
        sys.path.insert(0, web_dir)
    import serve as web_serve
    web_serve.run_server(host=args.host, port=args.port)
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    if args.config:
        os.environ["PDI_CONFIG"] = args.config
    agent_dir = str(Path(__file__).resolve().parent / "agent_api")
    if agent_dir not in sys.path:
        sys.path.insert(0, agent_dir)
    if args.action == "index":
        import build_life_mcp_index
        build_life_mcp_index.build_index(Config.load(args.config))
        return 0
    import life_mcp
    if args.action == "selftest":
        life_mcp.selftest()
        return 0
    life_mcp.main()
    return 0


def cmd_export_neo4j(args: argparse.Namespace) -> int:
    cfg = Config.load(args.config)
    from src.graph.rebuild_v2 import run_export
    run_export(cfg, apply=args.apply, restore_file=args.restore or "")
    return 0



def cmd_demo(args: argparse.Namespace) -> int:
    from src.demo.generate_demo import generate_demo
    cfg_path = generate_demo(args.dir)
    if args.serve:
        os.environ["PDI_CONFIG"] = str(cfg_path)
        web_dir = str(Path(__file__).resolve().parent / "web")
        if web_dir not in sys.path:
            sys.path.insert(0, web_dir)
        import serve as web_serve
        web_serve.run_server(host=args.host, port=args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdi.py",
        description="Life Graph（人生圖譜）：從個人聊天與生活紀錄萃取事件、關係、思維說明書與 AI 分身。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="互動式建立 config.yaml 與 .env")
    p_init.add_argument("--force", action="store_true", help="覆蓋已存在的 config.yaml 與 .env")
    p_init.add_argument("--non-interactive", action="store_true", help="以參數或預設值直接產生設定檔")
    p_init.add_argument("--name", help="本人主要稱呼（搭配 --non-interactive）")
    p_init.add_argument("--aliases", help="別名列表，逗號分隔（搭配 --non-interactive）")
    p_init.add_argument("--timezone", help="時區，例如 Asia/Taipei")
    p_init.add_argument("--provider", help="主要 LLM provider，例如 openai / openrouter / ollama")
    p_init.add_argument("--fast-model", help="快速模型 ID")
    p_init.add_argument("--strong-model", help="主力推理模型 ID")
    p_init.set_defaults(func=cmd_init)

    p_chk = sub.add_parser("check-config", help="檢查 config.yaml 與 .env 設定是否正確")
    p_chk.add_argument("--config", help="指定設定檔路徑（預設讀 config.yaml）")
    p_chk.add_argument("--ping", action="store_true", help="實際連線各已設定金鑰的 Provider 測試 /models")
    p_chk.set_defaults(func=cmd_check_config)

    p_ing = sub.add_parser("ingest", help="匯入聊天紀錄與選配生活資料（L0 語料庫）")
    p_ing.add_argument("--config", help="指定設定檔路徑")
    p_ing.add_argument("--only", choices=["corpus", "spotify", "maps", "google-interests"], help="僅執行單一資料來源匯入")
    p_ing.add_argument("--spotify", help="匯入 Spotify 匯出 zip 或資料夾路徑")
    p_ing.add_argument("--maps", action="store_true", help="同時匯入 Google 地圖時間軸")
    p_ing.add_argument("--google-interests", action="store_true", help="同時產生 Google 每月關心摘要")
    p_ing.add_argument("--redo", action="store_true", help="重跑已存在的 Google 月摘要")
    p_ing.set_defaults(func=cmd_ingest)

    p_id = sub.add_parser("identity", help="建立或套用跨平台身分對照表")
    p_id.add_argument("--config", help="指定設定檔路徑")
    g_id = p_id.add_mutually_exclusive_group()
    g_id.add_argument("--plan", action="store_true", help="唯讀預覽 identity_pending_v2.json")
    g_id.add_argument("--apply", action="store_true", help="備份後套用 identity_pending_v2.json 並重建身分表")
    p_id.set_defaults(func=cmd_identity)

    p_run = sub.add_parser("run", help="執行萃取管線（pack / l1 / l15 / l2 / l3 / voice / community / all）")
    p_run.add_argument("--config", help="指定設定檔路徑")
    p_run.add_argument("--stage", required=True, choices=["pack", "l1", "l15", "l2", "l3", "voice", "community", "all"])
    p_run.add_argument("--phase", help="子階段（L2: parts/years/persons/all；L3: notes/periods/final/render/all）")
    p_run.add_argument("--workers", type=int, default=2, help="平行 worker 數")
    p_run.add_argument("--only", help="只跑指定對象")
    p_run.add_argument("--limit", type=int, help="L1 試跑限制包數")
    p_run.set_defaults(func=cmd_run)

    p_br = sub.add_parser("bridge", help="零費用橋接模式（plan / export / import 給 ChatGPT 或 Claude 訂閱）")
    p_br.add_argument("action", choices=["plan", "export", "import"])
    p_br.add_argument("--config", help="指定設定檔路徑")
    p_br.add_argument("--stage", required=True, choices=["l15", "l2_parts", "l2_years", "l2_persons", "l3_notes", "l3_periods", "l3_final"])
    p_br.add_argument("--dir", dest="work_dir", help="匯出／匯入目錄")
    p_br.add_argument("--batch-size", type=int, default=5, help="每檔包含幾件工作")
    p_br.add_argument("--dry-run", action="store_true", help="僅驗證不寫入正式結果")
    p_br.set_defaults(func=cmd_bridge)

    p_srv = sub.add_parser("serve", help="啟動人生圖譜網站與分身聊天（預設 127.0.0.1:8099）")
    p_srv.add_argument("--config", help="指定設定檔路徑")
    p_srv.add_argument("--host", default=os.environ.get("PDI_WEB_HOST", "127.0.0.1"), help="綁定位址（預設 127.0.0.1）")
    p_srv.add_argument("--port", type=int, default=int(os.environ.get("PDI_WEB_PORT", "8099")), help="監聽埠號（預設 8099）")
    p_srv.set_defaults(func=cmd_serve)

    p_mcp = sub.add_parser("mcp", help="唯讀 MCP Server（serve / index / selftest）")
    p_mcp.add_argument("action", nargs="?", default="serve", choices=["serve", "index", "selftest"])
    p_mcp.add_argument("--config", help="指定設定檔路徑")
    p_mcp.set_defaults(func=cmd_mcp)

    p_neo = sub.add_parser("export-neo4j", help="選配：將人物關係圖匯出至 Neo4j")
    p_neo.add_argument("--config", help="指定設定檔路徑")
    p_neo.add_argument("--apply", action="store_true", help="實際寫入 Neo4j（預設為 dry run）")
    p_neo.add_argument("--restore", default="", help="從備份 JSON 還原 Neo4j")
    p_neo.set_defaults(func=cmd_export_neo4j)

    p_demo = sub.add_parser("demo", help="產生合成假資料 Demo，免匯出個資即可體驗全功能")
    p_demo.add_argument("--dir", default="demo_data", help="Demo 資料輸出目錄（預設 demo_data）")
    p_demo.add_argument("--serve", action="store_true", help="產生後直接啟動 Web 伺服器體驗")
    p_demo.add_argument("--host", default=os.environ.get("PDI_WEB_HOST", "127.0.0.1"), help="綁定位址（預設 127.0.0.1）")
    p_demo.add_argument("--port", type=int, default=int(os.environ.get("PDI_WEB_PORT", "8099")), help="監聽埠號（預設 8099）")
    p_demo.set_defaults(func=cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

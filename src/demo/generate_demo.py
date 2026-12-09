"""
合成假資料 Demo 產生器（pdi.py demo）。

在獨立目錄（預設 demo_data/）建立 100% 虛構的角色「林小森」與 5 位朋友的聊天紀錄、
L0 語料庫、身分對照表、L1 事件、L2 年度與人物整理、L3 思維說明書、語氣 Skill、
社群分群與唯讀 MCP 索引，讓任何人免匯出個資即可在 1 分鐘內完整體驗所有頁面。
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config
from src.ingest.build_corpus import build_corpus
from src.identity.build_identity import build_identity

DEMO_OWNER = "林小森"
DEMO_FRIENDS = [
    ("陳小雨", "摯友", ["大學", "工作後"], "2021-03", "2025-02"),
    ("張阿凱", "同學", ["大學"], "2021-09", "2024-06"),
    ("周佩君", "同事", ["工作後"], "2024-07", "2025-03"),
    ("吳志遠", "遊戲開黑搭子", ["大學", "工作後"], "2022-01", "2025-01"),
    ("許安安", "朋友", ["高中", "大學"], "2020-05", "2023-11"),
]


def _write_raw_chats(raw_dir: Path) -> None:
    line_dir = raw_dir / "line_txt"
    line_dir.mkdir(parents=True, exist_ok=True)
    scripts = {
        "陳小雨": [
            ("2021/03/15（一）", [("20:10", "陳小雨", "期末專題你選哪一組？"), ("20:12", DEMO_OWNER, "我選資料視覺化那組，感覺比較實用")]),
            ("2022/08/20（六）", [("14:05", DEMO_OWNER, "下週去台中看展你要不要一起？"), ("14:07", "陳小雨", "好啊！我順便找一間咖啡廳")]),
            ("2023/11/02（四）", [("22:30", "陳小雨", "面試準備得怎樣？"), ("22:32", DEMO_OWNER, "履歷改第三版了，把專案成效量化之後清楚很多")]),
            ("2024/09/18（三）", [("19:45", DEMO_OWNER, "新工作剛滿兩個月，節奏終於抓到了"), ("19:48", "陳小雨", "太好了，週末出來慶祝一下")]),
            ("2025/02/10（一）", [("21:15", "陳小雨", "今年有想去哪裡旅行嗎？"), ("21:18", DEMO_OWNER, "打算秋天去京都走走，順便放空幾天")]),
        ],
        "張阿凱": [
            ("2021/10/12（二）", [("18:00", "張阿凱", "明天演算法小考你讀完了嗎"), ("18:03", DEMO_OWNER, "剛把動態規劃的題目寫完一輪，等等傳筆記給你")]),
            ("2023/05/19（五）", [("23:10", DEMO_OWNER, "畢專簡報總算排完了"), ("23:12", "張阿凱", "辛苦了，明天早上九點教室見")]),
            ("2024/06/08（六）", [("16:20", "張阿凱", "畢業快樂！以後保持聯絡"), ("16:22", DEMO_OWNER, "一定！有空揪吃飯")]),
        ],
        "周佩君": [
            ("2024/07/22（一）", [("10:30", "周佩君", "歡迎加入團隊，環境設定有問題隨時問我"), ("10:32", DEMO_OWNER, "謝謝佩君，剛剛把本地測試都跑起來了")]),
            ("2024/11/14（四）", [("15:40", DEMO_OWNER, "API 快取加上去後，延遲從 420ms 降到 65ms"), ("15:42", "周佩君", "漂亮！週會的時候可以分享一下做法")]),
            ("2025/03/05（三）", [("12:05", "周佩君", "中午要不要一起吃拉麵？"), ("12:06", DEMO_OWNER, "走啊，五分鐘後一樓大廳見")]),
        ],
        "吳志遠": [
            ("2022/01/25（二）", [("22:00", "吳志遠", "今晚十點半開黑嗎？"), ("22:02", DEMO_OWNER, "可以，我先去倒杯水")]),
            ("2023/07/14（五）", [("23:30", DEMO_OWNER, "剛剛那波會戰太神了吧"), ("23:31", "吳志遠", "配合得剛剛好，再來一場")]),
            ("2025/01/18（六）", [("21:50", "吳志遠", "過年前最後一團，上線嗎"), ("21:52", DEMO_OWNER, "上！等我兩分鐘")]),
        ],
        "許安安": [
            ("2020/05/10（日）", [("15:10", "許安安", "高中畢業倒數一個月了耶"), ("15:12", DEMO_OWNER, "時間過超快，希望之後都能上理想校系")]),
            ("2022/02/03（四）", [("13:00", DEMO_OWNER, "新年快樂！高中同學會你有要去嗎"), ("13:05", "許安安", "會喔，到時候見")]),
            ("2023/11/19（日）", [("17:40", "許安安", "好久沒聊，最近還好嗎？"), ("17:45", DEMO_OWNER, "忙著準備求職和整理作品集，還算充實")]),
        ],
    }
    for friend, days in scripts.items():
        lines = [f"[LINE] 與{friend}的聊天紀錄", "儲存日期：2025/03/10 12:00", ""]
        for day_hdr, msgs in days:
            lines.append(day_hdr)
            for hm, sender, text in msgs:
                lines.append(f"{hm}\t{sender}\t{text}")
            lines.append("")
        (line_dir / f"[LINE] 與{friend}的聊天.txt").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8", newline="\n")


def _write_synthetic_layers(proc: Path) -> None:
    # 1. L1 packs + results
    packs, l1_rows = [], []
    events_seed = [
        ("aaaa111100000001", "陳小雨", "2021-03-15", "選擇資料視覺化期末專題",
         "兩人討論大學期末專題選組，林小森偏好實用導向的資料視覺化題目。",
         "看重動手做與實際產出", "主動詢問並交流想法", ["日常", "學習"], "casual"),
        ("aaaa111100000002", "陳小雨", "2022-08-20", "相約台中看展與咖啡廳",
         "林小森主動約陳小雨去台中看展覽，對方欣然答應並幫忙找咖啡廳。",
         "主動規劃休閒行程", "熱絡配合", ["開心", "出遊"], "casual"),
        ("aaaa111100000003", "陳小雨", "2023-11-02", "求職履歷迭代與面試準備",
         "林小森分享履歷改到第三版，透過量化專案成效讓重點更清楚。",
         "務實反覆打磨細節", "關心近況並給予鼓勵", ["壓力", "成長"], "casual"),
        ("aaaa111100000004", "陳小雨", "2024-09-18", "入職滿兩個月適應節奏",
         "林小森表示新工作滿兩個月已抓到工作節奏，兩人約週末慶祝。",
         "穩定適應並樂於分享好消息", "替對方開心並主動邀約", ["成就", "開心"], "casual"),
        ("aaaa111100000005", "張阿凱", "2021-10-12", "分享演算法動態規劃筆記",
         "考前林小森先寫完動態規劃題目並主動把筆記傳給張阿凱。",
         "習慣提早準備並樂於互助", "感謝並接住幫助", ["互助", "學習"], "casual"),
        ("aaaa111100000006", "周佩君", "2024-11-14", "優化 API 快取降低延遲",
         "林小森加入快取將 API 延遲從 420ms 降到 65ms，獲得同事肯定並受邀在週會分享。",
         "以數據驗證改善成果", "正面肯定並邀請技術分享", ["成就", "工作"], "work"),
        ("aaaa111100000007", "吳志遠", "2023-07-14", "深夜開黑默契會戰",
         "兩人深夜組隊玩遊戲打出精彩會戰，氣氛輕鬆熱鬧。",
         "把遊戲當作下班後的放鬆出口", "互動輕鬆有默契", ["放鬆", "開心"], "casual"),
        ("aaaa111100000008", "許安安", "2020-05-10", "高中畢業倒數感嘆時光飛逝",
         "兩人聊起高中畢業倒數一個月，期待各自考上理想校系。",
         "對未來抱持期待但語氣平實", "懷舊且溫暖", ["懷舊", "轉折"], "casual"),
    ]
    for pid, unit, dt, title, summary, stance, peer_resp, tags, reg in events_seed:
        packs.append({
            "pack_id": pid, "unit": unit, "kind": "dm", "title": unit,
            "start": f"{dt}T10:00:00", "end": f"{dt}T23:00:00",
            "header": f"【私訊對象】{unit}", "text": summary, "thread_ids": [],
        })
        l1_rows.append({
            "pack_id": pid, "unit": unit, "kind": "dm", "title": unit,
            "start": f"{dt}T10:00:00", "end": f"{dt}T23:00:00",
            "status": "ok", "model": "demo/synthetic",
            "result": {
                "pack_summary": summary,
                "events": [{
                    "date_start": dt, "date_end": dt, "title": title, "summary": summary,
                    "self_stance": stance, "peer_response": peer_resp,
                    "emotion": {"tags": tags, "note": "平穩積極"},
                    "register": reg,
                    "people": [{"name": unit, "type": "人", "context": "對話對象"}],
                    "roles": [], "evidence": [summary[:18]],
                }],
            },
        })
    _write_jsonl(proc / "level1_v2_packs.jsonl", packs)
    _write_jsonl(proc / "level1_v2_results.jsonl", l1_rows)

    # 2. L2 years + persons
    l2_years = [
        {"id": "2021", "status": "ok", "result": {"year": "2021", "overview": "大學初期投入專題與課業，建立穩定的同儕互助圈。", "happenings": [{"title": "投入資料視覺化專題", "summary": "與陳小雨、張阿凱交流課業與專題。", "event_ids": ["aaaa111100000001:0", "aaaa111100000005:0"]}]}},
        {"id": "2023", "status": "ok", "result": {"year": "2023", "overview": "專注於畢業專題、履歷打磨與求職準備。", "happenings": [{"title": "反覆優化求職履歷", "summary": "量化專案成果，為轉入職場做準備。", "event_ids": ["aaaa111100000003:0"]}]}},
        {"id": "2024", "status": "ok", "result": {"year": "2024", "overview": "順利畢業並進入職場，迅速適應開發節奏並交出效能優化成果。", "happenings": [{"title": "API 效能優化受肯定", "summary": "延遲從 420ms 降至 65ms 並於週會分享。", "event_ids": ["aaaa111100000006:0"]}]}},
    ]
    _write_jsonl(proc / "level2_v2_years_results.jsonl", l2_years)

    l2_persons = [
        {
            "id": "陳小雨", "status": "ok",
            "result": {
                "arc": "從大學專題討論一路延伸到出社會後的長期摯友，無論求職低潮或入職慶祝都會第一時間分享。",
                "phases": [
                    {"period": "2021–2023", "summary": "大學一起討論專題、看展與準備面試。", "self_with_them": "坦率分享進度與煩惱"},
                    {"period": "2024–2025", "summary": "出社會後持續互相打氣、相約聚餐與聊旅行計畫。", "self_with_them": "輕鬆自在、彼此支持"},
                ],
                "turning_points": [{"date": "2024-09-18", "title": "職場滿兩個月慶祝", "event_ids": ["aaaa111100000004:0"]}],
                "self_in_relationship": "在陳小雨面前語氣放鬆、願意主動規劃行程，也會分享還沒完全定案的煩惱與目標。",
                "current_state": "保持密切聯絡的摯友。",
                "suggested_relation": {"label": "摯友", "confidence": "高"},
            },
        },
        {
            "id": "周佩君", "status": "ok",
            "result": {
                "arc": "入職後協助熟悉環境的團隊前輩與同事，互動以技術交流與日常午餐為主。",
                "phases": [{"period": "2024–2025", "summary": "協助上手開發環境，並肯定 API 效能優化成果。", "self_with_them": "禮貌且重視數據成果"}],
                "turning_points": [{"date": "2024-11-14", "title": "API 快取優化分享", "event_ids": ["aaaa111100000006:0"]}],
                "self_in_relationship": "偏重簡潔回報進度與數據結果，工作外互動自然友善。",
                "current_state": "日常共事的團隊同事。",
                "suggested_relation": {"label": "同事", "confidence": "高"},
            },
        },
    ]
    _write_jsonl(proc / "level2_v2_persons_results.jsonl", l2_persons)


    # 3. L3 periods + final + manual.md + voice SKILL.md
    l3_periods = [
        {
            "id": "大學", "status": "ok",
            "result": {
                "overview": "大學期間以實作與專題為核心，習慣提早準備、樂於分享筆記，並在畢業前透過反覆量化履歷順利銜接職場。",
                "answers": {
                    "care": {"summary": "重視實際產出與可量化的成果", "points": ["選組偏好實用導向的資料視覺化", "履歷反覆迭代並以數據呈現成效"], "counterexamples": []},
                    "close": {"summary": "對摯友坦率且主動邀約", "points": ["會主動約看展與分享面試壓力"], "counterexamples": []},
                },
            },
        },
        {
            "id": "工作後", "status": "ok",
            "result": {
                "overview": "進入職場後快速建立工作節奏，注重系統效能數據與團隊回饋，同時保留與老友相聚和規劃旅行的平衡。",
                "answers": {
                    "work": {"summary": "以數據驗證改善成效並樂於分享", "points": ["將 API 延遲從 420ms 降至 65ms 並在週會分享"], "counterexamples": []},
                },
            },
        },
    ]
    _write_jsonl(proc / "level3_v2_periods_results.jsonl", l3_periods)

    l3_final = [{
        "id": "final", "status": "ok",
        "result": {
            "portrait": "林小森是一位務實、重視具體成果與數據驗證的工程師型思考者；面對熟人時語氣輕鬆直接，重視承諾與長期情誼。",
            "core_traits": [
                {"trait": "實作與數據導向", "how": "不論選課、改履歷或做系統效能優化，都習慣用具體數字和可驗證的產出說話。", "exceptions": "與熟人閒聊旅行或打遊戲時不講求效率，偏向隨興放鬆。", "event_ids": ["aaaa111100000003:0", "aaaa111100000006:0"]},
                {"trait": "主動互助、不張揚", "how": "考前主動分享筆記、出遊主動揪團，口氣平實不誇大。", "exceptions": "", "event_ids": ["aaaa111100000002:0", "aaaa111100000005:0"]},
            ],
            "thinking_paths": [
                {"situation": "面對壓力或挑戰（求職／效能瓶頸）", "steps": ["先盤點具體瓶頸", "小步迭代並量化前後差異", "做出成果後再和熟人或團隊分享"], "event_ids": ["aaaa111100000003:0", "aaaa111100000006:0"]},
            ],
            "changes": [
                {"from": "大學", "to": "工作後", "what": "從課業與專題的個人衝刺，轉為兼顧團隊協作、技術分享與生活節奏的平衡。"},
            ],
            "domains": {
                "工作與學習": "重視實用性與可量化的改善幅度，樂於在週會整理經驗分享給同事。",
                "友誼與社交": "維持少數深交的長期好友，也會用遊戲與聚餐維繫輕鬆連結。",
            },
            "uncertain": ["此為合成 Demo 資料集，僅供體驗介面與流程。"],
        },
    }]
    _write_jsonl(proc / "level3_v2_final_results.jsonl", l3_final)

    (proc / "level3_v2_manual.md").write_text(
        "# 林小森 思維說明書（Demo）\n\n"
        "## 整體畫像\n林小森是一位務實、重視具體成果與數據驗證的工程師型思考者；面對熟人時語氣輕鬆直接。\n",
        encoding="utf-8",
        newline="\n",
    )
    skill_dir = proc / "level3_v2_skill"
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "# 林小森語氣指南（Demo）\n\n"
        "- 使用台灣繁體中文口語，句子精簡直接，通常 1～3 句內講完重點。\n"
        "- 提到技術或進度時習慣帶具體數字，但日常聊天輕鬆不官腔。\n",
        encoding="utf-8",
        newline="\n",
    )

    ann = {name: {"relation": rel, "periods": pers, "relation_confirmed": True} for name, rel, pers, _, _ in DEMO_FRIENDS}
    (proc / "user_annotations_v2.json").write_text(json.dumps(ann, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    (proc / "self_status.md").write_text(
        "- 目前在軟體團隊擔任後端工程師，工作節奏穩定。\n"
        "- 正在規劃今年秋天的京都自由行。\n"
        "- 這是合成的 Demo 現況卡，實際使用時可在 #/status 隨時編輯。\n",
        encoding="utf-8",
        newline="\n",
    )


def generate_demo(target_dir: str | Path = "demo_data") -> Path:
    base = Path(target_dir).resolve()
    raw_dir = base / "data" / "raw"
    proc_dir = base / "data" / "processed"
    raw_dir.mkdir(parents=True, exist_ok=True)
    proc_dir.mkdir(parents=True, exist_ok=True)

    _write_raw_chats(raw_dir)
    cfg_path = base / "demo_config.yaml"
    cfg_path.write_text(
        f"""owner:
  name: "{DEMO_OWNER}"
  aliases: ["小森"]
  timezone: "Asia/Taipei"

life_periods:
  - name: "高中"
    start: "0000"
    end: "2020-07"
  - name: "大學"
    start: "2020-07"
    end: "2024-07"
  - name: "工作後"
    start: "2024-07"
    end: "9999"

llm:
  providers:
    openai:
      base_url: "https://api.openai.com/v1"
      api_key_env: "OPENAI_API_KEY"
  stages:
    l1: ["openai/gpt-4o-mini"]
    l15: ["openai/gpt-4o-mini"]
    l2: ["openai/gpt-4o-mini"]
    l3_notes: ["openai/gpt-4o-mini"]
    l3_think: ["openai/gpt-4o"]
    mirror_plan: ["openai/gpt-4o-mini"]
    mirror_answer: ["openai/gpt-4o"]
    mirror_check: ["openai/gpt-4o-mini"]
""",
        encoding="utf-8",
        newline="\n",
    )

    cfg = load_config(cfg_path, root=base, force_reload=True)
    build_corpus(cfg)
    build_identity(cfg)
    _write_synthetic_layers(proc_dir)
    try:
        from src.graph.community_v2 import run_community
        run_community(cfg)
    except ImportError:
        comm = {
            "slices": {
                "全期": {
                    "dm": {"陳小雨": 12, "張阿凱": 6, "周佩君": 6, "吳志遠": 6, "許安安": 4},
                    "communities": [
                        {"id": "c0", "members": ["陳小雨", "張阿凱", "吳志遠"], "size": 3, "dm_msgs": 24, "top": ["陳小雨", "張阿凱", "吳志遠"], "groups": ["資管系專題組"]},
                        {"id": "c1", "members": ["周佩君"], "size": 1, "dm_msgs": 6, "top": ["周佩君"], "groups": ["後端開發組"]},
                        {"id": "c2", "members": ["許安安"], "size": 1, "dm_msgs": 4, "top": ["許安安"], "groups": ["高中同學"]},
                    ],
                    "links": [["陳小雨", "張阿凱", 3, 2], ["陳小雨", "吳志遠", 2, 1], ["陳小雨", "周佩君", 1, 1]],
                    "modularity": 0.42,
                },
                "大學": {
                    "dm": {"陳小雨": 8, "張阿凱": 6, "吳志遠": 6},
                    "communities": [
                        {"id": "c0", "members": ["陳小雨", "張阿凱", "吳志遠"], "size": 3, "dm_msgs": 20, "top": ["陳小雨", "張阿凱", "吳志遠"], "groups": ["資管系專題組"]},
                    ],
                    "links": [["陳小雨", "張阿凱", 3, 2], ["陳小雨", "吳志遠", 2, 1]],
                    "modularity": 0.35,
                },
                "工作後": {
                    "dm": {"陳小雨": 4, "周佩君": 6},
                    "communities": [
                        {"id": "c0", "members": ["陳小雨", "周佩君"], "size": 2, "dm_msgs": 10, "top": ["周佩君", "陳小雨"], "groups": ["後端開發組"]},
                    ],
                    "links": [["陳小雨", "周佩君", 1, 1]],
                    "modularity": 0.30,
                },
            }
        }
        (proc_dir / "community_v2.json").write_text(json.dumps(comm, ensure_ascii=False, indent=2), encoding="utf-8")

    agent_dir = str(ROOT / "agent_api")
    if agent_dir not in sys.path:
        sys.path.insert(0, agent_dir)
    import build_life_mcp_index
    build_life_mcp_index.build_index(cfg)

    print(f"[OK] Demo 資料已產生於：{base}")
    print(f"     設定檔：{cfg_path}")
    print(f"     啟動體驗：python3 pdi.py serve --config {cfg_path}")
    return cfg_path


def main():
    ap = argparse.ArgumentParser(description="產生合成假資料 Demo")
    ap.add_argument("--dir", default="demo_data", help="Demo 輸出目錄（預設 demo_data）")
    args = ap.parse_args()
    generate_demo(args.dir)


if __name__ == "__main__":
    main()

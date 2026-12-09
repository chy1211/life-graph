"""
選配模組：朋友盲測（猜猜看哪句是本人、哪句是 AI 分身）。
  - build(person)      由主站 #/friends 觸發，從你與該朋友的歷史私訊抽出最多 10 段對話並產生分身回覆
  - items(token)       朋友端取得盲測題目（不含答案）
  - answer(token, ...) 朋友端作答（A/B、1–5 分像不像與評語；公布結果前可修改）
  - result(token)      全部答完後鎖定答案並公布正確率與每題對照
答案僅儲存在伺服器端 data/processed/friend_quiz.json，不會透過靜態路由對外提供。
"""
import os
import random
import re
import secrets
import threading
import time

import chat_v2 as cv
import friend_chat as fc
import model_routes as mr
import v2_api as api
from src.config import Config

N_ITEMS = 10
DAY = 86400000
HIDE_DAYS = 3
_lock = threading.Lock()
_building = set()
PASTED = re.compile(r"NT\$|\$\s?\d|\d+\s?%|，.*，|。.*。|【|】|「.*」.*「")
BORING = {"笑死", "對", "好", "喔", "k", "K", "ok", "OK", "嗯", "哈哈", "XD", "QQ", "確實", "可", "🉑"}


def _quiz_path() -> str:
    return os.path.join(str(Config.load().processed_dir), "friend_quiz.json")


def _answers_path() -> str:
    return os.path.join(str(Config.load().processed_dir), "friend_quiz_answers.json")


def _pick(ex, n, seed):
    """挑選有實質內容、跨年份分佈且具備上下文的歷史對話。"""
    good = [
        i
        for i, x in enumerate(ex)
        if 4 <= len(x["b"]) <= 60
        and 2 <= len(x["a"]) <= 60
        and x["b"].strip() not in BORING
        and "[附件" not in x["a"] + x["b"]
        and i >= 2
        and not PASTED.search(x["b"])
        and x["ts"] - ex[i - 1]["ts"] < DAY / 4
    ]
    if not good:
        return []
    rnd = random.Random(seed)
    step = len(good) / n
    return sorted({good[min(len(good) - 1, int(k * step + rnd.random() * step))] for k in range(n)})


def _as_of_messages(d, friend, ex, i, owner):
    """建立「回到當天視角」的分身 prompt：隱藏當日前後對話與現況，避免超前劇透。"""
    x = ex[i]
    lo, hi = x["ts"] - HIDE_DAYS * DAY, x["ts"] + HIDE_DAYS * DAY
    data = fc.exchanges(friend)
    keep = lambda j: not lo <= data["ex"][j]["ts"] <= hi
    msgs = [{"role": "user", "content": x["a"].replace(" / ", "\n")}]
    picked = [j for j in fc._top(data, x["a"], "a", fc.N_SIMILAR * 2) if keep(j)][:fc.N_SIMILAR]
    before = [j for j in range(len(data["ex"])) if data["ex"][j]["ts"] < lo][-fc.N_RECENT:]
    exs = [data["ex"][j] for j in sorted(set(picked + before))]
    context = []
    for c in ex[max(0, i - 2):i]:
        if x["ts"] - c["ts"] < DAY / 4:
            context += [
                {"role": "user", "content": c["a"].replace(" / ", "\n")},
                {"role": "assistant", "content": c["b"].replace(" / ", "\n")},
            ]
    built = fc.build_messages(d, friend, context + msgs, [], exs, [], owner=owner)
    when = x["date"]
    built[0]["content"] = built[0]["content"].replace(
        f"=== {owner}現在的狀況（一定要記得）===\n{cv.status_block(d, owner=owner)}",
        f"=== 時間 ===\n- 這段對話發生在 {when}。請照那時候的{owner}回，之後才發生的經歷那時還沒發生。",
    )
    return built, context, exs


def start(person):
    if person not in api._load_static()["reg"]["persons"]:
        return 400, {"error": f"找不到「{person}」"}
    with _lock:
        if person in _building:
            return 409, {"error": "正在產生中，請稍等"}
        _building.add(person)
    threading.Thread(target=_build_logged, args=(person,), daemon=True).start()
    return 200, {"ok": True}


def _build_logged(person):
    try:
        build(person, started=True)
    except Exception as e:
        print("[quiz] build failed:", repr(e))


def build(person, started=False):
    if not started:
        if person not in api._load_static()["reg"]["persons"]:
            return 400, {"error": f"找不到「{person}」"}
        with _lock:
            if person in _building:
                return 409, {"error": "正在產生中，請稍等"}
            _building.add(person)
    try:
        owner = Config.load().owner_name or "我"
        d = cv._load()
        ex = fc.exchanges(person)["ex"]
        items = []
        for i in _pick(ex, N_ITEMS, seed=f"{person}{time.time()}"):
            built, context, exs = _as_of_messages(d, person, ex, i, owner)
            try:
                ai, model, _ = cv._first_ok(mr.get("quiz_generate"), built, 600, 60)
            except Exception as e:
                print("[quiz] skip:", e)
                continue
            ai = "\n".join(l.strip() for l in ai.replace("⏎", "").split("\n") if l.strip())
            if len(ai) > fc.CHECK_LEN:
                try:
                    facts = f"這段對話發生在 {ex[i]['date']}。\n\n以前的對話原文：\n{fc.dialogue_lines(person, exs, owner)}"
                    out, _, _ = cv._first_ok(
                        mr.get("quiz_check"),
                        [
                            {"role": "system", "content": fc.check_sys(person, owner)},
                            {"role": "user", "content": f"=== 事實資料 ===\n{facts}\n\n=== 回覆 ===\n{ai}"},
                        ],
                        1000,
                        45,
                    )
                    ai = out.strip() or ai
                except Exception as e:
                    print("[quiz] check skipped:", e)
            items.append(
                {
                    "id": secrets.token_hex(5),
                    "date": ex[i]["date"],
                    "context": context,
                    "message": ex[i]["a"].replace(" / ", "\n"),
                    "real": ex[i]["b"].replace(" / ", "\n"),
                    "ai": ai,
                    "real_first": random.random() < 0.5,
                    "model": model,
                }
            )
        with _lock:
            q = api._read_json(_quiz_path(), {})
            q[person] = {"created": time.strftime("%Y-%m-%d %H:%M"), "items": items}
            api._write_json(_quiz_path(), q)
            a = api._read_json(_answers_path(), {})
            a.pop(person, None)
            api._write_json(_answers_path(), a)
        return 200, {"ok": True, "items": len(items)}
    finally:
        with _lock:
            _building.discard(person)


# ---------------------------------------------------------------- friend side
def _state(a, person):
    st = a.get(person) or {}
    return st if "answers" in st else {"answers": {}, "revealed": False}


def _options(it):
    real = {"key": "A" if it["real_first"] else "B", "text": it["real"], "source": "real"}
    ai = {"key": "B" if it["real_first"] else "A", "text": it["ai"], "source": "ai"}
    return sorted([real, ai], key=lambda o: o["key"])


def _real_key(it):
    return "A" if it["real_first"] else "B"


def items(token):
    friend = fc.person_of(token)
    if not friend:
        return 403, {"ok": False, "error": "這個連結無效或已經停用"}
    q = api._read_json(_quiz_path(), {}).get(friend)
    if not q or not q["items"]:
        return 200, {"ok": True, "items": []}
    st = _state(api._read_json(_answers_path(), {}), friend)
    out = [
        {
            "id": it["id"],
            "date": it["date"],
            "context": it["context"],
            "message": it["message"],
            "options": [{"key": o["key"], "text": o["text"]} for o in _options(it)],
        }
        for it in q["items"]
    ]
    return 200, {"ok": True, "items": out, "answers": st["answers"], "revealed": st["revealed"]}


def answer(token, qid, pick, like=None, comment=""):
    friend = fc.person_of(token)
    if not friend:
        return 403, {"ok": False, "error": "這個連結無效或已經停用"}
    q = api._read_json(_quiz_path(), {}).get(friend) or {}
    if not any(x["id"] == qid for x in q.get("items", [])) or pick not in ("A", "B"):
        return 400, {"ok": False, "error": "題目不存在"}
    if like is not None and like not in (1, 2, 3, 4, 5):
        like = None
    with _lock:
        a = api._read_json(_answers_path(), {})
        st = _state(a, friend)
        if st["revealed"]:
            return 409, {"ok": False, "error": "已經看過結果，答案不能再改"}
        st["answers"][qid] = {
            "pick": pick,
            "like": like,
            "comment": str(comment or "").strip()[:300],
            "time": time.strftime("%Y-%m-%d %H:%M"),
        }
        a[friend] = st
        api._write_json(_answers_path(), a)
    return 200, {"ok": True}


def result(token):
    friend = fc.person_of(token)
    if not friend:
        return 403, {"ok": False, "error": "這個連結無效或已經停用"}
    q = api._read_json(_quiz_path(), {}).get(friend) or {"items": []}
    with _lock:
        a = api._read_json(_answers_path(), {})
        st = _state(a, friend)
        done = [it for it in q["items"] if it["id"] in st["answers"]]
        if len(done) < len(q["items"]) or not q["items"]:
            return 200, {"ok": False, "answered": len(done), "total": len(q["items"])}
        if not st["revealed"]:
            st["revealed"] = True
            a[friend] = st
            api._write_json(_answers_path(), a)
    details, likes = [], []
    for it in q["items"]:
        x = st["answers"][it["id"]]
        if x.get("like"):
            likes.append(x["like"])
        details.append(
            {
                "date": it["date"],
                "context": it["context"],
                "message": it["message"],
                "options": _options(it),
                "pick": x["pick"],
                "comment": x.get("comment", ""),
                "correct": x["pick"] == _real_key(it),
            }
        )
    return 200, {
        "ok": True,
        "correct": sum(d["correct"] for d in details),
        "total": len(details),
        "avg_like": round(sum(likes) / len(likes), 1) if likes else None,
        "details": details,
    }


def summary():
    q, a = api._read_json(_quiz_path(), {}), api._read_json(_answers_path(), {})
    out = {}
    for p, v in q.items():
        st = _state(a, p)
        key = {it["id"]: _real_key(it) for it in v["items"]}
        out[p] = {
            "created": v["created"],
            "items": len(v["items"]),
            "answered": len(st["answers"]),
            "correct": sum(1 for i, x in st["answers"].items() if key.get(i) == x["pick"]),
            "revealed": st["revealed"],
        }
    for p in list(_building):
        out.setdefault(p, {"items": 0, "answered": 0, "correct": 0})["building"] = True
    return out


def review(person):
    q = api._read_json(_quiz_path(), {}).get(person) or {"items": []}
    st = _state(api._read_json(_answers_path(), {}), person)
    out = []
    for it in q["items"]:
        x = st["answers"].get(it["id"])
        out.append(
            {
                **{k: it[k] for k in ("date", "context", "message", "real", "ai")},
                "answered": bool(x),
                "correct": (x["pick"] == _real_key(it)) if x else None,
                "like": (x or {}).get("like"),
                "comment": (x or {}).get("comment", ""),
            }
        )
    return {"person": person, "revealed": st["revealed"], "items": out}

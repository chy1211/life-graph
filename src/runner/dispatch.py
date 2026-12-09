"""Generic resumable multi-worker LLM batch runner for L1 / L1.5 / L2 / L3."""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from src.config import Config, load_config
from src.llm import LLMClient, get_client

THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)


def parse_json_object(content: str) -> dict[str, Any]:
    s = THINK_RE.sub("", content or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s).strip()
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    start, end = s.find("{"), s.rfind("}")
    if start != -1 and end > start:
        obj = json.loads(s[start : end + 1])
        if isinstance(obj, dict):
            return obj
    raise ValueError("模型回覆不是合法的 JSON 物件")


def load_done_ids(results_path: Path) -> set[str]:
    done: set[str] = set()
    if not results_path.is_file():
        return done
    for line in results_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("status") == "ok":
            key = r.get("id") or r.get("pack_id")
            if key:
                done.add(str(key))
    return done


class Runner:
    def __init__(
        self,
        name: str,
        jobs: list[dict[str, Any]],
        stage: str,
        *,
        cfg: Config | None = None,
        workers: int = 2,
        max_attempts: int = 3,
        temperature: float | None = 0.2,
        max_tokens: int | None = None,
        models: list[str] | None = None,
        id_field: str = "id",
    ):
        self.name = name
        self.jobs = jobs
        self.stage = stage
        self.cfg = cfg or load_config()
        self.workers = max(1, int(workers))
        self.max_attempts = max(1, int(max_attempts))
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.models = models
        self.id_field = id_field

        self.proc = self.cfg.processed_dir
        self.proc.mkdir(parents=True, exist_ok=True)
        self.results_path = self.proc / f"{name}_results.jsonl"
        self.progress_path = self.proc / f"{name}_progress.json"
        self.control_path = self.proc / f"{name}_control.json"
        self._lock = threading.Lock()
        self._client: LLMClient = get_client(self.cfg)

    def _is_paused(self) -> bool:
        if not self.control_path.is_file():
            return False
        try:
            return bool(json.loads(self.control_path.read_text(encoding="utf-8")).get("paused"))
        except Exception:
            return False

    def _write_progress(self, total: int, done: int, failed: int, started: float, state: str) -> None:
        payload = {
            "name": self.name, "stage": self.stage, "state": state,
            "total": total, "done": done, "failed": failed,
            "updated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "elapsed_sec": round(time.time() - started, 1),
        }
        tmp = self.progress_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        os.replace(tmp, self.progress_path)

    def _append(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with self._lock:
            with open(self.results_path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(line)

    def run(self) -> dict[str, int]:
        already = load_done_ids(self.results_path)
        pending = [j for j in self.jobs if str(j["id"]) not in already]
        total, done, failed, started = len(self.jobs), len(self.jobs) - len(pending), 0, time.time()
        self._write_progress(total, done, failed, started, "running")

        if not pending:
            self._write_progress(total, done, failed, started, "done")
            print(f"[{self.name}] 全部 {total} 件皆已完成，略過。")
            return {"total": total, "done": done, "failed": 0}

        q: queue.Queue = queue.Queue()
        for j in pending:
            q.put(j)

        def worker():
            nonlocal done, failed
            while True:
                while self._is_paused():
                    time.sleep(2)
                try:
                    job = q.get_nowait()
                except queue.Empty:
                    return
                jid = str(job["id"])
                validate: Callable[[dict], Any] | None = job.get("validate")
                meta = dict(job.get("meta") or {})
                last_err, ok_rec = "", None
                for attempt in range(1, self.max_attempts + 1):
                    try:
                        msgs = job["messages"](attempt) if callable(job["messages"]) else job["messages"]
                        res = self._client.call_stage(
                            self.stage, msgs, models=self.models,
                            temperature=self.temperature, max_tokens=self.max_tokens,
                        )
                        parsed = parse_json_object(res.text)
                        if validate is not None:
                            err_msg = validate(parsed)
                            if err_msg:
                                raise ValueError(str(err_msg))
                        ok_rec = {
                            self.id_field: jid, "status": "ok", "route": res.spec,
                            "seconds": res.seconds, "usage": res.usage,
                            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **meta, "result": parsed,
                        }
                        break
                    except Exception as exc:
                        last_err = str(exc)
                        time.sleep(min(2 * attempt, 6))

                if ok_rec is not None:
                    self._append(ok_rec)
                    with self._lock:
                        done += 1
                        self._write_progress(total, done, failed, started, "running")
                else:
                    self._append({
                        self.id_field: jid, "status": "failed", "error": last_err,
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **meta,
                    })
                    with self._lock:
                        failed += 1
                        self._write_progress(total, done, failed, started, "running")
                q.task_done()

        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            for f in [ex.submit(worker) for _ in range(self.workers)]:
                f.result()

        self._write_progress(total, done, failed, started, "done" if failed == 0 else "partial")
        print(f"[{self.name}] 完成：ok={done}/{total}, failed={failed} ({time.time() - started:.1f}s)")
        return {"total": total, "done": done, "failed": failed}

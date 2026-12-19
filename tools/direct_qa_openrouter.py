#!/usr/bin/env python3
"""Public OpenRouter Direct-QA CLI."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import threading
from pathlib import Path
from typing import Any

import evaluate_answers as EVAL

from direct_qa_openrouter_common import (
    DEFAULT_BASE_URL,
    DEFAULT_SMOKE_TASKS,
    REPO_ROOT,
    append_jsonl,
    attempts_cost,
    build_content,
    call_model,
    canonicalize,
    completed,
    endpoint as endpoint_for,
    load_tasks,
    prompt_text,
    model_reasoning,
    PROVIDERS,
    payload as build_payload,
    read_jsonl,
    redact,
    resolve_effort,
    write_json,
    write_jsonl,
)


def raw_record(task: dict[str, Any], rollout: int, figures: list[str], result: dict[str, Any], summary: dict[str, Any], experiment: str) -> dict[str, Any]:
    return {
        "experiment": experiment,
        "task_slug": task["task_slug"],
        "rollout": rollout,
        "figures": figures,
        "ok": result["ok"],
        "request": summary,
        "response_model": result.get("response_model"),
        "finish_reason": result.get("finish_reason"),
        "answer": result.get("answer") or "",
        "usage": result.get("usage") or {},
        "attempts": result.get("attempts") or [],
        "error": result.get("error"),
    }


def public_record(task: dict[str, Any], rollout: int, figures: list[str], result: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    return {
        "benchmark": "razavi-bench",
        "experiment": args.experiment,
        "run_date": args.run_date,
        "task_slug": task["task_slug"],
        "task_path": task["task_path"],
        "part": task["part"],
        "question_number": task["question_number"],
        "question": prompt_text(task),
        "figures": figures,
        "rollout": rollout,
        "answer": result["answer"],
        "provider_model": args.model,
        "model_name": args.model_name,
        "model_family": args.model_family,
        "reasoning_effort": args.effort,
        "model_call_attempts": len(result.get("attempts") or []),
        "internet_or_tool_evidence": False,
    }


def check_effort(args: argparse.Namespace) -> dict[str, Any]:
    """Resolve --effort against the efforts OpenRouter lists for the model, before any paid call."""
    if args.skip_effort_check:
        return {"checked": False, "effort": args.effort, "reason": "--skip-effort-check"}
    listed = PROVIDERS[args.provider].get("efforts")
    reasoning = {"supported_efforts": listed} if listed else model_reasoning(args.base_url, args.model)
    requested = args.effort
    args.effort, notice = resolve_effort(requested, reasoning)
    if notice:
        print(f"note: {notice}", flush=True)
    return {
        "checked": True,
        "requested": requested,
        "effort": args.effort,
        "supported_efforts": (reasoning or {}).get("supported_efforts"),
        "notice": notice,
    }


class LiveJudge:
    """Grade completed answers in parallel as they arrive, using evaluate_answers.py."""

    def __init__(self, repo_root: Path, output_path: Path, judge_args: argparse.Namespace, api_key: str, expected_total: int, resume: bool) -> None:
        self.repo_root = repo_root
        self.output_path = output_path.resolve()
        self.judge_args = judge_args
        self.api_key = api_key
        self.expected_total = expected_total
        self.rubric = (repo_root / "evaluation_rubric.md").read_text(encoding="utf-8")
        self.rubric_hash = EVAL.sha256_text(self.rubric)
        self.repo_commit = EVAL.git_commit(repo_root)
        self.repo_dirty = EVAL.git_dirty_status(repo_root)
        self.judge_script = Path(EVAL.__file__).resolve()
        self.judge_script_hash = EVAL.sha256_file(self.judge_script)
        self.lock = threading.Lock()
        self.rows: list[dict[str, Any]] = []
        self.done_keys: set[str] = set()
        if resume and self.output_path.exists():
            self.rows = [row for row in EVAL.load_jsonl(self.output_path) if not row.get("parse_error")]
            self.done_keys = {str(row.get("source_key") or "") for row in self.rows}
        self.submitted_keys: set[str] = set(self.done_keys)
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=judge_args.concurrency)
        self.futures: list[concurrent.futures.Future[None]] = []

    def _running_stats(self) -> tuple[int, int, float, float | None, float | None]:
        scored = [row for row in self.rows if row.get("score_0_to_4") is not None]
        failures = sum(1 for row in self.rows if row.get("parse_error"))
        ov = (sum(float(r["score_0_to_4"]) for r in scored) / (4 * len(scored)) * 100.0) if scored else 0.0
        p1 = [float(r["score_0_to_4"]) for r in scored if str(r.get("task_slug") or "").startswith("part1-")]
        p2 = [float(r["score_0_to_4"]) for r in scored if str(r.get("task_slug") or "").startswith("part2-")]
        p1_pct = (sum(p1) / (4 * len(p1)) * 100.0) if p1 else None
        p2_pct = (sum(p2) / (4 * len(p2)) * 100.0) if p2 else None
        return len(scored), failures, ov, p1_pct, p2_pct

    def submit(self, record: dict[str, Any]) -> None:
        item = EVAL.normalize_record(record, self.repo_root)
        key = EVAL.source_key(item)
        with self.lock:
            if key in self.submitted_keys:
                return
            self.submitted_keys.add(key)

        def grade() -> None:
            golden = item["golden_path"].read_text(encoding="utf-8")
            prompt = EVAL.build_prompt(item, self.rubric, golden)
            result = EVAL.call_judge_with_retries(self.judge_args, self.api_key, prompt)
            row = EVAL.build_score_record(
                item=item,
                judge_result=result,
                judge_model=self.judge_args.model,
                judge_api_format=self.judge_args.api_format,
                repo_commit=self.repo_commit,
                rubric_hash=self.rubric_hash,
                golden_hash=EVAL.sha256_text(golden),
                judge_script_hash=self.judge_script_hash,
            )
            with self.lock:
                self.rows.append(row)
                append_jsonl(self.output_path, row)
                scored_n, fail_n, ov, p1_pct, p2_pct = self._running_stats()
                score_str = f"{row['score_0_to_4']}/4" if row.get("score_0_to_4") is not None else f"ERR({row.get('parse_error')})"
                p1_str = f"{p1_pct:.2f}%" if p1_pct is not None else "-"
                p2_str = f"{p2_pct:.2f}%" if p2_pct is not None else "-"
                rollout = (row.get("answer_metadata") or {}).get("rollout", "?")
                print(
                    f"[judge {scored_n}/{self.expected_total}] r{rollout} {row['task_slug']} score={score_str} | "
                    f"overall={ov:.2f}% (P1={p1_str}, P2={p2_str}) fail={fail_n}",
                    flush=True,
                )

        self.futures.append(self.pool.submit(grade))

    def finish(self, judge_input_path: Path) -> dict[str, Any]:
        try:
            for future in concurrent.futures.as_completed(self.futures):
                future.result()
        finally:
            self.pool.shutdown(wait=True)
        self.rows.sort(key=lambda row: (row.get("task_path", ""), row.get("source_key", "")))
        EVAL.write_jsonl(self.output_path, self.rows)
        scored_n, fail_n, ov, p1_pct, p2_pct = self._running_stats()
        scored = [row for row in self.rows if row.get("score_0_to_4") is not None]
        mean = (sum(float(row["score_0_to_4"]) for row in scored) / len(scored)) if scored else None
        metadata_path = self.output_path.with_suffix(self.output_path.suffix + ".metadata.json")
        metadata = {
            "input": str(judge_input_path),
            "output": str(self.output_path),
            "record_count": len(self.rows),
            "scored_count": scored_n,
            "failure_count": fail_n,
            "repo": str(self.repo_root),
            "repo_commit": self.repo_commit,
            "repo_dirty": self.repo_dirty,
            "rubric_sha256": self.rubric_hash,
            "judge_script": str(self.judge_script),
            "judge_script_sha256": self.judge_script_hash,
            "judge_system_sha256": EVAL.sha256_text(EVAL.JUDGE_SYSTEM),
            "judge_api_url": self.judge_args.api_url,
            "judge_api_format": self.judge_args.api_format,
            "judge_model": self.judge_args.model,
            "max_tokens": self.judge_args.max_tokens,
            "temperature": self.judge_args.temperature,
            "json_mode": self.judge_args.json_mode,
            "thinking_mode": self.judge_args.thinking_mode,
            "reasoning_effort": self.judge_args.reasoning_effort,
            "openrouter_reasoning": self.judge_args.openrouter_reasoning,
            "max_retries": self.judge_args.max_retries,
            "timeout": self.judge_args.timeout,
            "concurrency": self.judge_args.concurrency,
        }
        write_json(metadata_path, metadata)
        return {
            "model": self.judge_args.model,
            "effort": self.judge_args.reasoning_effort,
            "scores_path": str(self.output_path),
            "metadata_path": str(metadata_path),
            "scored": scored_n,
            "failures": fail_n,
            "mean_score_0_to_4": mean,
            "score_percent": ov if scored else None,
            "part1_score_percent": p1_pct,
            "part2_score_percent": p2_pct,
        }


def execute(args: argparse.Namespace, smoke: bool = False) -> dict[str, Any]:
    provider = PROVIDERS[args.provider]
    args.base_url = args.base_url or provider["base_url"]
    key = os.environ.get(provider["key_env"])
    if not key:
        raise ValueError(f"missing {provider['key_env']}")
    if min(args.concurrency, args.timeout, args.max_tokens, args.max_retries) < 1:
        raise ValueError("numeric arguments must be positive")

    effort_check = check_effort(args)

    root = args.repo_root.resolve()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    tasks = load_tasks(root, args.task_slug or (list(DEFAULT_SMOKE_TASKS) if smoke else None))
    rollouts = sorted(set(args.rollout or [1]))
    paths = {rollout: output / "model_outputs" / f"{args.output_prefix}-rollout-{rollout}.jsonl" for rollout in rollouts}
    done = completed(list(paths.values())) if args.resume else set()
    jobs = [(rollout, task) for rollout in rollouts for task in tasks if (rollout, task["task_slug"]) not in done]
    url = endpoint_for(args.base_url)
    raw_path = output / "raw_logs.jsonl"
    failures = []
    expected_total = len(tasks) * len(rollouts)
    gen_done = len(done)
    running_cost = sum(attempts_cost(row.get("attempts") or [], row.get("usage")) for row in read_jsonl(raw_path)) if args.resume else 0.0
    retry_on_length = bool(getattr(args, "retry_on_length", False))
    print(f"model={args.model} effort={args.effort} stream={bool(getattr(args, 'stream', False))} retry_on_length={retry_on_length} expected={expected_total} completed={len(done)} pending={len(jobs)}", flush=True)

    live_judge: LiveJudge | None = None
    if getattr(args, "live_judge", False):
        judge_key_env = getattr(args, "judge_api_key_env", "OPENROUTER_API_KEY")
        judge_key = os.environ.get(judge_key_env, "").strip()
        if not judge_key:
            raise ValueError(f"missing {judge_key_env} for --live-judge")
        judge_output = getattr(args, "judge_output", None) or (output / "judge_outputs" / "gpt-6-luna-max.scores.jsonl")
        judge_args = argparse.Namespace(
            api_url=getattr(args, "judge_api_url", "https://openrouter.ai/api/v1/chat/completions"),
            api_format="chat-completions",
            model=getattr(args, "judge_model", "openai/gpt-6-luna"),
            timeout=getattr(args, "judge_timeout", 900),
            max_tokens=getattr(args, "judge_max_tokens", 128000),
            temperature=0.0,
            json_mode=True,
            thinking_mode="provider_default",
            openrouter_reasoning=False,
            reasoning_effort=getattr(args, "judge_effort", "max"),
            max_retries=5,
            concurrency=getattr(args, "judge_concurrency", 15),
            include_raw_response=False,
        )
        live_judge = LiveJudge(root, Path(judge_output), judge_args, judge_key, expected_total, args.resume)
        if args.resume:
            task_slugs = {task["task_slug"] for task in tasks}
            for rollout in rollouts:
                for row in read_jsonl(paths[rollout]):
                    if row.get("task_slug") in task_slugs and str(row.get("answer") or "").strip():
                        live_judge.submit(row)

    billing_halted = threading.Event()

    def one(job):
        rollout, task = job
        content, figures = build_content(root, task)
        body = build_payload(args.model, content, args.effort, args.max_tokens, args.provider, stream=bool(getattr(args, "stream", False)))
        if args.temperature is not None:
            body["temperature"] = args.temperature
        or_providers = getattr(args, "openrouter_provider", None) or []
        if or_providers:
            body["provider"] = {"only": list(or_providers), "allow_fallbacks": False}
        request = {"reasoning": body.get("reasoning") or {"effort": body.get("reasoning_effort"), "thinking": body.get("thinking"), "chat_template_kwargs": body.get("chat_template_kwargs")}, "sampling": {k: body[k] for k in ("temperature", "top_p") if k in body}, "content_blocks": [part["type"] for part in content]}
        if billing_halted.is_set():
            return rollout, task, figures, {"ok": False, "answer": "", "finish_reason": "", "response_model": "", "usage": {}, "attempts": [], "error": "aborted after HTTP 402 Payment Required"}, request
        result = call_model(url, key, body, args.timeout, args.max_retries, retry_on_length=retry_on_length)
        if not result["ok"] and "HTTP Error 402" in str(result.get("error") or ""):
            billing_halted.set()
        return rollout, task, figures, result, request

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = [pool.submit(one, job) for job in jobs]
        for future in concurrent.futures.as_completed(futures):
            rollout, task, figures, result, request = future.result()
            append_jsonl(raw_path, raw_record(task, rollout, figures, result, request, args.experiment))
            usage = result.get("usage") or {}
            comp_tokens = int(usage.get("completion_tokens") or 0)
            reason_tokens = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
            cost = attempts_cost(result.get("attempts") or [], usage)
            running_cost += cost
            if result["ok"]:
                record = public_record(task, rollout, figures, result, args)
                append_jsonl(paths[rollout], record)
                gen_done += 1
                print(
                    f"[gen {gen_done}/{expected_total}] r{rollout} {task['task_slug']} ok "
                    f"out={comp_tokens} (reason={reason_tokens}) cost=${cost:.3f} | total_cost=${running_cost:.2f} fail={len(failures)}",
                    flush=True,
                )
                if live_judge is not None:
                    live_judge.submit(record)
            else:
                failures.append({"task_slug": task["task_slug"], "rollout": rollout, "error": result["error"]})
                print(
                    f"[gen {gen_done}/{expected_total}] r{rollout} {task['task_slug']} FAIL "
                    f"finish={result.get('finish_reason')} cost=${cost:.3f} err={result['error']} | total_cost=${running_cost:.2f} fail={len(failures)}",
                    flush=True,
                )

    for path in paths.values():
        canonicalize(path)
    rows = sorted((row for path in paths.values() for row in read_jsonl(path)), key=lambda row: (row["task_slug"], row["rollout"]))
    judge_input = output / "judge_input.jsonl"
    write_jsonl(judge_input, rows)
    judge_summary = live_judge.finish(judge_input) if live_judge is not None else None
    report = {
        "status": "pass" if not failures and len(rows) == expected_total and (judge_summary is None or judge_summary["failures"] == 0) else "fail",
        "experiment": args.experiment,
        "model": args.model,
        "base_url": args.base_url,
        "effort": args.effort,
        "max_tokens": args.max_tokens,
        "expected_answers": expected_total,
        "valid_answers": len(rows),
        "text_answers": sum(not row["figures"] for row in rows),
        "image_answers": sum(bool(row["figures"]) for row in rows),
        "effort_check": effort_check,
        "failures": failures,
        "judge_input": str(judge_input),
    }
    if judge_summary is not None:
        report["live_judge"] = judge_summary
    write_json(output / "validation_report.json", report)
    return report


def audit(args: argparse.Namespace) -> dict[str, Any]:
    root = args.repo_root.resolve()
    output = args.output_dir.resolve()
    tasks = load_tasks(root, args.task_slug or None)
    task_map = {task["task_slug"]: task for task in tasks}
    rollouts = sorted(set(args.rollout or [1]))
    rows = [row for rollout in rollouts for row in read_jsonl(output / "model_outputs" / f"{args.output_prefix}-rollout-{rollout}.jsonl")]
    raw_rows = read_jsonl(output / "raw_logs.jsonl")
    answers = {(row["rollout"], row["task_slug"]): row for row in rows}
    raws = {(row["rollout"], row["task_slug"]): row for row in raw_rows}
    expected = {(rollout, slug) for rollout in rollouts for slug in task_map}
    failures = []
    for key in sorted(expected):
        answer, raw, task = answers.get(key), raws.get(key), task_map[key[1]]
        if answer is None:
            failures.append({"key": list(key), "reason": "missing_answer"})
            continue
        if not answer["answer"].strip() or answer["reasoning_effort"] != args.effort:
            failures.append({"key": list(key), "reason": "invalid_answer"})
        if answer["figures"] != task.get("figures", []):
            failures.append({"key": list(key), "reason": "figure_mismatch"})
        if raw is None or not raw.get("ok") or raw.get("finish_reason") != "stop" or raw.get("answer") != answer["answer"]:
            failures.append({"key": list(key), "reason": "invalid_raw_log"})
        if int((raw or {}).get("usage", {}).get("total_tokens") or 0) <= 0:
            failures.append({"key": list(key), "reason": "missing_usage"})
    report = {
        "status": "pass" if not failures and len(rows) == len(expected) else "fail",
        "expected_records": len(expected),
        "answer_records": len(rows),
        "raw_records": len(raw_rows),
        "effort": args.effort,
        "failures": failures,
    }
    write_json(output / "audit.json", report)
    return report


def add_run_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--output-prefix", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--model-name", required=True)
    parser.add_argument("--model-family", required=True)
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--run-date", required=True)
    parser.add_argument("--task-slug", action="append", default=[])
    parser.add_argument("--rollout", action="append", type=int, default=[])
    parser.add_argument("--provider", choices=sorted(PROVIDERS), default="openrouter", help="API to call; sets the default base URL, key variable and effort format")
    parser.add_argument("--base-url", default=None, help="override the provider's base URL")
    parser.add_argument(
        "--effort",
        default="top",
        help='reasoning effort: "top" (the highest the model lists, the default), "default" (provider default), or a listed effort such as high',
    )
    parser.add_argument(
        "--skip-effort-check",
        action="store_true",
        help="do not check --effort against OpenRouter's model list (for endpoints that are not OpenRouter)",
    )
    parser.add_argument("--max-tokens", type=int, default=131072)
    parser.add_argument("--temperature", type=float, default=None, help="sampling temperature; omitted from the request unless set")
    parser.add_argument("--timeout", type=int, default=5400)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--retry-on-length", action="store_true", help="retry responses truncated at max_tokens (finish_reason=length); disabled by default to avoid burning credits")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stream", action="store_true", help="stream chat completions to keep long reasoning connections alive and detect stalls quickly")
    parser.add_argument("--openrouter-provider", action="append", default=[], help="restrict OpenRouter routing to specific provider slug(s)/tag(s), e.g. google-vertex/global")
    parser.add_argument("--live-judge", action="store_true", help="grade each completed answer in parallel as it arrives and print running scores")
    parser.add_argument("--judge-model", default="openai/gpt-6-luna")
    parser.add_argument("--judge-effort", default="max")
    parser.add_argument("--judge-api-url", default="https://openrouter.ai/api/v1/chat/completions")
    parser.add_argument("--judge-api-key-env", default="OPENROUTER_API_KEY")
    parser.add_argument("--judge-concurrency", type=int, default=15)
    parser.add_argument("--judge-timeout", type=int, default=900)
    parser.add_argument("--judge-max-tokens", type=int, default=128000)
    parser.add_argument("--judge-output", type=Path, default=None)


def add_audit_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--output-prefix", required=True)
    parser.add_argument("--effort", required=True)
    parser.add_argument("--task-slug", action="append", default=[])
    parser.add_argument("--rollout", action="append", type=int, default=[])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "probe"):
        add_run_args(commands.add_parser(name))
    add_audit_args(commands.add_parser("audit"))
    args = parser.parse_args()
    report = audit(args) if args.command == "audit" else execute(args, args.command == "probe")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())

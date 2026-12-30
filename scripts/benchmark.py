#!/usr/bin/env python
"""Repeatable local benchmark for BANCUT's warm/cold pipeline timings.

For each run it uploads the same synthetic clip + SRT as a fresh project, runs analysis,
prepares a dub/bleep/substitute plan and renders the clean and edited variants.
Everything runs in-process through the real HTTP API (FastAPI TestClient), so caches
(content hashes on disk) behave exactly as in the server.

    python scripts/benchmark.py --runs 3
    python scripts/benchmark.py --runs 5 --duration 20 --provider placeholder --json
    python scripts/benchmark.py --video real_clip.mp4 --runs 3

Cold = first run against an empty data directory; warm = later runs in the same directory.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def _wait_job(client, job_id: str, timeout: float = 600.0) -> dict:
    deadline = time.time() + timeout
    last: dict | None = None
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        res.raise_for_status()
        last = res.json()
        if last["status"] in ("done", "failed"):
            return last
        time.sleep(0.02)
    raise TimeoutError(f"job {job_id} did not finish within {timeout}s")


def _slot(project: dict, needle: str) -> dict:
    for slot in project["slots"]:
        if needle.lower() in slot["text"].lower():
            return slot
    raise LookupError(f"no slot containing {needle!r}")


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    idx = max(0, min(len(ordered) - 1, math.ceil(pct / 100.0 * len(ordered)) - 1))
    return round(ordered[idx], 1)


def _timed_render(client, pid: str, variant: str, quality: str) -> tuple[dict, float]:
    t0 = time.perf_counter()
    res = client.post(f"/api/projects/{pid}/render", json={"variant": variant, "quality": quality, "container": "auto"})
    if res.status_code != 202:
        raise RuntimeError(f"render {variant} rejected ({res.status_code}): {res.text[:400]}")
    body = res.json()
    job = _wait_job(client, body["job"]["id"])
    record = client.get(f"/api/projects/{pid}/renders/{body['render']['id']}").json()
    elapsed_ms = (time.perf_counter() - t0) * 1000
    if job["status"] != "done" or record["status"] != "done":
        raise RuntimeError(f"render {variant} failed: {record.get('error') or job.get('error')}")
    return record, elapsed_ms


def run(args: argparse.Namespace) -> int:
    temp_owner = args.data_dir is None
    work = Path(args.data_dir).resolve() if args.data_dir else Path(tempfile.mkdtemp(prefix="bancut_bench_"))
    data_dir = work / "data" if temp_owner else work
    os.environ["BANCUT_DATA_DIR"] = str(data_dir)
    os.environ.setdefault("BANCUT_WORKERS", "2")

    from fastapi.testclient import TestClient

    # Import after BANCUT_DATA_DIR is set: app.config reads it at import time.
    from app import config, main  # noqa: E402
    from scripts.make_demo_clip import demo_srt, make_clip  # noqa: E402

    client = TestClient(main.app)
    runs: list[dict] = []
    failures: list[str] = []
    try:
        if args.video:
            video = Path(args.video).resolve()
            if not video.exists():
                print(f"ERROR: video not found: {video}", file=sys.stderr)
                return 2
            srt = demo_srt(8.0)
        else:
            video = make_clip(work / "demo.mp4", duration=args.duration, width=640, height=360, fps=25)
            srt = demo_srt(args.duration)
        video_bytes = video.read_bytes()

        for run_idx in range(1, args.runs + 1):
            t0 = time.perf_counter()
            res = client.post(
                "/api/projects",
                files={
                    "file": (video.name, video_bytes, "video/mp4"),
                    "transcript": ("captions.srt", srt.encode("utf-8"), "text/plain"),
                },
                data={"title": f"Benchmark run {run_idx}", "mode": "dub", "language_hint": "en"},
            )
            if res.status_code != 201:
                failures.append(f"run {run_idx}: create failed {res.status_code}: {res.text[:300]}")
                break
            body = res.json()
            pid = body["project"]["id"]
            job = _wait_job(client, body["job"]["id"])
            analyze_ms = (time.perf_counter() - t0) * 1000
            if job["status"] != "done":
                failures.append(f"run {run_idx}: analyze failed: {job.get('error')}")
                break
            project = client.get(f"/api/projects/{pid}").json()
            analysis = project.get("analysis") or {}

            client.patch(
                f"/api/projects/{pid}",
                json={
                    "title": "Benchmark clip",
                    "tts_provider": args.provider,
                },
            ).raise_for_status()
            project = client.get(f"/api/projects/{pid}").json()
            s_en, s_two, s_ru = _slot(project, "fucking"), _slot(project, "bitch"), _slot(project, "хуйня")
            for slot_id, patch in (
                (s_en["id"], {"action": "dub", "dub_text": "really", "clean_action": "substitute", "clean_text": "fudge"}),
                (s_two["id"], {"clean_action": "bleep"}),
                (s_ru["id"], {"clean_action": "substitute", "clean_text": "ерунда"}),
            ):
                res = client.patch(f"/api/projects/{pid}/slots/{slot_id}", json=patch)
                if res.status_code != 200:
                    failures.append(f"run {run_idx}: slot patch failed {res.status_code}: {res.text[:300]}")
                    break
            clean_record, clean_ms = _timed_render(client, pid, "clean", args.quality)
            edited_record, edited_ms = _timed_render(client, pid, "edited", args.quality)
            cache = client.get("/api/cache/stats").json()

            def _qc_summary(record: dict) -> dict:
                qc = record["qc"] or {}
                checks = {c["id"]: c for c in qc.get("checks", [])}
                return {
                    "overall": qc.get("overall"),
                    "first_candidate_fit": (checks.get("first_candidate_fit") or {}).get("value"),
                    "tts_fits": (checks.get("tts_fits") or {}).get("status"),
                    "tts_spans": qc.get("metrics", {}).get("tts_spans"),
                    "edited_spans": qc.get("metrics", {}).get("edited_spans"),
                    "qc_render_time_s": qc.get("metrics", {}).get("render_time_s"),
                    "checks": {k: v["status"] for k, v in checks.items()},
                }

            if (clean_record["qc"] or {}).get("overall") == "fail" or (edited_record["qc"] or {}).get("overall") == "fail":
                failures.append(f"run {run_idx}: QC failed (clean={clean_record['qc']['overall']}, edited={edited_record['qc']['overall']})")

            runs.append(
                {
                    "run": run_idx,
                    "cold": run_idx == 1,
                    "analyze_ms": round(analyze_ms, 1),
                    "render_clean_ms": round(clean_ms, 1),
                    "render_edited_ms": round(edited_ms, 1),
                    "analysis_total_ms": analysis.get("total_ms"),
                    "analysis_timings_ms": analysis.get("timings_ms"),
                    "analysis_cached": {
                        "audio": analysis.get("audio_cached"),
                        "transcript": analysis.get("transcript_cached"),
                        "detect": analysis.get("detect_cached"),
                    },
                    "clean_qc": _qc_summary(clean_record),
                    "edited_qc": _qc_summary(edited_record),
                    "cache": cache,
                }
            )
    finally:
        if temp_owner and not args.keep:
            shutil.rmtree(work, ignore_errors=True)

    if not runs:
        print("BENCHMARK FAILED: no runs completed", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1

    def _stats(key: str, subset: list[dict] | None = None) -> dict:
        vals = [r[key] for r in (subset if subset is not None else runs)]
        return {"p50": _percentile(vals, 50), "p95": _percentile(vals, 95), "min": min(vals), "max": max(vals)}

    warm = runs[1:]
    fit_values = [r["clean_qc"]["first_candidate_fit"] for r in runs if isinstance(r["clean_qc"]["first_candidate_fit"], (int, float))]
    summary = {
        "runs": len(runs),
        "provider": args.provider,
        "quality": args.quality,
        "summary_all": {
            "analyze_ms": _stats("analyze_ms"),
            "render_clean_ms": _stats("render_clean_ms"),
            "render_edited_ms": _stats("render_edited_ms"),
        },
        "summary_warm": (
            {
                "analyze_ms": _stats("analyze_ms", warm),
                "render_clean_ms": _stats("render_clean_ms", warm),
                "render_edited_ms": _stats("render_edited_ms", warm),
            }
            if warm else None
        ),
        "clean_first_candidate_fit": {
            "values": fit_values,
            "mean": round(sum(fit_values) / len(fit_values), 4) if fit_values else None,
        },
        "failures": failures,
        "results": runs,
    }

    if args.out:
        Path(args.out).write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"BANCUT benchmark · {len(runs)} run(s) · provider={args.provider} · quality={args.quality}")
        print(f"{'run':>3} {'cold':>5} {'analyze_ms':>11} {'clean_ms':>9} {'edited_ms':>10} {'clean_qc':>9} "
              f"{'first_fit':>9} {'tts_hits/miss':>13}")
        for r in runs:
            fit = r["clean_qc"]["first_candidate_fit"]
            cache = r["cache"]
            print(f"{r['run']:>3} {str(r['cold']):>5} {r['analyze_ms']:>11.1f} {r['render_clean_ms']:>9.1f} "
                  f"{r['render_edited_ms']:>10.1f} {str(r['clean_qc']['overall']):>9} "
                  f"{(f'{fit * 100:.0f}%' if isinstance(fit, (int, float)) else 'n/a'):>9} "
                  f"{str(cache['tts_hits']) + '/' + str(cache['tts_misses']):>13}")
        all_s, warm_s = summary["summary_all"], summary["summary_warm"]
        print("\nall runs:  analyze p50={p50} p95={p95} ms · clean render p50={c50} p95={c95} ms · edited render p50={e50} p95={e95} ms".format(
            p50=all_s["analyze_ms"]["p50"], p95=all_s["analyze_ms"]["p95"],
            c50=all_s["render_clean_ms"]["p50"], c95=all_s["render_clean_ms"]["p95"],
            e50=all_s["render_edited_ms"]["p50"], e95=all_s["render_edited_ms"]["p95"],
        ))
        if warm_s:
            print("warm runs: analyze p50={p50} p95={p95} ms · clean render p50={c50} p95={c95} ms · edited render p50={e50} p95={e95} ms".format(
                p50=warm_s["analyze_ms"]["p50"], p95=warm_s["analyze_ms"]["p95"],
                c50=warm_s["render_clean_ms"]["p50"], c95=warm_s["render_clean_ms"]["p95"],
                e50=warm_s["render_edited_ms"]["p50"], e95=warm_s["render_edited_ms"]["p95"],
            ))
        if fit_values:
            print(f"clean first-candidate fit rate: mean {summary['clean_first_candidate_fit']['mean'] * 100:.0f}% "
                  f"(values: {', '.join(f'{v * 100:.0f}%' for v in fit_values)})")
        if args.out:
            print(f"wrote {args.out}")
    if failures:
        for item in failures:
            print(f"FAILURE: {item}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BANCUT local pipeline benchmark.")
    parser.add_argument("--runs", type=int, default=3, help="Number of projects to process (default: 3)")
    parser.add_argument("--duration", type=float, default=12.0, help="Synthetic clip duration in seconds (default: 12)")
    parser.add_argument("--provider", choices=["placeholder", "sapi", "auto"], default="placeholder",
                        help="TTS provider for the plan (default: placeholder).")
    parser.add_argument("--quality", choices=["draft", "final"], default="final", help="Render quality (default: final).")
    parser.add_argument("--video", default=None, help="Benchmark an existing video instead of a synthetic clip.")
    parser.add_argument("--data-dir", default=None, help="Use this data directory (kept after the run).")
    parser.add_argument("--keep", action="store_true", help="Keep the temporary data directory.")
    parser.add_argument("--json", action="store_true", help="Print the machine-readable JSON summary only.")
    parser.add_argument("--out", default=None, help="Also write the JSON summary to this path.")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be >= 1")
    if args.duration <= 0:
        parser.error("--duration must be positive")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())

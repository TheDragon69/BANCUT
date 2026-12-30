#!/usr/bin/env python
"""In-process end-to-end smoke test for BANCUT (no network port needed).

Generates a synthetic 8-second clip + RU/EN SRT, uploads it through the real HTTP API,
configures an edited + clean + adult plan, renders all three variants.

    python scripts/smoke.py
    python scripts/smoke.py --provider placeholder --quality final --keep
    python scripts/smoke.py --video my_clip.mp4

Exit code 0 means every stage passed. By default the placeholder tone voice is used so the
run is deterministic and works offline; pass --provider sapi/auto to exercise a real engine.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def _wait_job(client, job_id: str, timeout: float = 240.0) -> dict:
    deadline = time.time() + timeout
    last: dict | None = None
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        res.raise_for_status()
        last = res.json()
        if last["status"] in ("done", "failed"):
            return last
        time.sleep(0.1)
    raise TimeoutError(f"job {job_id} did not finish within {timeout}s: {last}")


def _slot(project: dict, needle: str) -> dict:
    for slot in project["slots"]:
        if needle.lower() in slot["text"].lower():
            return slot
    raise LookupError(f"no slot containing {needle!r}; slots: {[s['text'] for s in project['slots']]}")


def run(args: argparse.Namespace) -> int:
    temp_owner = args.data_dir is None
    work = Path(args.data_dir).resolve() if args.data_dir else Path(tempfile.mkdtemp(prefix="bancut_smoke_"))
    data_dir = work / "data" if temp_owner else work
    # Must be set before importing app.config / app.main.
    os.environ["BANCUT_DATA_DIR"] = str(data_dir)
    os.environ.setdefault("BANCUT_WORKERS", "2")

    from fastapi.testclient import TestClient

    # Import after BANCUT_DATA_DIR is set: app.config reads it at import time.
    from app import asr, config, main  # noqa: E402
    from scripts.make_demo_clip import demo_srt, make_clip  # noqa: E402

    problems: list[str] = []
    client = TestClient(main.app)
    t_start = time.time()

    try:
        if args.video:
            video = Path(args.video).resolve()
            if not video.exists():
                print(f"ERROR: video not found: {video}")
                return 2
            srt = demo_srt(8.0)
        else:
            video = make_clip(work / "demo.mp4", duration=8.0, width=640, height=360, fps=25)
            srt = demo_srt(8.0)

        health = client.get("/api/health")
        print(f"health: {health.status_code} · providers: " + ", ".join(
            f"{name}={'up' if info.get('available') else 'down'}" for name, info in health.json()["providers"].items()
        ) + f" · asr={'on' if health.json()['asr']['available'] else 'off'}")

        # ---- upload + analyse
        res = client.post(
            "/api/projects",
            files={
                "file": (video.name, video.read_bytes(), "video/mp4"),
                "transcript": ("captions.srt", srt.encode("utf-8"), "text/plain"),
            },
            data={"title": "BANCUT smoke", "mode": "dub", "language_hint": "en"},
        )
        if res.status_code != 201:
            print(f"FAIL create project: {res.status_code} {res.text[:500]}")
            return 1
        body = res.json()
        pid = body["project"]["id"]
        job = _wait_job(client, body["job"]["id"])
        if job["status"] != "done":
            print(f"FAIL analyze job: {job.get('error')}")
            return 1
        project = client.get(f"/api/projects/{pid}").json()
        print(f"analyze: {len(project['detections'])} detection(s), {len(project['slots'])} slot(s), "
              f"{project['analysis']['total_ms']:.0f} ms · warnings={project['warnings']}")

        # ---- configure plan: dub + substitute + bleep
        res = client.patch(
            f"/api/projects/{pid}",
            json={
                "title": "Smoke demo",
                "tts_provider": args.provider,
            },
        )
        if res.status_code != 200:
            problems.append(f"patch project failed: {res.status_code} {res.text[:300]}")
            return 1
        project = res.json()
        s_en = _slot(project, "fucking")
        s_two = _slot(project, "bitch")
        s_ru = _slot(project, "хуйня")
        for slot_id, patch in (
            (s_en["id"], {"action": "dub", "dub_text": "really", "clean_action": "substitute", "clean_text": "fudge"}),
            (s_two["id"], {"clean_action": "bleep"}),
            (s_ru["id"], {"clean_action": "substitute", "clean_text": "ерунда"}),
        ):
            res = client.patch(f"/api/projects/{pid}/slots/{slot_id}", json=patch)
            if res.status_code != 200:
                problems.append(f"patch slot {slot_id} failed: {res.status_code} {res.text[:300]}")

        # ---- render all three variants
        renders: dict[str, dict] = {}
        for variant in ("edited", "clean", "adult"):
            t0 = time.time()
            res = client.post(
                f"/api/projects/{pid}/render",
                json={"variant": variant, "quality": args.quality, "container": "auto"},
            )
            if res.status_code != 202:
                problems.append(f"render {variant} rejected: {res.status_code} {res.text[:500]}")
                print(f"render {variant}: REJECTED {res.status_code} {res.text[:300]}")
                continue
            rbody = res.json()
            rid = rbody["render"]["id"]
            rjob = _wait_job(client, rbody["job"]["id"])
            record = client.get(f"/api/projects/{pid}/renders/{rid}").json()
            renders[variant] = record
            elapsed = (time.time() - t0) * 1000
            if rjob["status"] != "done" or record["status"] != "done":
                problems.append(f"render {variant} failed: {record.get('error') or rjob.get('error')}")
                print(f"render {variant}: FAILED · {record.get('error') or rjob.get('error')}")
                continue
            qc = record["qc"]
            check_line = " ".join(f"{c['id']}={c['status']}" for c in qc["checks"])
            print(f"render {variant}: {qc['overall'].upper()} in {elapsed:.0f} ms · {check_line}")
            if qc["overall"] == "fail":
                failures = [f"{c['id']}: {c['detail']}" for c in qc["checks"] if c["status"] == "fail"]
                problems.append(f"{variant} QC failed: {failures}")
            for kind, rel in record["outputs"].items():
                if rel and not (config.PROJECTS_DIR / pid / rel).exists():
                    problems.append(f"{variant}: missing output file {rel}")

        # ---- output assertions
        if "clean" in renders:
            clean = renders["clean"]
            dl = client.get(f"/api/projects/{pid}/renders/{clean['id']}/download/srt")
            clean_srt = dl.text.lower() if dl.status_code == 200 else ""
            leaked = [term for term in ("fucking", "bitch", "asshole", "хуйня") if term in clean_srt]
            if dl.status_code != 200 or not clean_srt or leaked:
                problems.append(f"clean captions check failed (status={dl.status_code}, leaked={leaked})")
            else:
                print("clean captions: no flagged terms remain")
        if "edited" in renders:
            ed = renders["edited"]
            dl = client.get(f"/api/projects/{pid}/renders/{ed['id']}/download/srt")
            if dl.status_code != 200 or "really" not in dl.text:
                problems.append("edited captions do not contain the dubbed replacement")
            if any(not ed["outputs"].get(k) for k in ("mix", "stem_original", "stem_inserts")):
                problems.append("edited render is missing audio stems or mix")
        if "adult" in renders:
            ad = renders["adult"]
            if any(ad["outputs"].get(k) for k in ("mix", "stem_original", "stem_inserts")):
                problems.append("adult render should not contain edited audio outputs")
            dl = client.get(f"/api/projects/{pid}/renders/{ad['id']}/download/srt")
            if dl.status_code != 200 or "fucking" not in dl.text.lower():
                problems.append("adult captions should keep the original wording")
            checks = {c["id"]: c for c in ad["qc"]["checks"]}
            if checks.get("audio_stream", {}).get("status") != "pass":
                problems.append("adult render did not copy the original audio stream")

        final = client.get(f"/api/projects/{pid}").json()
        print(f"final status: {final['status']} · "
              f"renders={[(r['variant'], r['status']) for r in final['renders']]}")
        if final["status"] != "rendered":
            problems.append(f"project status is {final['status']}, expected 'rendered'")
        print("cache:", json.dumps(client.get("/api/cache/stats").json(), sort_keys=True))
        print(f"asr available: {asr.asr_available()} · total: {time.time() - t_start:.1f}s")

        if problems:
            print("\nSMOKE FAILED:")
            for item in problems:
                print(f"  - {item}")
            return 1
        print("\nSMOKE PASSED")
        return 0
    finally:
        if temp_owner and not args.keep:
            shutil.rmtree(work, ignore_errors=True)
        elif temp_owner:
            print(f"kept data directory: {data_dir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BANCUT end-to-end smoke test.")
    parser.add_argument("--data-dir", default=None, help="Use this data directory (kept after the run).")
    parser.add_argument("--provider", choices=["placeholder", "sapi", "auto"], default="placeholder",
                        help="TTS provider for the plan (default: placeholder, offline-safe).")
    parser.add_argument("--quality", choices=["draft", "final"], default="final", help="Render quality (default: final).")
    parser.add_argument("--video", default=None, help="Use an existing video instead of generating a demo clip.")
    parser.add_argument("--keep", action="store_true", help="Keep the temporary data directory and demo clip.")
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())

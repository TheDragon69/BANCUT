"""Local streaming benchmark with real recognition. Use an isolated library."""
import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def monitor(stop, samples):
    try:
        import psutil
    except ImportError:
        return
    process = psutil.Process()
    gpu = shutil.which("nvidia-smi")
    while not stop.wait(2):
        processes = [process, *process.children(recursive=True)]
        try:
            rss = sum(p.memory_info().rss for p in processes)
            samples["max_rss_mb"] = max(samples.get("max_rss_mb", 0), rss >> 20)
            samples["cpu_samples"].append(psutil.cpu_percent())
            if gpu:
                value = subprocess.check_output(
                    [gpu, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=5,
                )
                samples["max_system_vram_mb"] = max(samples.get("max_system_vram_mb", 0), int(value.splitlines()[0]))
        except (psutil.Error, OSError, subprocess.SubprocessError, ValueError):
            continue


def benchmark(client, args):
    def wait(job):
        message = None
        while job["status"] in ("running", "queued"):
            if message != job["message"]:
                message = job["message"]
                print(time.strftime("%H:%M:%S"), job["progress"], message, flush=True)
            time.sleep(1)
            job = client.get("/api/jobs/" + job["id"]).raise_for_status().json()
        if job["status"] != "done":
            raise RuntimeError(job["error"] or job["status"])
        return job["result"]

    for i in range(args.runs):
        t = time.perf_counter()
        size = args.video.stat().st_size
        with args.video.open("rb") as stream:
            response = client.post("/api/projects/video", params={"filename": args.video.name,
                                   "language_hint": args.language}, headers={"Content-Length": str(size)},
                                   content=iter(lambda: stream.read(1024 * 1024), b""))
        data = response.raise_for_status().json()
        base = "/api/projects/" + data["project"]["id"]
        print("run", i + 1, base, "import_s", round(time.perf_counter() - t, 3), flush=True)
        result = wait(data["job"])
        result.pop("source_hash", None)
        print(json.dumps(result), flush=True)
        if args.render:
            start = time.perf_counter()
            export = client.post(base + "/render", json={}).raise_for_status().json()
            wait(export["job"])
            record = client.get(base + "/renders/" + export["render"]["id"]).raise_for_status().json()
            print("export_s", round(time.perf_counter() - start, 3), record["qc"]["overall"],
                  record["qc"]["metrics"], flush=True)
        print("elapsed_s", round(time.perf_counter() - t, 3), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--language", choices=["ru", "en", "auto"], default="auto")
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--output", type=Path, help="New directory for retaining the test library")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="bancut-stream-") as temp, socket.socket() as sock:
        root = args.output or Path(temp) / "data"
        root.mkdir(parents=True, exist_ok=False)
        os.environ["BANCUT_DATA_DIR"] = str(root.resolve())
        from app.main import app
        from app import ffmpeg, jobs
        print(platform.platform(), platform.python_version(), ffmpeg.version(), flush=True)
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        stop = threading.Event()
        stats = {"cpu_samples": []}
        monitor_thread = threading.Thread(target=monitor, args=(stop, stats), daemon=True)
        monitor_thread.start()
        try:
            while not server.started and thread.is_alive():
                time.sleep(.1)
            with httpx.Client(headers=app.state.session.headers(), base_url=f"http://127.0.0.1:{sock.getsockname()[1]}", timeout=600, trust_env=False) as client:
                benchmark(client, args)
        finally:
            stop.set()
            server.should_exit = True
            thread.join()
            jobs.manager.shutdown()
            monitor_thread.join()
            cpu = stats.pop("cpu_samples")
            if cpu:
                stats["system_cpu_mean"] = round(sum(cpu) / len(cpu), 1)
            print(stats, "disk_bytes", sum(f.stat().st_size for f in root.rglob("*") if f.is_file()))


if __name__ == "__main__":
    main()

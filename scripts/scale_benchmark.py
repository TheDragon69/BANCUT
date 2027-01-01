"""Repeatable local timings for SQLite, transcript review and FFmpeg."""
import argparse
import json
import os
import statistics
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def database(root, runs):
    from app import db, main
    from app.models import Detection, MediaInfo, Project, RenderRecord, Slot
    # Include connection setup and commit in the writer critical section.
    lock, holds = db._lock, []

    class TimedLock:
        def __enter__(self):
            lock.acquire()
            self.start = time.perf_counter()

        def __exit__(self, *exc):
            holds.append((time.perf_counter() - self.start) * 1000)
            lock.release()

    db._lock = TimedLock()
    spans = 2400
    slots = [Slot(id=str(i), start=i * 9, end=i * 9 + .55, text="word", language="en",
                  detection_ids=[str(i)]) for i in range(spans)]
    detections = [Detection(id=s.id, start=s.start, end=s.end, text=s.text, lemma=s.text,
                            language="en", severity=2, confidence=1) for s in slots]
    p = Project(id="test", title="Six hours", slots=slots, detections=detections,
                source_filename="clip.mp4", source_path="source.mp4",
                media=MediaInfo(duration=21600, has_video=True, video_codec="h264"),
                status="review", created_at=db.now_iso(), updated_at=db.now_iso())
    record = RenderRecord(id="r_one", variant="clean", quality="final", container="mp4",
                          created_at=db.now_iso(), status="done")
    print("legacy document bytes", len(p.model_dump_json().encode()))
    for count in range(1, 101):
        p.id = f"p_{count}"
        folder = root / "projects" / p.id
        folder.mkdir(parents=True)
        (folder / p.source_path).touch()
        db.save_project(p)
        db.update_render(p.id, record)
        if count not in (1, 10, 100):
            continue
        def write():
            record.progress += .001
            db.update_render(p.id, record)

        for name, operation in (("list", main.list_projects), ("open", lambda: main.get_project(p.id, compact=True)),
                                ("source", lambda: main.get_source(p.id)), ("write", write)):
            times = []
            holds.clear()
            for _ in range(runs):
                start = time.perf_counter()
                operation()
                times.append(1000 * (time.perf_counter() - start))
            print(count, name, "p50/p95 ms", np.percentile(times, [50, 95]).round(2).tolist(), flush=True)
            if holds:
                print(count, "writer lock p50/p95 ms", np.percentile(holds, [50, 95]).round(2).tolist(), flush=True)
    db._lock = lock


def timeline(root, runs):
    """Measure review operations independently of media decoding and model inference."""
    from app import captions, db, ffmpeg, planner, previews, profanity, transcripts
    from app.models import Cue, Project

    cues = []
    for i in range(7200):
        text = "the next part is here" if i % 2 else "вот и наша новая глава"
        if i % 12 == 0:
            text = "the next damn part starts"
        cues.append(Cue(id=i, start=i * 3, end=i * 3 + 2.8, text=text))
    transcript = transcripts.finalize(cues, [], "srt")
    words = transcripts.load_words(transcript)
    hits = profanity.detect_words(words)
    project = Project(id="timeline", title="Six hours", source_filename="clip.mp4",
                      source_path="source.mp4", created_at="", updated_at="", detections=hits,
                      slots=planner.plan_slots(hits, words, cues))
    db.init_db()
    db.save_project(project)
    folder = root / "projects" / project.id
    folder.mkdir()
    (folder / "transcript.json").write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
    key = previews.revision(project.id, "transcript")
    peaks = root / "test.peaks.bin"
    rng = np.random.default_rng(42)
    rng.integers(0, 32769, 2160000, dtype="<u2").tofile(peaks)
    audio = root / "analysis.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        for _ in range(10):
            stream.writeframes(rng.integers(-32768, 32768, 16000 * 60, dtype="<i2").tobytes())
    print(len(words), "words,", len(hits), "detections,", len(cues), "cues")
    previews.page(key, 0, 60, None, "ГЛАВА")
    for label, fn in (
        ("detect", lambda: profanity.detect_words(words)),
        ("plan", lambda: planner.plan_slots(hits, words, cues)),
        ("plan without cues (120 hits)", lambda: planner.plan_slots(hits[:120], words, [])),
        ("clean captions", lambda: captions.caption_cues(project, transcript, "clean")),
        ("20 more search pages", lambda: [previews.page(key, i * 60, 60, None, "ГЛАВА") for i in range(1, 21)]),
        ("build waveform (10 min)", lambda: ffmpeg.analysis_waveform(audio)),
        ("waveform (4096 buckets)", lambda: ffmpeg.waveform_range(peaks, 0, 21600, 4096)),
    ):
        times = []
        for _ in range(runs):
            start = time.perf_counter()
            fn()
            times.append((time.perf_counter() - start) * 1000)
        print(label, "median ms", round(statistics.median(times), 3), flush=True)


def audio(root, runs):
    from app import ffmpeg, render
    from app.models import Project, Slot
    p = Project(id="audio", title="audio", source_filename="x", source_path="x",
                created_at="", updated_at="")
    sample = ["-f", "lavfi", "-i", "sine=r=48000:d=120,pan=stereo|c0=c0|c1=c0"]
    null = ["-f", "null", "-"]
    track = root / "test.wav"
    def bench(label, fn):
        values = []
        for _ in range(runs):
            start = time.perf_counter()
            fn()
            values.append(time.perf_counter() - start)
        print(label, round(statistics.median(values), 3), "s", flush=True)

    bench("PCM write", lambda: ffmpeg.ffmpeg(sample + ["-rf64", "auto", str(track)]))
    bench("normalize", lambda: ffmpeg.ffmpeg(sample + ["-af", "loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000"] + null))
    bench("encode", lambda: ffmpeg.ffmpeg(sample + ["-c:a", "aac", "-b:a", "192k"] + null))
    bench("scan", lambda: ffmpeg.measure_loudness(track))
    for count in [6, 600]:
        p.slots = [Slot(id=str(i), start=i*120/count, end=i*120/count+.18, text="word", language="en")
                   for i in range(count)]
        edits = render._build_edits(p, "clean")
        graph = root / "reference.txt"
        graph.write_text("[0:a]asetnsamples=n=48:p=0,volume=volume='" + render._clean_envelope(p, edits)
                         + "':eval=frame[out]", encoding="utf-8")
        flag = "-filter_complex_script" if "version 6." in ffmpeg.version() else "-/filter_complex"
        bench(f"reference {count}", lambda: ffmpeg.ffmpeg(sample + [flag, str(graph),
                                                                    "-map", "[out]"] + null))
        args = sample + ["-f", "f32le", "-ar", "48000", "-ac", "1", "-i", "pipe:0",
                         "-filter_complex", "[1:a]pan=stereo|c0=c0|c1=c0[g];[0:a][g]amultiply[out]",
                         "-map", "[out]"] + null
        bench(f"blocks {count}", lambda: ffmpeg.ffmpeg(args, blocks=render._gain_blocks(p, edits)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audio", action="store_true")
    mode.add_argument("--timeline", action="store_true")
    parser.add_argument("--runs", type=int)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="bancut-scale-") as directory:
        os.environ["BANCUT_DATA_DIR"] = directory
        if args.timeline:
            timeline(Path(directory), args.runs or 5)
        elif args.audio:
            audio(Path(directory), args.runs or 3)
        else:
            database(Path(directory), args.runs or 30)

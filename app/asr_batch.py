"""Coalesce compatible CTranslate2 calls from independent Whisper windows."""
from __future__ import annotations

import copy
import logging
from concurrent.futures import Future, ThreadPoolExecutor
from queue import SimpleQueue

import numpy as np


_log = logging.getLogger(__name__)


class _Decoder:
    """Keep faster-whisper's per-window prompts, alignment, VAD and retry loop."""

    def __init__(self, backend):
        self.backend = backend
        self.events = SimpleQueue()
        self.disabled = False

    def __getattr__(self, name):
        return getattr(self.backend, name)

    def generate(self, features, prompts, **options):
        reply = Future()
        self.events.put((reply, features, prompts, options))
        return reply.result()

    def dispatch(self, requests):
        # CTranslate2 requires the start-of-transcript token at the same
        # position. Never truncate history or pad a shorter prompt to fit.
        groups = []
        for request in requests:
            _, features, prompts, options = request
            for group in groups:
                _, first, previous, other = group[0]
                if (len(prompts) == len(previous) == 1 and len(prompts[0]) == len(previous[0])
                        and features.shape == first.shape and options == other):
                    group.append(request)
                    break
            else:
                groups.append([request])

        for group in groups:
            if len(group) > 1 and not self.disabled:
                try:
                    import ctranslate2 as ct

                    arrays = [np.asarray(row[1].to_device(ct.Device.cpu)) for row in group]
                    batch = ct.StorageView.from_array(np.concatenate(arrays))
                    results = self.backend.generate(batch, [row[2][0] for row in group], **group[0][3])
                    if len(results) != len(group):
                        raise ValueError("Incomplete batched Whisper result")
                except (RuntimeError, ValueError, OSError, TypeError, AttributeError) as exc:
                    _log.warning("Retrying Whisper requests separately: %s", exc)
                    self.disabled = True
                else:
                    for row, result in zip(group, results):
                        row[0].set_result([result])
                    continue
            for reply, features, prompts, options in group:
                try:
                    reply.set_result(self.backend.generate(features, prompts, **options))
                except Exception as exc:
                    reply.set_exception(exc)


def decode(model, windows, width, options, check_stop, report):
    """Yield finished windows in completion order, with at most width in memory."""
    # Only the local copy sees this dispatcher. In particular a CPU retry or a
    # trailing-language check must never have to wait for this same dispatcher.
    local = copy.copy(model)
    decoder = local.model = _Decoder(model.model)

    positions = {}

    def recognize(index, window):
        samples, offset, start, end, _ = window
        segments, info = local.transcribe(samples, **options)
        rows = []
        for segment in segments:
            rows.append(segment)
            # Segment timestamps include the window's overlap and VAD gaps.
            elapsed = offset + segment.end - start
            positions[index] = min(1.0, max(0.0, elapsed / (end - start)))
        return rows, info, "cuda"

    pending = {}
    requests = []
    with ThreadPoolExecutor(width, thread_name_prefix="bancut-whisper") as pool:
        try:
            while True:
                while len(pending) < width and not decoder.disabled:
                    item = next(windows, None)
                    if item is None:
                        break
                    index, window = item
                    if not isinstance(window, tuple):  # restored checkpoint
                        positions[index] = 1.0
                        yield index, window, None
                        continue
                    positions[index] = 0.0
                    future = pool.submit(recognize, index, window)
                    pending[future] = item
                    future.add_done_callback(decoder.events.put)
                if not pending:
                    break
                # Each worker either asks for generation or finishes. Process
                # one round together, then refill slots freed by shorter windows.
                for _ in range(len(pending)):
                    event = decoder.events.get()
                    if isinstance(event, Future):
                        index, window = pending.pop(event)
                        try:
                            result = event.result()
                        except (RuntimeError, ValueError, OSError, TypeError, AttributeError) as exc:
                            _log.warning("Retrying Whisper window %s sequentially: %s", index, exc)
                            decoder.disabled = True
                            result = None
                        yield index, window, result
                        positions[index] = 1.0
                    else:
                        requests.append(event)
                if check_stop:
                    check_stop()
                # All workers are now waiting or finished. Only the coordinator
                # reports progress, including work inside unfinished windows.
                report(sum(positions.values()))
                decoder.dispatch(requests)
                requests.clear()
        finally:
            # Release every blocked producer before joining the pool, including
            # when a pause, checkpoint write or input read interrupts a round.
            for reply, *_ in requests:
                reply.cancel()
            while pending:
                event = decoder.events.get()
                if isinstance(event, Future):
                    pending.pop(event)
                else:
                    event[0].cancel()
    for index, window in windows:
        yield index, window, None

"""Seekable reader for RIFF/RF64 PCM files produced by FFmpeg."""
import struct
import wave
from contextlib import contextmanager


@contextmanager
def open_pcm(path):
    with open(path, "rb") as f:
        if f.read(4) == b"RF64":
            yield RF64(f)
        else:
            f.seek(0)
            with wave.open(f, "rb") as reader:
                yield reader


class RF64:
    def __init__(self, stream):
        self.stream = stream
        stream.seek(8)
        if stream.read(4) != b"WAVE":
            raise ValueError("Invalid RF64 header")
        size = align = None
        while True:
            name, length = struct.unpack("<4sI", stream.read(8))
            pos = stream.tell()
            if name == b"ds64" and length >= 28:
                _, size = struct.unpack("<QQ", stream.read(16))
            if name == b"fmt " and length >= 16:
                fmt, self.channels, self.rate, _, align, bits = struct.unpack("<HHIIHH", stream.read(16))
                if fmt == 65534 and length >= 40:
                    stream.seek(pos + 24)
                    fmt = struct.unpack("<H", stream.read(2))[0]
                if fmt != 1 or bits != 16 or not self.rate or not align or align != self.channels * 2:
                    raise ValueError("Expected RF64 PCM16 audio")
            if name == b"data":
                if not align or size is None or size % align or pos + size > stream.seek(0, 2):
                    raise ValueError("Incomplete RF64 audio")
                self.start, self.frames, self.align = pos, size // align, align
                self.setpos(0)
                return
            stream.seek(pos + length + (length & 1))

    def getnframes(self):
        return self.frames

    def getframerate(self):
        return self.rate

    def getnchannels(self):
        return self.channels

    def getsampwidth(self):
        return 2

    def setpos(self, index):
        if not 0 <= index <= self.frames:
            raise ValueError("Invalid PCM offset")
        self.stream.seek(self.start + index * self.align)

    def readframes(self, count):
        available = self.start + self.frames * self.align - self.stream.tell()
        return self.stream.read(min(available, count * self.align))

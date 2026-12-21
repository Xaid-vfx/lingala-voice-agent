"""Two-source headphone monitor. Caller audio is never taken from a microphone."""

from collections import deque
from threading import Lock

import numpy as np
import sounddevice as sd


class AudioMonitor:
    def __init__(self, device=None, muted=False):
        self.muted = muted
        self.lock = Lock()
        self.buffers = {"caller": deque(), "agent": deque()}
        self.offsets = {"caller": 0, "agent": 0}
        self.dropped_blocks = 0
        self.underflows = 0
        self.frames_played = {"caller": 0, "agent": 0}
        self.stream = None
        if not muted:
            self.stream = sd.OutputStream(
                device=device, samplerate=16000, channels=1, dtype="float32",
                blocksize=320, latency="low", callback=self.callback,
            )
            self.device_name = sd.query_devices(self.stream.device)["name"]
            self.stream.start()
        else:
            self.device_name = "muted"

    def push(self, who, pcm):
        if self.muted:
            return
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        with self.lock:
            queue = self.buffers[who]
            # At most ~200 ms of sound is queued. Do not replay a stale backlog.
            if sum(len(x) for x in queue) > 3200:
                queue.clear()
                self.offsets[who] = 0
                self.dropped_blocks += 1
            queue.append(samples)

    def callback(self, outdata, frames, timing, status):
        outdata.fill(0)
        if status.output_underflow:
            self.underflows += 1
        with self.lock:
            for who, queue in self.buffers.items():
                position = 0
                while queue and position < frames:
                    offset = self.offsets[who]
                    count = min(len(queue[0]) - offset, frames - position)
                    outdata[position:position+count, 0] += queue[0][offset:offset+count] * 0.65
                    self.frames_played[who] += count
                    position += count
                    offset += count
                    if offset == len(queue[0]):
                        queue.popleft()
                        offset = 0
                    self.offsets[who] = offset
        np.clip(outdata, -1, 1, out=outdata)

    def close(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()

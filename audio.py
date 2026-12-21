"""A single microphone stream, with in-memory audio only."""
from math import gcd
from threading import Event, Lock

import numpy as np
import sounddevice as sd

RATE = 16_000
DEVICE_HELP = (
    "Select a working input in System Settings → Sound → Input, "
    "then quit and reopen DictaFern."
)
MIC_HELP = (
    "Enable your terminal or launcher in System Settings → Privacy & Security "
    "→ Microphone, then restart it."
)


def check_microphone():
    from AVFoundation import (
        AVCaptureDevice, AVMediaTypeAudio, AVAuthorizationStatusAuthorized,
        AVAuthorizationStatusNotDetermined,
    )

    status = AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio)
    if status == AVAuthorizationStatusNotDetermined:
        answered = Event()
        AVCaptureDevice.requestAccessForMediaType_completionHandler_(
            AVMediaTypeAudio, lambda granted: answered.set()
        )
        answered.wait(90)
    if AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio) != AVAuthorizationStatusAuthorized:
        raise PermissionError(MIC_HELP)


class Recorder:
    def __init__(self):
        self._lock = Lock()
        self._chunks = []
        self._stream = None

    def start(self):
        with self._lock:
            if self._stream is not None:
                raise RuntimeError("Already recording")
            chunks = []

            def capture(data, frames, timing, status):
                # Only PortAudio writes until stop() joins the callback.
                chunks.append(data[:, 0].copy())

            for attempt in range(2):
                try:
                    device = sd.query_devices(kind="input")
                    rate = round(device["default_samplerate"])
                    stream = sd.InputStream(device=device["index"], samplerate=rate,
                                            channels=1, dtype="float32", callback=capture)
                    try:
                        stream.start()
                    except Exception:
                        stream.close()
                        raise
                    break
                except sd.PortAudioError:
                    if attempt:
                        raise
                    # PortAudio caches device IDs. Refresh after a route change.
                    # DictaFern owns the only stream and it is closed at this point.
                    chunks.clear()
                    sd._terminate()
                    sd._initialize()
            self._rate = rate
            self._stream = stream
            self._chunks = chunks

    def stop(self):
        with self._lock:
            stream, self._stream = self._stream, None
            chunks, self._chunks = self._chunks, []
            if stream is None:
                return np.empty(0, dtype=np.float32)
            rate = self._rate
            try:
                stream.stop()
            finally:
                stream.close()
        if not chunks:
            return np.empty(0, dtype=np.float32)
        samples = np.concatenate(chunks)
        if rate == RATE:
            return samples
        from scipy.signal import resample_poly

        factor = gcd(RATE, rate)
        return resample_poly(samples, RATE // factor, rate // factor).astype(np.float32, copy=False)

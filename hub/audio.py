"""PCM helpers: WAV wrapping and resampling for the Charm's 16 kHz mono format."""
import io
import wave

import numpy as np


def pcm_to_wav(pcm: bytes, rate: int) -> bytes:
    """Wrap 16-bit mono PCM in a WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def resample(pcm: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linear-interpolation resample of 16-bit mono PCM. Good enough for speech."""
    if src_rate == dst_rate or not pcm:
        return pcm
    src = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    n_out = int(len(src) * dst_rate / src_rate)
    x_out = np.linspace(0, len(src) - 1, n_out)
    out = np.interp(x_out, np.arange(len(src)), src)
    return np.clip(out, -32768, 32767).astype("<i2").tobytes()


def chunks(data: bytes, size: int):
    for i in range(0, len(data), size):
        yield data[i : i + size]

"""Render cached takes with the same dependencies as ComfyUI's audio nodes."""
from io import BytesIO
import struct
import wave

import av
import numpy as np
from scipy import signal

from . import dsp
from .dsp import SR


class SilentTake(ValueError):
    """A valid WAV without enough signal to render."""


def trim_silence(x, *, check_tail=False):
    # Keep enough headroom for quiet consonants, even on a very soft reference.
    envelope = signal.fftconvolve(x*x, np.ones(882)/882, mode="same")
    active = np.flatnonzero(envelope > max(10**(-64/10), envelope.max()*1e-5))
    if not active.size:
        raise SilentTake("合成结果只有静音。")
    if check_tail and len(x) - active[-1] > 1.5 * SR:
        raise SilentTake("合并段的尾部静音超过 1.5 秒。")
    return x[max(0, active[0]-round(.052*SR)):active[-1]+round(.09*SR)]


def read_pcm(clip):
    if not clip:
        return np.empty(0, dtype=float)
    with wave.open(BytesIO(clip), "rb") as f:
        if f.getnchannels() != 1 or f.getsampwidth() != 2 or f.getframerate() != SR:
            raise ValueError("需要 44.1 kHz、16 位单声道的 Drama-3 输出。")
        return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(float) / 32768


def active_pcm(x, trim=True, *, check_tail=False):
    if not len(x) or np.max(np.abs(x)) < .001:
        raise SilentTake("合成结果为空或接近静音。")
    # Even an untrimmed take needs more than an isolated peak above the noise floor.
    active = trim_silence(x, check_tail=check_tail)
    return active if trim else x


def decode_take(clip, trim=True, *, check_tail=False):
    return active_pcm(read_pcm(clip), trim, check_tail=check_tail)


def join_takes(clips, max_seconds):
    """Keep a recovered group on one ear, with a small pause between its lines."""
    parts = []
    for clip in clips:
        x = decode_take(clip)
        if parts:
            parts.append(np.zeros(round(.18 * SR)))
        parts.append(x)
    if sum(map(len, parts)) > max_seconds * SR:
        raise RecoveryTooLong("分句重试后超过单段上限。")
    buf = BytesIO()
    with wave.open(buf, "wb") as f:
        f.setparams((1, 2, SR, 0, "NONE", ""))
        f.writeframes(np.rint(np.concatenate(parts) * 32768).astype("<i2").tobytes())
    return buf.getvalue()


class RecoveryTooLong(ValueError):
    """Keep the original merged take instead of replacing it."""


def tempo_pitch(x, speed, pitch):
    if speed == 1 and pitch == 0:
        return x
    rate = round(SR*2**(pitch/12))
    tempo = speed*SR/rate
    steps = [tempo] if .5 <= tempo <= 2 else [tempo**.5] * 2
    graph = av.filter.Graph()
    src = graph.add_abuffer(sample_rate=rate, format="flt", layout="mono")
    sink = graph.add("abuffersink")
    graph.link_nodes(src, graph.add("aresample", str(SR)),
                     *(graph.add("atempo", str(t)) for t in steps),
                     graph.add("aformat", "sample_fmts=flt"), sink)
    graph.configure()
    padded = np.pad(x, (0, round(.12*SR))).astype(np.float32)
    frame = av.AudioFrame.from_ndarray(padded[None, :], format="flt", layout="mono")
    frame.sample_rate, frame.pts = rate, 0
    src.push(frame)
    src.push(None)
    chunks = []
    while True:
        try:
            chunks.append(sink.pull().to_ndarray().ravel())
        except av.error.EOFError:
            break
    return np.concatenate(chunks)[:round(len(x)/speed)].astype(float)


def trajectory(config, index):
    a, b = config["angle"], config["end_angle"]
    mode = config["mode"]
    if mode == 5:
        return a, b
    side = (1 if index % 2 == 0 else -1)
    sign = (side, -side, 1, -1, 0)[mode]
    return sign*abs(a), sign*abs(b)


def mix(clips, config, check_interrupt):
    parts = [np.zeros((round(.18*SR), 2))]
    for i, clip in enumerate(clips):
        check_interrupt()
        if i:
            parts.append(np.zeros((round(config["gap"]*SR), 2)))
        original = read_pcm(clip)
        a, b = trajectory(config, i)
        if not original.any():
            # Keep the elapsed time and ear index, including for an empty WAV.
            parts.append(np.zeros((round(len(original)/config["speed"]), 2)))
            continue
        try:
            x = active_pcm(original, config["trim"])
        except SilentTake:
            # Preserve quiet samples without normalizing the noise floor to speech level.
            x = tempo_pitch(original, config["speed"], config["pitch"])
            if x.size:
                y = dsp.spatialize(x, a, config["radius"], (b, config["end_radius"]))
                y *= min(1., np.max(np.abs(original))/max(np.max(np.abs(y)), 1e-12))
                parts.append(y)
            continue
        x = dsp.prepare_audio(x)
        if config["devoice"] and len(x) >= 1920:
            x = dsp.remove_tone(x, config["devoice"])
        x = tempo_pitch(x, config["speed"], config["pitch"])
        for buf, seconds in ((x, .026), (x[::-1], .028)):
            n = min(round(SR*seconds), len(x)//2)
            buf[:n] *= np.sin(np.linspace(0, np.pi/2, n))**2
        y = dsp.spatialize(x, a, config["radius"], (b, config["end_radius"]))
        rms = np.sqrt(np.mean(y*y, axis=0)).max()
        y *= min(dsp.gain(-27)/max(rms, 1e-12), .89/max(np.abs(y).max(), 1e-12))
        if rms > 0:
            y = dsp.process(y, -23.8, config["de_ess"])
        parts.append(y)
    parts.append(np.zeros((round(.45*SR), 2)))
    master = np.vstack(parts)
    if not np.isfinite(master).all():
        raise ValueError("渲染结果无效，请检查台词与参考音频。")
    master *= min(dsp.gain(3.1 + config["volume"]), .78/max(np.max(np.abs(master)), 1e-12))
    return np.rint(master * 32767).astype("<i2")


def save_wav(path, pcm, is_mimi):
    comment = "AI-generated Japanese speech. "
    if is_mimi:
        comment += "音声素材：あみたろの声素材工房（https://amitaro.net/） • "
    comment += "KU100 simulation, NF025: Johannes M. Arend, TH Köln, CC BY-SA 3.0"
    # RIFF LIST/INFO stores the source credit independently of the workflow.
    value = comment.encode("utf-8") + b"\0"
    info = b"INFOICMT" + struct.pack("<I", len(value)) + value + b"\0" * (len(value) % 2)
    with path.open("xb") as stream:
        with wave.open(stream, "wb") as wav:
            wav.setparams((2, 2, SR, 0, "NONE", ""))
            wav.writeframes(pcm.tobytes())
        stream.write(b"LIST" + struct.pack("<I", len(info)) + info)
        size = stream.tell() - 8
        stream.seek(4)
        stream.write(struct.pack("<I", size))

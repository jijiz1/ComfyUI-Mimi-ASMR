"""Local Drama-3 Japanese synthesis and KU100 stereo for ComfyUI."""
import hashlib
import logging
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4
import wave

import numpy as np
import torch

import comfy.model_management as mm
from comfy.utils import ProgressBar
from comfy_api.latest import ComfyExtension, io
import folder_paths

from . import preprocess, render

ROOT = Path(__file__).resolve().parent
SPEECH = ROOT / "bin/speech-vulkan.exe"
CPU = ROOT / "bin/speech-cpu.exe"
MODEL_FOLDER = "mimi_asmr"
DEFAULT_MODEL = "Drama-35B-A3B-Japanese-v3-small-IQ3_XXS.gguf"
MODEL_PAGE = "https://huggingface.co/StudioYebisu-ship-it/Drama-3-Japanese-speech-cpp-gguf/tree/main"
MODEL_HELP = (
    "手动任选一个 speech.cpp 模型，放入 ComfyUI/models/mimi_asmr 后刷新。03 沿用同一模型。\n"
    f"已实测  {DEFAULT_MODEL}（9.09 GiB）\n"
    "上游完整版  Drama-35B-A3B-Japanese-v3-Q4_K.gguf（20.82 GiB）\n"
    "上游完整版  Drama-35B-A3B-Japanese-v3-Q5_K.gguf（24.57 GiB）\n"
    f"完整版未在本插件实测。模型下载页  {MODEL_PAGE}"
)
NO_MODEL = "缺少模型 · 请查看提示或 README"
folder_paths.add_model_folder_path(MODEL_FOLDER, os.path.join(folder_paths.models_dir, MODEL_FOLDER))
if os.environ.get("MIMI_ASMR_ROOT"):
    folder_paths.add_model_folder_path(MODEL_FOLDER, os.path.join(os.environ["MIMI_ASMR_ROOT"], "models"))
local_folder = ROOT / "model_dir.txt"
if local_folder.is_file():
    for line in local_folder.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            folder_paths.add_model_folder_path(MODEL_FOLDER, line.strip())
folder_paths.folder_names_and_paths[MODEL_FOLDER][1].add(".gguf")

CATEGORY = "audio/Mimi ASMR"
MIMI_PCM = "e9af099f2baba88d15e0fbcf727e85aff37e8e1d23b4360816686d8c4a795914"
EXAMPLE = "明日のことは、明日、考えよう。\nそのまま、眠っていいよ。"
DEVICES = ["GPU · Vulkan", "混合 · 节省显存", "CPU"]
MODES = ["左起交替", "右起交替", "固定左耳", "固定右耳", "正前方", "自定义轨迹"]
SPLIT = ["按句号和换行", "仅按换行"]
Voice = io.Custom("MIMI_VOICE")
Takes = io.Custom("MIMI_TAKES")


def models():
    return [f for f in folder_paths.get_filename_list(MODEL_FOLDER)
            if f.lower().endswith(".gguf") and not f.lower().endswith((".voice.gguf", "-audiocpp.gguf"))]


def resolve_model(name):
    available = models()
    if not available:
        raise FileNotFoundError(MODEL_HELP)
    if name is None:
        name = DEFAULT_MODEL if DEFAULT_MODEL in available else available[0]
    if name not in available:
        raise ValueError("请在 02 的「模型」下拉框中重新选择本机已有的 Drama-3 GGUF。")
    model = Path(folder_paths.get_full_path_or_raise(MODEL_FOLDER, name))
    with model.open("rb") as f:
        header = f.read(1024 * 1024)
    if not header.startswith(b"GGUF") or b"general.architecture\x08\0\0\0\x06\0\0\0\0\0\0\0drama3" not in header:
        raise ValueError(f"{name} 不是 speech.cpp 的 Drama-3 GGUF，请检查模型类型或文件完整性。")
    return model, b"drama3.small.silence_codes" in header


def run(command, stage, pause_frames=24, *, single_row=False):
    if not Path(command[0]).is_file():
        raise FileNotFoundError(f"找不到 {command[0]}，请检查 Mimi 的本机路径设置。")
    env = dict(os.environ, GGML_VK_DISABLE_F16="1", GGML_VK_DISABLE_COOPMAT="1",
               GGML_VK_DISABLE_COOPMAT2="1", SPEECH_DRAMA3_MAX_PAUSE_FRAMES=str(pause_frames),
               SPEECH_DRAMA3_SINGLE_ROW="1" if single_row else "0")
    mm.throw_exception_if_processing_interrupted()
    with subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            while True:
                try:
                    log, _ = proc.communicate(timeout=.4)
                    break
                except subprocess.TimeoutExpired:
                    mm.throw_exception_if_processing_interrupted()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    if proc.returncode == 3 and command[1] == "tts":
        output = Path(command[command.index("-o") + 1])
        if output.is_file() and output.stat().st_size >= 44:
            logging.warning("[Mimi] %s达到时长上限，保留已生成的音频。", stage)
            return
        raise ValueError(f"{stage}达到时长上限。请拆短台词或提高「单段上限」。")
    if proc.returncode == 0xC0000135 and command[0] == SPEECH:
        raise RuntimeError("无法加载 Vulkan 运行库，请更新显卡驱动，或在 03 选择 CPU。")
    if proc.returncode:
        raise RuntimeError(f"{stage}失败 ({proc.returncode})\n{log.decode('utf-8', 'replace')[-1200:]}")


class MimiVoice(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        choices = models() or [NO_MODEL]
        default = DEFAULT_MODEL if DEFAULT_MODEL in choices else choices[0]
        return io.Schema(
            node_id="MimiASMRVoice", display_name="Mimi · 模型与参考音色", category=CATEGORY,
            description="连接加载音频，填入录音里实际说的日文。\n" + MODEL_HELP,
            inputs=[
                io.Audio.Input("reference", display_name="参考音频"),
                io.String.Input("transcript", display_name="参考录音原文", multiline=True,
                                dynamic_prompts=False, default="", placeholder="填写参考录音中的日文原文",
                                tooltip="换录音时同步修改。若截取片段，只填片段对应的原文。"),
                io.Float.Input("start", display_name="开始位置（秒）", default=0, min=0, max=86400, step=.1),
                io.Float.Input("duration", display_name="参考时长（秒）", default=0, min=0, max=86400, step=.1,
                               tooltip="0 表示取到结尾。建议用约 5–12 秒的干净单人录音。"),
                io.Combo.Input("model_name", display_name="模型", options=choices, default=default, optional=True,
                               tooltip=MODEL_HELP),
            ], outputs=[Voice.Output(display_name="音色")])

    @classmethod
    def execute(cls, reference, transcript, start, duration, model_name=None):
        model, has_silence_codes = resolve_model(model_name)
        words = "".join(transcript.splitlines()).strip()
        if not words:
            raise ValueError("请填写参考音频对应的日文原文。")
        samples, sr = reference["waveform"], int(reference["sample_rate"])
        if samples.shape[0] != 1:
            raise ValueError("每次请接入一段参考音频。")
        lo = round(start * sr)
        hi = lo + round(duration * sr) if duration else None
        mono = samples[0, :, lo:hi].detach().float().cpu().mean(0).numpy()
        if not mono.size or not np.isfinite(mono).all() or np.max(np.abs(mono)) < 1e-5:
            raise ValueError("参考片段为空或静音，请检查截取位置和参考录音。")
        pcm = np.clip(np.rint(mono * 32768), -32768, 32767).astype("<i2").tobytes()
        original = samples[0, 0].detach().float().cpu().numpy()
        is_mimi = (sr == 44100 and samples.shape[1] == 1 and len(original) == 353741
                   and hashlib.sha256(np.rint(original * 32768).astype("<i2")).hexdigest() == MIMI_PCM)
        with TemporaryDirectory(prefix="mimi_voice_") as tmp:
            ref, voice = Path(tmp) / "ref.wav", Path(tmp) / "ref.voice.gguf"
            with wave.open(str(ref), "wb") as f:
                f.setparams((1, 2, sr, 0, "NONE", ""))
                f.writeframes(pcm)
            run([CPU, "voice", model, ref, voice, "--transcript", words, "--threads", "10"], "参考音色编码")
            return io.NodeOutput((voice.read_bytes(), is_mimi, model, has_silence_codes))


def synthesize_take(command, directory, index, line, seed, pause_frames, *, retry=False, single_row=False):
    """Retry silence locally, keeping the numbering and seeds of later lines."""
    number = index + 1
    # A leading stage direction or a long ellipsis can swallow a short interjection.
    plain = re.sub(r"^(?:(?:\[[^\[\]\n]+\]|[…⋯]+|\.{3,})\s*)+", "", line)
    simplify = plain != line and any(ch.isalnum() for ch in plain)
    for attempt in range(3):
        fallback = attempt == 2 and simplify
        words = plain if fallback else line
        current = (seed + index + (0 if fallback else attempt)) & 0xFFFFFFFF
        if attempt:
            logging.warning("[Mimi] 第 %d 段静音，%s（种子 %d，重试 %d/2）。", number,
                            "去掉开头的提示或省略号后重试" if fallback else "保留原句重试",
                            current, attempt)
        raw = directory / f"{index}-{attempt}.wav"
        run([*command, "--seed", str(current), "-o", raw, "--", words],
            f"第 {number} 段合成", pause_frames, single_row=single_row)
        clip = raw.read_bytes()
        if not retry:
            return clip
        if not attempt:
            first = clip
        try:
            render.decode_take(clip)
        except render.SilentTake:
            continue
        return clip
    logging.info("[Mimi] 第 %d 段重试后仍为静音，保留首次输出。", number)
    return first


TAG = preprocess.TAG
BOUNDARY = re.compile(TAG + r"|[。！？!?]+[」』”’]*")
SHORT_DEFAULT = 3


def split_sentences(line):
    # A question mark in a direction is not the end of a spoken sentence.
    start = 0
    for token in BOUNDARY.finditer(line):
        if token[0][0] not in "[［":
            yield line[start:token.end()]
            start = token.end()
    yield line[start:]


def plan_groups(text, split, merge_short, mode="关闭", kana=False):
    if mode not in preprocess.MODES:
        raise ValueError("请选择有效的台词预处理模式。")
    reader = preprocess.local_reader() if kana else None
    if kana and reader is None:
        logging.warning("[Mimi] 没有可用的本地日语读音词典，将保留汉字。")
    lines = []
    can_append = False
    for row in text.splitlines():
        if not row.strip():
            can_append = False
            continue
        if mode != "关闭":
            row = preprocess.normalize_row(row, mode == "稳定优先")
        if split == SPLIT[1]:
            # Stable punctuation cleanup works per sentence, but the entire row
            # must remain one take, even for short lines and silence retries.
            spans = split_sentences(row) if mode == "稳定优先" else (row,)
            line = "".join(p for span in spans for p in
                           preprocess.prepare_part(span.strip(), mode, allow_split=False))
            if line:
                lines.append([preprocess.to_kana(line, reader) if reader is not None else line])
            continue
        for part in (p for sentence in split_sentences(row) for p in preprocess.prepare_part(sentence.strip(), mode)):
            if not part:
                continue
            count = preprocess.length(part)
            if reader is not None:
                part = preprocess.to_kana(part, reader)
            if can_append and 0 < count <= merge_short:
                lines[-1].append(part)
            else:
                lines.append([part])
            # A standalone event such as [吐息] should keep its own take.
            can_append = count > 0
    return lines


def group_text(parts):
    return "".join(part if i == 0 or parts[i-1][-1] in "、。，,！？!?…⋯.」』"
                   else "、" + part for i, part in enumerate(parts))


def synthesize_group(command, directory, index, parts, seed, pause_frames, max_seconds, retry=False,
                     single_row=False):
    merged = len(parts) > 1
    original = synthesize_take(command, directory, index, group_text(parts), seed,
                               pause_frames, retry=retry and not merged, single_row=single_row)
    if not retry or not merged:
        return original
    try:
        render.decode_take(original, check_tail=True)
        return original
    except render.SilentTake as exc:
        logging.warning("[Mimi] 第 %d 段：%s 分句重试后仍作为一段播放。", index+1, exc)
        # Use distinct output paths, even if a backend leaves an old WAV on disk.
        clips = []
        for j, part in enumerate(parts):
            work = directory / f"recover-{index}-{j}"
            work.mkdir()
            clips.append(synthesize_take(command, work, index, part, seed + 1 + j, pause_frames, retry=True))
        try:
            return render.join_takes(clips, max_seconds)
        except (render.SilentTake, render.RecoveryTooLong) as reason:
            logging.info("[Mimi] 第 %d 段保留首次合成结果。%s", index+1, reason)
            return original


class MimiSpeak(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MimiASMRSpeak", display_name="Mimi · 日语合成", category=CATEGORY,
            description="仅按换行时，每个非空行独立生成一段。按句号和换行时可合并短句。按最终段落递增种子、切换耳侧。",
            inputs=[
                Voice.Input("voice", display_name="音色"),
                io.String.Input("text", display_name="要生成的日语台词", multiline=True, dynamic_prompts=False,
                                default=EXAMPLE, tooltip="建议每行一句日语。默认直接输出，静音段也保留。"),
                io.Combo.Input("split", options=SPLIT, default=SPLIT[0], display_name="分段",
                               tooltip="仅按换行：一行一段，行内标点不分段，不跨行合并。长行请留足每段生成时长。"),
                io.Int.Input("seed", display_name="种子", default=307, min=0, max=0xFFFFFFFF,
                             control_after_generate=io.ControlAfterGenerate.fixed),
                io.Float.Input("temperature", display_name="温度", default=1., min=.1, max=2., step=.05,
                               tooltip="调低通常更稳定，调高会增加变化。"),
                io.Float.Input("top_p", display_name="Top P", default=.9, min=.01, max=1., step=.01),
                io.Int.Input("top_k", display_name="Top K", default=30, min=1, max=4097),
                io.Float.Input("max_seconds", display_name="单段上限（秒）", default=25, min=1, max=95, step=1),
                io.Int.Input("pause_frames", display_name="句内停顿上限（帧）", default=24, min=0, max=200,
                             tooltip="限带静音码的 small 模型。0 关闭限制。句间留白在 KU100 节点调。"),
                io.Combo.Input("device", options=DEVICES, default=DEVICES[0], display_name="推理设备"),
                io.Int.Input("merge_short", display_name="短句合并字数（0 关）", default=SHORT_DEFAULT,
                             min=0, max=12, step=1, optional=True,
                             tooltip="只对「按句号和换行」生效。0 关闭。忽略方括号提示、标点和空格。空行阻止合并。"),
                io.Boolean.Input("retry_silence", display_name="静音自动重试", default=False, optional=True,
                                 tooltip="默认关闭，保留第一次合成。开启后只重试静音或长尾静音段，重试无效仍保留首次结果。"),
                io.Combo.Input("text_mode", options=preprocess.MODES, default="关闭", optional=True,
                               display_name="台词预处理",
                               tooltip="轻度整理标点并保留情绪提示。稳定优先还会过滤不支持的提示、减少短句内停顿。仅按换行时均不拆长句。"),
                io.Boolean.Input("kana", display_name="汉字转假名（本地词典）", default=False, optional=True,
                                 tooltip="独立开关。使用已有的 Open JTalk 词典，找不到词典时保留汉字，不下载。"),
            ], outputs=[Takes.Output(display_name="分段干声"), io.String.Output(display_name="实际分段台词")])

    @classmethod
    def execute(cls, voice, text, split, seed, temperature, top_p, top_k, max_seconds, pause_frames, device,
                merge_short=SHORT_DEFAULT, retry_silence=False, text_mode="关闭", kana=False):
        if split not in SPLIT or device not in DEVICES:
            raise ValueError("请选择有效的分段方式和设备。")
        lines = plan_groups(text, split, merge_short, text_mode, kana)
        if not lines:
            raise ValueError("请填写要生成的日语台词。")
        speaker, is_mimi, model, has_silence_codes = voice
        if not has_silence_codes:
            pause_frames = 0
        exe = CPU if device == DEVICES[2] else SPEECH
        args = ["--device", "cpu" if device == DEVICES[2] else "Vulkan0"]
        if device == DEVICES[0]:
            args.append("--experts-on-cpu=false")
            gpu = mm.get_torch_device()
            if gpu.type == "cuda":
                mm.free_memory(model.stat().st_size + 3 * 1024**3, gpu)
                mm.soft_empty_cache()
        progress = ProgressBar(len(lines))
        clips = []
        with TemporaryDirectory(prefix="mimi_tts_") as tmp:
            v = Path(tmp) / "speaker.voice.gguf"
            v.write_bytes(speaker)
            command = [exe, "tts", model, *args, "--threads", "12", "--add-voice", f"v={v}",
                       "--voice", "v", "--max-seconds", str(max_seconds), "--temperature", str(temperature),
                       "--top-p", str(top_p), "--top-k", str(top_k)]
            for i, parts in enumerate(lines):
                clips.append(synthesize_group(command, Path(tmp), i, parts, seed, pause_frames, max_seconds,
                                              retry=retry_silence, single_row=split == SPLIT[1]))
                progress.update(1)
        return io.NodeOutput((clips, is_mimi), "\n".join(group_text(parts) for parts in lines))


class MimiKU100(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MimiASMRKU100", display_name="Mimi · KU100 贴耳与导出", category=CATEGORY,
            description="自然轻语，默认不叠加呼吸。距离从头部中心算，25 cm 为实测基准，近距离为模拟。",
            inputs=[
                Takes.Input("takes", display_name="分段干声"),
                io.Combo.Input("mode", display_name="声场", options=MODES, default=MODES[0],
                               tooltip="交替模式在段落之间换耳。自定义轨迹按有符号角度移动。"),
                io.Float.Input("radius", display_name="起始距离（cm）", default=16, min=12, max=25, step=.1),
                io.Float.Input("end_radius", display_name="结束距离（cm）", default=13.8, min=12, max=25, step=.1),
                io.Int.Input("angle", display_name="起始角度（°）", default=76, min=-180, max=180,
                             tooltip="正前方为 0°，左耳 +90°，右耳 −90°。固定和交替模式自动控制正负。"),
                io.Int.Input("end_angle", display_name="结束角度（°）", default=88, min=-180, max=180,
                             tooltip="起止距离和角度分别设为相同值即可静止。"),
                io.Float.Input("gap", display_name="段间留白（秒）", default=.8, min=0, max=15, step=.05),
                io.Float.Input("speed", display_name="语速倍率", default=1., min=.65, max=1.5, step=.01,
                               tooltip="相对 Mimi 轻语的速度。1.0 保留原处理。"),
                io.Float.Input("pitch", display_name="音高（半音）", default=0, min=-6, max=6, step=.1),
                io.Float.Input("volume", display_name="音量（dB）", default=0, min=-24, max=9, step=.5,
                               tooltip="整体增益，峰值限制在约 −2.2 dBFS。"),
                io.Float.Input("de_ess", display_name="齿音抑制", default=1., min=0, max=2, step=.05),
                io.Float.Input("devoice", display_name="弱化有声成分", default=0, min=0, max=1, step=.05,
                               tooltip="只削弱周期性谐波。0 保留 Mimi 的自然气声，不添加噪声。"),
                io.Boolean.Input("trim", display_name="修剪首尾静音", default=True),
                io.Boolean.Input("save_wav", display_name="保存 WAV", default=True,
                                 tooltip="自动写入 ComfyUI 输出目录的 Mimi-ASMR 文件夹。"),
            ], outputs=[io.Audio.Output(display_name="双耳音频")], is_output_node=True)

    @classmethod
    def execute(cls, takes, mode, radius, end_radius, angle, end_angle, gap, speed, pitch, volume,
                de_ess, devoice, trim, save_wav):
        clips, is_mimi = takes
        settings = dict(mode=MODES.index(mode), radius=radius, end_radius=end_radius,
                        angle=angle, end_angle=end_angle, gap=gap, speed=speed, pitch=pitch,
                        volume=volume, de_ess=de_ess, devoice=devoice, trim=trim)
        pcm = render.mix(clips, settings, mm.throw_exception_if_processing_interrupted)
        waveform = torch.from_numpy(pcm.T.astype(np.float32) / 32768.).unsqueeze(0)
        ui = {}
        if save_wav:
            output = Path(folder_paths.get_output_directory()) / "Mimi-ASMR"
            output.mkdir(exist_ok=True, parents=True)
            name = f"Mimi_KU100_{uuid4().hex[:12]}.wav"
            render.save_wav(output / name, pcm, is_mimi)
            ui["audio"] = [{"filename": name, "subfolder": "Mimi-ASMR", "type": "output"}]
        return io.NodeOutput({"waveform": waveform, "sample_rate": render.SR}, ui=ui)


class MimiExtension(ComfyExtension):
    async def get_node_list(self):
        return [MimiVoice, MimiSpeak, MimiKU100]


async def comfy_entrypoint():
    return MimiExtension()

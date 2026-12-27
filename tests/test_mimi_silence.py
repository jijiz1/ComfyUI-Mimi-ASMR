"""Run with ComfyUI's Python and the ComfyUI directory as the first argument."""
from importlib.util import find_spec, module_from_spec, spec_from_file_location
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import wave

import numpy as np

def setUpModule():
    global plugin
    if find_spec("comfy") is None:
        raise unittest.SkipTest("Run with the ComfyUI directory on sys.path")
    source = Path(__file__).resolve().parents[1] / "__init__.py"
    spec = spec_from_file_location("mimi_under_test", source)
    plugin = module_from_spec(spec)
    sys.modules[spec.name] = plugin
    spec.loader.exec_module(plugin)


def wav(samples, rate=44100):
    buf = BytesIO()
    with wave.open(buf, "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", ""))
        stream.writeframes(np.asarray(samples, dtype="<i2").tobytes())
    return buf.getvalue()


class SilenceTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.good = wav(2000*np.sin(np.arange(18000)*.1))
        self.silent = wav([2]*18000)
        self.click = wav([0]*9000 + [100] + [0]*9000)

    def speak(self, text, responses, seed=431, split_mode=0, **kwargs):
        items = iter(responses)

        def run(command, stage, pause_frames, *, single_row):
            self.assertEqual(single_row, split_mode == 1)
            self.calls.append((int(command[command.index("--seed")+1]), command[-1]))
            clip = next(items)
            if isinstance(clip, Exception):
                raise clip
            Path(command[command.index("-o")+1]).write_bytes(clip)

        with patch.object(plugin, "run", run), patch.object(plugin, "ProgressBar"):
            voice = (b"test", False, Path("dummy.gguf"), True)
            return plugin.MimiSpeak.execute(voice, text, plugin.SPLIT[split_mode], seed, 1, .9, 30,
                                            25, 24, plugin.DEVICES[2], **kwargs).result[0][0]

    def test_merge_default(self):
        short = "[小声で？] ……ん。"
        clips = self.speak(f"いいから、早く。\n{short}\nもう一度。", [self.good]*2)
        self.assertEqual(len(clips), 2)
        self.assertEqual(self.calls, [(431, "いいから、早く。"+short), (432, "もう一度。")])

    def test_text_modes(self):
        def plan(text, mode, limit=0):
            return [plugin.group_text(p) for p in plugin.plan_groups(text, plugin.SPLIT[0], limit, mode)]
        src = "[小声で] ……ねえ、、聞こえる？？"
        self.assertEqual(plan(src,"关闭"), [src])
        self.assertEqual(plan(src,"轻度优化"), ["[囁き] …ねえ、聞こえる？"])
        self.assertEqual(plan(src,"稳定优先"), ["[囁き]ねえ、聞こえる？"])
        self.assertEqual(plan("いいから、早く。\nだって、今は二人だけだもん。", "稳定优先"),
                         ["いいから早く。","だって今は二人だけだもん。"])
        self.assertEqual(plan("<whisper>声、聞こえる？</whisper>", "稳定优先"), ["[囁き]声聞こえる？"])
        self.assertEqual(plan("[優しく]あ、ごめん。\n[未登録]声。\n[吐息]", "稳定优先"),
                         ["[優しく]あ、ごめん。","声。","[吐息]"])
        self.assertEqual(plan("［未登録］声。\n\nん。", "轻度优化", 3), ["[未登録]声。","ん。"])
        self.assertEqual(plan("今日は1,000円。","稳定优先"),["今日は1,000円。"])

    def test_long_text_and_tags(self):
        original = "[囁き]" + "こっちの耳でも聞いてね、"*7 + "おやすみ。"
        parts = plugin.plan_groups(original, plugin.SPLIT[0],3,"稳定优先")
        self.assertGreater(len(parts), 1)
        result = "".join(plugin.group_text(g) for g in parts)
        self.assertEqual(result.replace("、",""), original.replace("、",""))

    def test_no_dictionary_still_speaks(self):
        with patch.object(plugin.preprocess, "local_reader", return_value=None):
            self.speak("今日は。", [self.good], kana=True, text_mode="稳定优先")
        self.assertEqual(self.calls,[(431,"今日は。")])

    def test_kana_protects_directions(self):
        class Reader:
            def run_frontend(self, phrase):
                return [{"string":"今日","read":"キョウ"},{"string":"は","read":"ハ"}]
        self.assertEqual(plugin.preprocess.to_kana("[囁き]今日は？",Reader()),"[囁き]きょうは？")

    def test_split_modes_and_boundaries(self):
        def f(text, mode, limit):
            return [plugin.group_text(g) for g in plugin.plan_groups(text, mode, limit)]
        sentences, rows = plugin.SPLIT
        self.assertEqual(f("ねえ。こっちだよ。はい。うん。", sentences, 2),
                         ["ねえ。", "こっちだよ。はい。うん。"])
        self.assertEqual(f("声が聞こえる\n［小声］ ……あ！\n\nん。", rows, 1),
                         ["声が聞こえる", "［小声］ ……あ！", "ん。"])
        self.assertEqual(f("おはよう。\n[吐息]\nん。", rows, 3), ["おはよう。", "[吐息]", "ん。"])
        self.assertEqual(f("聞こえる？うん。", rows, 0), ["聞こえる？うん。"])
        self.assertEqual(f("聞こえる？うん。", sentences, 1), ["聞こえる？", "うん。"])
        self.assertEqual(f("聞こえる？うん。", sentences, 2), ["聞こえる？うん。"])

    def test_row_mode_never_splits_or_merges(self):
        line = "手を貸してくれる？冷たいね、指先が。姉ちゃんが温めてあげる。恥ずかしがらなくていいよ。小さい頃もこうしてたでしょ。"
        for mode in plugin.preprocess.MODES:
            with self.subTest(mode=mode), patch.object(plugin.preprocess, "long_parts", side_effect=AssertionError):
                self.calls.clear()
                spoken = line.replace("、", "") if mode == "稳定优先" else line
                clips = self.speak(line*2 + "\r\nん。\n\n" + line, [self.good]*3,
                                   split_mode=1, text_mode=mode, merge_short=12, retry_silence=True)
                self.assertEqual(self.calls, [(431, spoken*2), (432, "ん。"), (433, spoken)])
                self.assertEqual(len(clips), 3)

    def test_row_retry_keeps_whole_line(self):
        line = "[囁き]こっちの耳でも聞いてね、聞こえる？" * 5
        self.speak(line, [self.silent, self.good], split_mode=1, text_mode="轻度优化", retry_silence=True)
        self.assertEqual(self.calls, [(431, line), (432, line)])

    def test_merged_tail_recovery(self):
        tail = wav(np.r_[1800*np.sin(np.arange(8000)*.1), np.zeros(2*44100)])
        for bad in (self.silent, tail):
            self.calls.clear()
            clips = self.speak("聞こえる？うん。\nこんにちは。", [bad]+[self.good]*3, retry_silence=True)
            self.assertEqual(len(clips), 2)
            self.assertGreater(len(clips[0]), len(self.good)*1.8)
            self.assertEqual(self.calls, [(431,"聞こえる？うん。"), (432,"聞こえる？"),
                                          (433,"うん。"), (432,"こんにちは。")])

    def test_recovered_duration_respects_limit(self):
        with self.assertRaisesRegex(ValueError, "超过单段上限"):
            plugin.render.join_takes([self.good]*3, 1)

    def test_one_short_line_keeps_neighbors(self):
        short = "[小さな声で] ……ん。"
        clips = self.speak(f"ねえ。\n{short}\nはい。", [self.good, self.silent, self.click,
                                                  self.good, self.good], merge_short=0, retry_silence=True)
        self.assertEqual(clips, [self.good]*3)
        self.assertEqual(self.calls, [(431, "ねえ。"), (432, short), (433, short),
                                      (432, "ん。"), (433, "はい。")])

    def test_tag_alone_never_becomes_empty(self):
        self.speak("[吐息]", [wav([]), self.click, self.good], 0xffffffff, retry_silence=True)
        self.assertEqual(self.calls, [(n, "[吐息]") for n in (0xffffffff, 0, 1)])

    def test_retries_keep_initial_output(self):
        clips = self.speak("あ。い。", [self.good, self.silent, self.click, wav([])],
                           merge_short=0, retry_silence=True)
        self.assertEqual(clips,[self.good,self.silent])
        self.assertEqual(len(self.calls), 4)

    def test_direct_mode(self):
        raw = [self.good, self.silent, self.click, wav([]), self.good]
        self.assertEqual(self.speak("あ。い。う。え。お。", raw, merge_short=0), raw)
        self.assertEqual(len(self.calls), len(raw))
        tail = wav(np.r_[1800*np.sin(np.arange(8000)*.1), np.zeros(2*44100)])
        self.assertEqual(self.speak("聞こえる？うん。", [tail]), [tail])

    def test_failed_recovery_keeps_original(self):
        tail = wav(np.r_[1800*np.sin(np.arange(8000)*.1), np.zeros(2*44100)])
        result = self.speak("聞こえる？うん。", [tail,self.good]+[self.silent]*3, retry_silence=True)
        self.assertEqual(result, [tail])

    def render(self, clips, speed=1, pitch=0, devoice=0):
        result = plugin.MimiKU100.execute((clips,False), plugin.MODES[0],16,12,76,88,
                                          .48,speed,pitch,0,1,devoice,True,False)
        return result.result[0]["waveform"][0].numpy().T

    def test_all_silent(self):
        for clip in (wav([]), b"", wav(np.zeros(44100))):
            pcm = self.render([clip])
            self.assertFalse(pcm.any())
            self.assertEqual(len(pcm),round(.63*44100)+len(plugin.render.read_pcm(clip)))

    def test_silent_middle_does_not_shift_ear(self):
        pcm = self.render([self.good, wav(np.zeros(44100)), self.good])
        self.assertFalse(pcm[44100:88200].any())
        self.assertGreater(len(pcm), 3*44100)
        for segment in (pcm[:44100],pcm[-44100:]):
            left,right = np.std(segment,axis=0)
            self.assertGreater(left, right*2)

    def test_quiet_and_short_output(self):
        quiet = wav(8*np.sin(np.arange(18000)*.1))
        y = self.render([quiet])
        self.assertTrue(y.any())
        self.assertLess(abs(y).max(), .001)
        for clip in (wav([3000]), wav([1]), self.silent, self.click, wav([2000]*300)):
            y = self.render([clip],speed=1.5,pitch=-6,devoice=1)
            self.assertTrue(np.isfinite(y).all())

    def test_bad_format_and_runtime_errors_propagate(self):
        for failure, error in ((wav([1]*100, 48000), ValueError),
                               (RuntimeError("cancelled"), RuntimeError)):
            self.calls.clear()
            with self.assertRaises(error):
                self.speak("ねえ。", [failure], retry_silence=True)
            self.assertEqual(len(self.calls), 1)

    def test_soft_voice_survives_both_trim_modes(self):
        quiet = wav(np.r_[np.zeros(8820), 60*np.sin(np.arange(4410)*.1), np.zeros(8820)])
        self.assertLess(len(plugin.render.decode_take(quiet)), 22050)
        self.assertEqual(len(plugin.render.decode_take(quiet, False)), 22050)
        for mode in (False, True):
            with self.assertRaises(plugin.render.SilentTake):
                plugin.render.decode_take(self.click, mode)


if __name__ == "__main__":
    if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir():
        sys.path.insert(0, sys.argv.pop(1))
    unittest.main()

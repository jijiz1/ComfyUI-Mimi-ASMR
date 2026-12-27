# ComfyUI-Mimi-ASMR

在 ComfyUI 中用一段日语参考录音和对应原文生成新台词，再用 KU100 近场数据模拟双耳轻语。支持按句换耳、移动轨迹、语速、音高和齿音控制。生成在本机完成，插件不会自动下载模型，也不会上传录音或台词。

**Windows x64** · ComfyUI V3 节点 · 内置 speech.cpp CPU / Vulkan 运行程序 · 44.1 kHz 立体声 WAV

## 1　安装插件

在 ComfyUI 根目录打开终端，执行

```shell
git clone https://github.com/jijiz1/ComfyUI-Mimi-ASMR.git custom_nodes/ComfyUI-Mimi-ASMR
```

也可以[下载 ZIP](https://github.com/jijiz1/ComfyUI-Mimi-ASMR/archive/refs/heads/main.zip)，解压后把含有 `__init__.py` 的文件夹放进 `ComfyUI/custom_nodes/`，命名为 `ComfyUI-Mimi-ASMR`。使用带插件筛选的启动器时勾选它。安装或更新后重启 ComfyUI。

需要支持 V3 节点的 ComfyUI 和其 Python 环境中的 torch、numpy、scipy、av。测试环境为 Windows x64、ComfyUI 0.45.5。仓库包含 `bin/speech-cpu.exe` 和 `bin/speech-vulkan.exe`，不含模型、参考录音或本机配置。没有提供 macOS 或 Linux 运行程序。

## 2　手动选择一个模型

从 [Hugging Face 模型仓库](https://huggingface.co/StudioYebisu-ship-it/Drama-3-Japanese-speech-cpp-gguf/tree/main) 任选 **一个** 下列 GGUF，放进 `ComfyUI/models/mimi_asmr/`。目录不存在时请新建。首次建议使用第一行。

| 文件名与下载页 | 文件大小 | 验证情况 |
| --- | ---: | --- |
| [Drama-35B-A3B-Japanese-v3-small-IQ3_XXS.gguf](https://huggingface.co/StudioYebisu-ship-it/Drama-3-Japanese-speech-cpp-gguf/blob/main/Drama-35B-A3B-Japanese-v3-small-IQ3_XXS.gguf) | 9.09 GiB | 本插件已实测参考音色、合成、双耳试听和保存 |
| [Drama-35B-A3B-Japanese-v3-Q4_K.gguf](https://huggingface.co/StudioYebisu-ship-it/Drama-3-Japanese-speech-cpp-gguf/blob/main/Drama-35B-A3B-Japanese-v3-Q4_K.gguf) | 20.82 GiB | 上游 speech.cpp 完整版，本插件未实测 |
| [Drama-35B-A3B-Japanese-v3-Q5_K.gguf](https://huggingface.co/StudioYebisu-ship-it/Drama-3-Japanese-speech-cpp-gguf/blob/main/Drama-35B-A3B-Japanese-v3-Q5_K.gguf) | 24.57 GiB | 上游 speech.cpp 完整版，本插件未实测 |

表中为磁盘文件大小。显存不足时在 03 选择「混合 · 节省显存」，没有 Vulkan 驱动时可选 CPU。请勿选择 `-audiocpp.gguf`、`.voice.gguf`、图像模型或普通语言模型。

## 3　生成与试听

1. 把插件中的 [Mimi-ASMR-Portable.json](example_workflows/Mimi-ASMR-Portable.json) 拖入 ComfyUI 画布。
2. **01** 上传有权使用的日语录音。**02** 填写录音里的日文原文，在底部「模型」下拉框中选择已安装的 GGUF。
3. **03** 写想生成的日语台词。**04** 选择位置和声音参数。点击「运行」，在 **05** 试听。默认输出到 `ComfyUI/output/Mimi-ASMR/`。
4. 保存自己的工作流。下次保留 01 和 02，只改台词和效果即可。

## 已有模型或更换模型

- 默认读取 `ComfyUI/models/mimi_asmr/` 及子目录。添加权重后刷新节点列表或重启 ComfyUI。02 的下拉框只列出已发现的文件，工作流只记录模型相对文件名。
- 已有放在别处的模型时，可在插件文件夹新建 `model_dir.txt`，用 UTF-8 每行填写一个本机模型目录的绝对路径。也可在 ComfyUI 的 `extra_model_paths.yaml` 增加 `mimi_asmr` 分类。旧配置的 `MIMI_ASMR_ROOT` 仍会指向项目下的 `models`。不必重复下载。
- 目前完整试听验证的是上面的 small IQ3_XXS。其他兼容的 speech.cpp Drama-3 GGUF 需自行验证，句内停顿限制仅适用于内置静音码的模型。仅换参考音色时保持模型不变。

## 节点

| 位置 | 操作 |
| --- | --- |
| 01 参考音频 | 点击「选择文件上传」换成自己的录音。也可用其他标准 AUDIO 输出接入 02。建议选一段安静、单人、无背景音乐的日语录音，约 5 到 12 秒。 |
| 02 录音原文 | 填写录音中实际说的日文。开始位置和时长可截取片段，时长为 0 时取到结尾。截取后原文要与片段匹配。 |
| 03 写台词 | 输入想听的日语，建议一行一句。默认按换行和句末的 。！？!? 分段。选择「仅按换行」时，一行合成一次。 |
| 04 KU100 贴耳 | 调整声场、音色、节奏与导出。默认不叠加吸气、吐气、叹息或底噪。合成声本身可能带自然气声。 |
| 05 双耳试听 | 播放最终效果。04 同时提供标准 AUDIO 输出，可接其他处理节点。 |

默认保存为 `output/Mimi-ASMR/Mimi_KU100_*.wav`，44.1 kHz、16 位、立体声。关闭 04 的「保存 WAV」可以仅试听。替换录音时请使用有使用权限的素材。ComfyUI 会将上传的原文件保存在 input 目录，临时编码文件在处理结束后清理。

## 调整方法

- **比较不同读法**　改变 03 的种子。后续各段使用初始种子依次加一。温度、Top P 和 Top K 控制采样变化，先试默认的 1.0、0.9 和 30。模型只合成日语，不自动翻译中文。漏字或截断时先拆成短句，再换种子。
- **某一段只有静音**　03 会在每段合成后检查声音，只对静音段自动重试两次，不改变后续段落的种子。先用下一个种子读原句，仍然静音时会尝试去掉开头的方括号提示和省略号，用该段原种子读正文。例如「[小さな声で] ……ん。」会尝试读「ん。」。没有可简化的正文时，第二次重试只换种子。重试记录见控制台。三次都无声会报出段号，不会偷偷跳过这句。可将短音并入上一行并选「仅按换行」，或将长提示缩短为「[息を吐きながら]ん。」。
- **加快反复试听**　把「生成后控制」保持为 fixed，固定 01 到 03，只改 04。ComfyUI 缓存仍在时可以复用干声。重启或清缓存后会重新合成。
- **调整节奏**　03 的「单段上限」限制单次合成秒数，达到上限会提示拆句。「句内停顿上限」是模型的静音帧限制，0 表示关闭。04 的「段间留白」以秒为单位，默认 0.8。开启「修剪首尾静音」可消除每段多余的空白。
- **调整距离和方向**　默认左耳起，每段换耳。距离从头部中心算，可调 12 到 25 cm，25 cm 是实测基准，更近的距离为模拟。角度 0° 在正前方，左耳 +90°，右耳 −90°。固定耳侧和交替模式自动控制正负号。选「自定义轨迹」可以从 +80° 移到 −80°。起止角度、距离分别设成相同值可以定点。
- **保持 Mimi 的声音**　语速 1.0、音高 0、齿音抑制 1.0、弱化有声成分 0。齿音刺耳时逐步提高「齿音抑制」。想减少有声部分可小幅提高「弱化有声成分」，不额外混入气流声。音量以 dB 调整，最终峰值限制在约 −2.2 dBFS。
- **显存不足**　03 选择「混合 · 节省显存」或「CPU」。本机默认通过 Vulkan0 调用 speech.cpp。每段独立运行，长文需要更长时间。

## 来源与署名

Built with Fish Audio. 模型权重由使用者从[模型页面](https://huggingface.co/StudioYebisu-ship-it/Drama-3-Japanese-speech-cpp-gguf)单独获取，使用前阅读其 LICENSE 和 NOTICE。

- `bin/` 包含 [speech.cpp](https://github.com/nyosegawa/speech.cpp) 0.11.2 的本地 Windows 构建，加上模型仓库提供的 Drama-3 补丁。speech.cpp、ggml、cpp-httplib、miniaudio 及补丁来源说明见 [licenses](licenses/)，其中包含上游对 ShugoAI LLC 2026 的停顿限制逻辑的改编说明。
- `nf025_44100.npz` 由 Johannes M. Arend、TH Köln 的 [KU100 NF025](https://doi.org/10.5281/zenodo.4297951) 水平面 360 个角度的双耳脉冲响应从 48 kHz 重采样到 44.1 kHz，并保留耳位数据。转换后的数据按 [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) 提供。近距离部分为模拟。
- 参考录音由使用者自行提供。按实际来源保留署名和合成说明。另存试听音频或再次转码时请检查是否保留 WAV 中的署名。

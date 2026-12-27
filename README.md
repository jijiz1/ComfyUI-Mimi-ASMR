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
| 03 写台词 | 输入想听的日语，建议一行一句。默认按换行和句末的 。！？!? 分段，也可选「仅按换行」。「仅按换行」每个非空行独立生成一段，行内标点不分段，短行也不并到上一行。 |
| 04 KU100 贴耳 | 调整声场、音色、节奏与导出。默认不叠加吸气、吐气、叹息或底噪。合成声本身可能带自然气声。 |
| 05 双耳试听 | 播放最终效果。04 同时提供标准 AUDIO 输出，可接其他处理节点。 |

默认保存为 `output/Mimi-ASMR/Mimi_KU100_*.wav`，44.1 kHz、16 位、立体声。关闭 04 的「保存 WAV」可以仅试听。替换录音时请使用有使用权限的素材。ComfyUI 会将上传的原文件保存在 input 目录，临时编码文件在处理结束后清理。

## 用 AI 写日语台词（可选）

仓库的 [skills/mimi-drama3-script](https://github.com/jijiz1/ComfyUI-Mimi-ASMR/tree/main/skills/mimi-drama3-script) 提供写稿技能。它可以控制正文字数、剧情段落、每行长度和表演指令，附带本地检查脚本与节点参数建议。

使用 Codex 时，将整个 `mimi-drama3-script` 文件夹复制到 `~/.codex/skills/` 下，在新会话中试用下面的请求。

> 用 `$mimi-drama3-script` 写一篇雨夜陪伴的日语轻语，正文 240 字，分 4 段，每行 10 到 18 字，每段一个表演指令，附固定左耳参数。

把生成的日文粘贴到 03。ComfyUI 节点内的台词预处理独立运行，无需安装此技能或连接 LLM。

## 台词预处理

在 03 底部选择模式。处理只作用于待合成的台词，不修改输入框、参考录音或参考原文。规则在本地运行，无需 LLM、API Key 或网络。03 的「实际分段台词」输出可连接到文本显示节点。运行后每行显示首轮合成的一段，后续的静音重试不反映在这里。

| 模式 | 处理方式 |
| --- | --- |
| 关闭 | 保留行内原文，按选定的分段模式处理。 |
| 轻度优化 | 整理重复标点、空格和省略号。保留情绪提示，把常见的耳语写法（如 `<whisper>…</whisper>`）规范为方括号标签。新示例使用这一档。 |
| 稳定优先 | 另外按模型的标签列表过滤不支持的提示，精简复合提示和句首省略号，减少短句内的逗号。例如「いいから、早く。」变为「いいから早く。」。请把需要念出的正文放在方括号外。 |

**仅按换行** 时，三种预处理模式都保持整行合成。随附的 CPU 和 Vulkan 引擎会跳过按字节分块，行内不会重置种子或切换耳侧。升级时请同时更新 bin 目录并重启 ComfyUI。要保留行内标点，关闭台词预处理和汉字转假名。长行仍受单段上限和模型上下文限制，模型也可能提前停读。可先核对「实际分段台词」，再试着去掉短句内多余的逗号或调整语序。

**按句号和换行** 时，轻度优化会尝试拆分超过 36 字的长句，稳定优先会尝试拆分超过 24 字的长句。

「汉字转假名」是独立开关，默认关闭。使用本机已有的 pyopenjtalk 和 UTF-8 词典，只转换包含汉字的词，保留标签和标点。没有兼容词典时继续使用原文，不会下载依赖。若使用另一套本地环境，可在插件目录的 `kana_dir.txt` 中填写可信的 `pyopenjtalk` 包目录绝对路径。该目录应含匹配当前 Python 版本的原生扩展和 `open_jtalk_dic_utf_8-1.11`。不要分享此本地配置。人名和多音词请核对读音。

## 调整方法

- **短句合并字数**　仅「按句号和换行」生效。03 底部默认填 3，范围为 0 到 12。3 表示正文只有 1 到 3 个字时并入上句一起合成。方括号提示、空格和标点不计字数。比如「いいから、早く。」下一行的「[小声で] ……ん。」只算 1 个字。连续短句可以并入同一段。第一句和只有提示的独立音效保留，空行两侧不合并。填 0 可关闭自动合并。
- **换耳和停顿**　种子、段间留白、换耳和单段时长上限都按最终段落计算。「仅按换行」时换行即可换耳。使用自动合并时，可以在短句前留一个空行阻止合并。
- **直接输出**　03 的「静音自动重试」默认关闭。每段只合成一次。04 仍按声场、音量和修剪设置渲染，整段静音也会保留时长和换耳顺序，整条无声也可以导出。极轻的片段不做响度归一化，避免放大底噪。若想保留有声段前后的停顿，关闭 04 的「修剪首尾静音」。

- **比较不同读法**　改变 03 的种子。后续各段使用初始种子依次加一。温度、Top P 和 Top K 控制采样变化，先试默认的 1.0、0.9 和 30。模型只合成日语，不自动翻译中文。漏字或截断时先拆成短句，再换种子。
- **可选重试**　开启「静音自动重试」后，单句静音时先换种子，再尝试去掉开头的提示和省略号。合并段全静音或尾部静音超过 1.5 秒时，会分句重试后接回同一段，内部留白约 0.18 秒。若重试仍然无声，或重组后超时，则保留首次结果。重试不会改变后续段落的种子，也无法检测所有漏读。
- **加快反复试听**　把「生成后控制」保持为 fixed，固定 01 到 03，只改 04。ComfyUI 缓存仍在时可以复用干声。重启或清缓存后会重新合成。
- **调整节奏**　03 的「单段上限」限制单次合成秒数。达到上限时，如果引擎已写出可读的 WAV，就保留已生成的部分。「句内停顿上限」是模型的静音帧限制，0 表示关闭。04 的「段间留白」以秒为单位，默认 0.8。
- **调整距离和方向**　默认左耳起，每段换耳。距离从头部中心算，可调 12 到 25 cm，25 cm 是实测基准，更近的距离为模拟。角度 0° 在正前方，左耳 +90°，右耳 −90°。固定耳侧和交替模式自动控制正负号。选「自定义轨迹」可以从 +80° 移到 −80°。起止角度、距离分别设成相同值可以定点。
- **保持 Mimi 的声音**　语速 1.0、音高 0、齿音抑制 1.0、弱化有声成分 0。齿音刺耳时逐步提高「齿音抑制」。想减少有声部分可小幅提高「弱化有声成分」，不额外混入气流声。音量以 dB 调整，最终峰值限制在约 −2.2 dBFS。
- **显存不足**　03 选择「混合 · 节省显存」或「CPU」。本机默认通过 Vulkan0 调用 speech.cpp。每段独立运行，长文需要更长时间。

## 来源与署名

Built with Fish Audio. 模型权重由使用者从[模型页面](https://huggingface.co/StudioYebisu-ship-it/Drama-3-Japanese-speech-cpp-gguf)单独获取，使用前阅读其 LICENSE 和 NOTICE。

- `bin/` 包含 [speech.cpp](https://github.com/nyosegawa/speech.cpp) 0.11.2 的本地 Windows 构建，加上模型仓库提供的 Drama-3 补丁和本项目的整行模式（SPEECH_DRAMA3_SINGLE_ROW=1）。speech.cpp、ggml、cpp-httplib、miniaudio 及补丁来源说明见 [licenses](licenses/)，其中包含上游对 ShugoAI LLC 2026 的停顿限制逻辑的改编说明。
- `nf025_44100.npz` 由 Johannes M. Arend、TH Köln 的 [KU100 NF025](https://doi.org/10.5281/zenodo.4297951) 水平面 360 个角度的双耳脉冲响应从 48 kHz 重采样到 44.1 kHz，并保留耳位数据。转换后的数据按 [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) 提供。近距离部分为模拟。
- 参考录音由使用者自行提供。按实际来源保留署名和合成说明。另存试听音频或再次转码时请检查是否保留 WAV 中的署名。

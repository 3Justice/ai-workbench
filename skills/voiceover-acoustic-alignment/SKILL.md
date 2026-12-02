---
name: voiceover-acoustic-alignment
description: "Complete Chinese voiceover synthesis with Volcengine Doubao TTS 2.0 and produce a source-faithful phrase-level timeline using Whisper large-v3. Use when a request needs one continuous 44.1 kHz mono WAV plus a contiguous millisecond alignment file."
---

# 配音与声学对齐

把配音合成和声学对齐作为一次连续任务执行。拿到必要输入后，不要在两步之间停下来确认；只有缺少必要输入或遇到无法自动修复的外部服务错误时才停止。

## 必要输入

- 配音文案，或 UTF-8 文案文件路径。
- 火山引擎豆包语音合成 2.0 的音色 ID。
- 语速倍率，缺省为 `1.0`。
- 音量使用服务默认值，除非用户明确覆盖。

如果文案或音色 ID 缺失，在开始合成前一次性问全。不要自行改写、删减或润色文案。

## 第一步：配音

1. 在当前任务项目中创建 `audio/`。
2. 使用火山引擎豆包语音合成 2.0 合成整段文案。
3. 凭据只从项目配置或环境变量读取。不得把 App ID、Token、Access Key 或完整请求头写进仓库、日志或最终回复。
4. 整段文案必须作为一次接口请求的完整 `text` 发送。禁止按句、按段或按行拆分后多次调用。
5. 如果服务使用流式响应，将同一次请求返回的音频块按顺序写入同一条音频流。流式传输不是多次合成，不得为了并行而拆分文案。
6. 设置用户提供的音色 ID 和语速；音量不要显式覆盖，使用服务默认值。
7. 如果输入文案超过单次请求上限，停止并报告服务的实际上限。不要静默拆句绕过限制。
8. 将服务返回的音频转换为 `audio/vo-full.wav`，要求 PCM WAV、`44100` 采样率、单声道。格式转换可以用 `ffmpeg`，但不得切分或重组语音内容。

可用以下命令检查最终音频：

```bash
ffprobe -v error \
  -show_entries stream=codec_name,sample_rate,channels \
  -show_entries format=duration \
  -of default=noprint_wrappers=1 \
  audio/vo-full.wav
```

不要把秒数四舍五入成整秒。音频总时长统一换算为整数毫秒；在 `44000` 或 `44100` 这类边界上先取得足够精度，再四舍五入到最近的毫秒。

音频生成后立即打印总时长，然后直接进入第二步，不询问用户是否继续。

## 第二步：声学对齐

### 识别

1. 对 `audio/vo-full.wav` 运行 Whisper `large-v3`，指定语言 `zh`，并保留词级时间戳。
2. 优先复用环境中已有的 Whisper 安装或本地 `large-v3` 模型。没有安装或模型不可用时自行安装，不向用户询问；优先使用项目隔离的虚拟环境，避免污染系统 Python。
3. `openai-whisper` 或 `faster-whisper` 实现均可，但模型必须等效于 `large-v3`。不要降级到 `medium`、`small` 或其他模型。
4. 识别文本只用于提供时间锚点。最终每一行文案必须逐字来自第一步的原始文案。

### 文案校正和时间映射

1. 保留原文的标点、数字、英文和专有名词。Whisper 识别错的字、漏字、多字、同音字和口语化改写一律丢弃。
2. 先去除识别文本中的空白和标点，再与去标点后的原文做字符序列对齐，例如使用最长公共子序列或 `difflib.SequenceMatcher`。
3. 将匹配到的 Whisper 字符时间映射回对应原文字符。Whisper 多识别出的字符直接丢弃。
4. 原文中未被识别的字符，在前后最近的时间锚点之间按字符位置插值。不要用识别文本替换原文字符。
5. 如果原文开头或结尾没有可靠锚点，保留原始文案，但边界时间仍必须满足下一节的连续时间轴约束。

### 短语切分

1. 按短语切分，不能把整句作为一个字幕段。
2. 每段正文控制在 5 到 15 个字；标点不计入字数。优先在中文标点、自然停顿和 Whisper 词边界处切分。
3. 句子过短时与相邻短语合并，句子过长时在自然停顿或最近的词边界继续切分。不要产生少于 5 字的孤立尾段。
4. 同一段文本只能出现一次，各段按原顺序拼接后必须与原文案完全一致。
5. 时间轴只使用语音识别和插值得到的时间，不得按字符数平均分配整条音频时长。

完整的方法和边界规则见 [references/alignment-method.md](references/alignment-method.md)。

## 时间轴硬性约束

- 输出文件为 `audio/vo-align.txt`，UTF-8。
- 每行严格使用：`[开始毫秒ms-结束毫秒ms] 原文短语`。
- 毫秒必须是非负整数，开始时间小于结束时间。
- 第一段可以从第一处可靠语音开始，不要求从 `0ms` 开始。
- 后一段的开始时间必须精确等于前一段的结束时间；不允许重叠，也不允许空缺。
- 最后一段的结束时间必须精确等于音频总时长（都使用四舍五入后的整数毫秒）。
- 每一行只能包含对应原文片段，不能在行内添加解释、标点之外的符号或换行。

示例格式：

```text
[1249ms-3580ms] 这个问题其实很多朋友都有遇到
[3580ms-6120ms] 我自己第一次做的时候也这样
```

## 强制校验

写出时间轴后，运行本技能的校验脚本：

```bash
python3 scripts/validate_alignment.py \
  --audio audio/vo-full.wav \
  --timeline audio/vo-align.txt \
  --source-file /path/to/original-script.txt
```

如果原始文案由对话直接提供，也可以使用：

```bash
python3 scripts/validate_alignment.py \
  --audio audio/vo-full.wav \
  --timeline audio/vo-align.txt \
  --source-text '原始文案'
```

校验脚本会检查：

- WAV 是否为 `44100 Hz` 单声道。
- 每段是否为 5 到 15 个正文用字。
- 时间轴是否无重叠、无空缺。
- 各段拼接后是否与原文逐字一致。
- 最后一段结束时间是否等于音频总时长。

校验失败时自动修正并重新生成一次时间轴。若第二次仍失败，明确报告失败原因，不能声称任务完成。

## 输出和最终确认

1. 使用 `cat audio/vo-align.txt` 将完整时间轴打印给用户。
2. 单独列出以下三项，不复述无关过程：

```text
音频总时长：<duration_ms>ms
时间轴总段数：<segment_count>
最后一段结束时间：<last_end_ms>ms
```

最后一项必须与第一项完全相同。只在两项相同且校验脚本通过后报告完成。

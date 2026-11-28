# stream-translator-math

**数学专业特化版实时听译**（IWoAT 同伦论方向）：完全基于 [stream-translator-gpt](https://github.com/ionic-bond/stream-translator-gpt)（本地实例 `D:\stream-translator-gpt-main` 的完整拷贝，未改动原文件夹）。

## 相对基准做了什么（特化层）

| 特化 | 内容 | 位置 |
|---|---|---|
| ASR 热词注入 | IWoAT 系列 ASR 提示词（色层 1251 字符 / ∞-范畴），未手动指定时按 `--math_series` 自动注入 | `math_assets/prompts/` + main.py |
| 确定性误听修正 | **106 条规则**（来自 25 讲人工校对的约 2000 处修订提炼），插在识别与翻译之间，每段实时生效 | `math_assets/known_confusions.json` + `stream_translator_gpt/math_layer.py` |
| 翻译提示词 | 数学方向翻译提示词（225 条术语烘焙 + 人名保留英文） | `math_assets/translate_prompt_math.txt` |
| GLM 端点 | OpenAI 兼容接 BigModel/GLM（与 ZCode 同源模型族）；**4.5 系自动关闭思考模式**（不关则慢 10 倍且正文为空） | `common.py`（base_url 传入）+ `llm_translator.py`（extra_body） |

## 实测准确性提升（210s 真实讲座切片，识别层对照）

| 关键词 | 基线（无热词无规则） | 特化（热词+规则） |
|---|---|---|
| axiom（公理） | **0**（全是 actions） | **5** |
| a billion groups（=abelian） | 1 处误听 | 已消除 |
| MU | 18 | 20 |

残留的变体误听（`Addictivity actions`/`aty actions` 等新形态）按设计交给翻译前的 GLM 上下文纠错层（开启 `--translation_prompt` 时生效），规则库随每场讲座校对增量扩充。

## 用法

```bash
# 直播/视频链接（B 站、YouTube；yt-dlp）
python -m stream_translator_gpt "https://www.bilibili.com/video/BV..." \
  --use_faster_whisper --model <模型路径或尺寸> --language en \
  --openai_api_key <BigModel key> --openai_base_url https://open.bigmodel.cn/api/paas/v4 \
  --gpt_model glm-4.5-flash --translation_prompt math_assets/translate_prompt_math.txt

# 电脑设备声音 / 麦克风：URL 位置填 device（--mic 切麦克风）
python -m stream_translator_gpt device --use_faster_whisper ...

# 数学特化开关
--math_series chromatic|infcat|none   # ASR 热词系列（默认 chromatic）
--math_no_rules                       # 关闭确定性纠错层
```

mini 置顶字幕窗：`启动翻译小窗口.bat`（webui/default.json 已预置色层热词）。

## 谱系

上游 [ionic-bond/stream-translator-gpt](https://github.com/ionic-bond/stream-translator-gpt)（MIT）→ 本地实例 `D:\stream-translator-gpt-main`（mini 置顶窗等改编，**未改动**）→ 本仓库完整拷贝 + 数学特化。术语资产来自 25 讲 IWoAT 2022 讲座的人工校对（详见姊妹仓库 `D:\math-lecture-interpreter` 的对照实验报告）。

# stream-translator-gpt-mini 简易使用说明

这个说明适用于新增的本地极简小窗口：`stream-translator-gpt-mini`。

它的目标是：

- 在一个本地浏览器小窗口里操作
- 只需要输入网址、语言、是否翻译、是否导出翻译
- 显示原字幕和翻译
- 本地部署，不需要购买云端套餐

---

## 1. 先准备环境

### 1.1 Python

需要 Python 3.10 或以上。

查看版本：

```bat
python --version
```

### 1.2 FFmpeg

翻译直播流或本地视频时需要 FFmpeg。

Windows 可以用：

```bat
winget install ffmpeg
```

安装后重新打开终端，检查：

```bat
ffmpeg -version
```

### 1.3 安装项目依赖

进入项目目录：

Git Bash：

```bash
cd /d/stream-translator-gpt-main
```

PowerShell / CMD：

```bat
cd /d D:\stream-translator-gpt-main
```

安装依赖：

```bat
pip install -r requirements_webui.txt
```

如果想让 `stream-translator-gpt-mini` 这个命令直接可用，可以再执行：

```bat
pip install -e .[webui]
```

如果上面这条在 PowerShell 里解析出错，用：

```bat
pip install -e ".[webui]"
```

---

## 2. 准备本地翻译大模型

如果只看原字幕，不需要本地大模型。

如果要翻译，需要一个本地 OpenAI-compatible 服务。最简单可以用 Ollama。

### 2.1 安装 Ollama

到 Ollama 官网下载安装：

```text
https://ollama.com/
```

### 2.2 下载一个本地模型

推荐先用小一点的模型，速度更快。

例如：

```bat
ollama pull qwen2.5:3b
```

如果你的电脑配置一般，先使用已经验证过的 3B 模型即可：

```bat
ollama pull qwen2.5:3b
```

### 2.3 确认 Ollama 服务地址

Ollama 默认 OpenAI-compatible 地址通常是：

```text
http://127.0.0.1:11434/v1
```

mini 小窗口里默认也填的是这个地址。

---

## 3. 启动极简小窗口

### 方式 A：不重新安装，直接从源码启动

Git Bash：

```bash
cd /d/stream-translator-gpt-main
python -m webui.mini_webui
```

如果只想启动本地服务、不自动打开浏览器，可以用：

```bash
python -m webui.mini_webui --no-browser --server-port 7860
```

PowerShell / CMD：

```bat
cd /d D:\stream-translator-gpt-main
python -m webui.mini_webui
```

### 方式 B：安装入口命令后启动

如果你已经执行过：

```bat
pip install -e .[webui]
```

之后可以直接运行：

```bat
stream-translator-gpt-mini
```

运行后会自动打开浏览器本地页面。如果只想启动本地服务、不自动打开浏览器，可以用：

```bat
stream-translator-gpt-mini --no-browser --server-port 7860
```

---

## 4. 小窗口怎么填

打开页面后，主要看第一行。

### 4.1 网址 / 文件路径 / device

这里可以填三种东西。

如果你从浏览器地址栏复制了“标题 + 网址”整段内容，也可以直接粘贴，程序会自动提取其中的第一个网址。

如果网址在浏览器里能打开、但 Python 模式没有字幕，可以切换“抓取方式”为“Chrome 播放 + 系统声音采集”。如果继续使用 Python 模式，请展开“高级（本地模型）”，在“网址代理（可选）”中填写本机代理地址，例如：

```text
http://127.0.0.1:7890
```

注意：Chrome 扩展里的 VPN 不一定会自动代理 Python/yt-dlp；需要使用能被本机程序访问的 HTTP/SOCKS 代理端口。若没有本地代理端口，可以改用 `device` 采集系统声音，或先下载成本地视频。

#### 翻译直播或在线视频

填直播/视频网址，例如：

```text
https://...
```

#### 翻译已有本地视频

填本地视频路径，例如：

```text
D:\Videos\demo.mp4
```

也可以填音频文件：

```text
D:\Audio\demo.mp3
```

#### 翻译电脑正在播放的声音

填：

```text
device
```

这会采集系统声音。你可以播放视频，让小窗口识别电脑输出的声音。

### 4.2 语言

这里填原视频/直播说话的语言。

常用值：

| 语言 | 填写 |
|---|---|
| 自动识别 | `auto` |
| 中文 | `zh` |
| 英文 | `en` |
| 日语 | `ja` |
| 韩语 | `ko` |
| 法语 | `fr` |
| 德语 | `de` |

不确定就用 `auto`。

### 4.3 翻译

- 不勾选：只显示原字幕
- 勾选：显示原字幕 + 中文翻译

如果勾选翻译，必须先启动本地大模型服务，比如 Ollama。

### 4.4 导出翻译

- 不勾选：只在窗口里显示
- 勾选：自动导出到本地文件

导出目录大致在：

```text
C:\Users\你的用户名\AppData\Local\stream-translator-gpt\exports
```

页面上也会显示具体导出文件路径。

导出格式是 `.srt`。

如果没有勾选“翻译”，导出的是原字幕。  
如果勾选了“翻译”，导出的是原文 + 译文。

---

## 5. 抓取方式怎么选

mini 小窗口默认使用：

```text
Python 直连（默认）
```

这时 Python 会用 `yt-dlp` 直接抓取网址音频。需要代理时，展开“高级（本地模型）”，在“网址代理（可选）”中填一个本机程序可访问的 HTTP/SOCKS 代理。

如果浏览器里的 Windmill 能打开 B 站或 YouTube，但 Python 直连抓不到，可以切换为：

```text
Chrome 播放 + 系统声音采集
```

选择 Chrome 模式后：

1. 输入网址并点击“开始”。
2. 程序会用现有 Chrome 的 `Default` 配置打开网址。
3. 如果找到 Windmill，会同时打开 Windmill 插件页面。
4. 回到视频页面；如果没有自动播放，请手动点击播放。
5. 程序采集 Windows 默认输出声音，再进行本地转写和翻译。

Chrome 模式不需要填写 Python/yt-dlp 代理，但它采集的是系统默认输出，可能混入其他应用的声音。停止翻译时不会关闭 Chrome。

Chrome 模式的系统声音采集在独立子进程中运行，即使音频驱动异常也不会关闭小窗口页面；如果采集意外中断，页面会显示错误提示，可以重新点击“开始”。

## 6. 高级设置怎么填

一般不用改。

如果要翻译，需要确认这两项：

### 本地翻译服务地址

Ollama 默认：

```text
http://127.0.0.1:11434/v1
```

LM Studio 常见：

```text
http://127.0.0.1:1234/v1
```

### 本地翻译模型

这里填你本地服务里的模型名。

例如 Ollama：

```text
qwen2.5:3b
```

当前已安装并验证的是：

```text
qwen2.5:3b
```

---

## 7. 推荐使用流程

### 只看原字幕

1. 启动小窗口
2. 输入网址或文件路径
3. 语言选 `auto` 或对应语言
4. 不勾选“翻译”
5. 点击“开始”

### 看原字幕 + 中文翻译

1. 先启动 Ollama
2. 确认已经下载模型，例如：`qwen2.5:3b`
3. 启动小窗口
4. 输入网址、文件路径，或 `device`
5. 勾选“翻译”
6. 高级设置里确认：
   - 本地翻译服务地址：`http://127.0.0.1:11434/v1`
   - 本地翻译模型：`qwen2.5:3b`
7. 点击“开始”

### 导出字幕

1. 勾选“导出翻译”
2. 点击“开始”
3. 处理完成后，在页面上查看导出文件路径

---

## 8. 常见问题

### 7.1 需要买套餐吗？

不需要。

本地部署本身不需要买套餐。你用的是自己电脑的 CPU、内存、显卡和硬盘。

只有使用 OpenAI、Gemini 这类云端 API 时，才可能需要付费。

### 7.2 为什么第一次运行很慢？

第一次使用 Whisper / Faster-Whisper 或本地大模型时，可能需要下载模型文件。

下载完成后，后面会快一些。

### 7.3 为什么翻译没有出来？

通常是本地大模型服务没启动，或者模型名填错。

检查：

1. Ollama 是否正在运行
2. 高级设置里的服务地址是否是：

```text
http://127.0.0.1:11434/v1
```

3. 模型名是否和你下载的一样，例如：

```text
qwen2.5:3b
```

### 7.4 为什么字幕延迟高？

原因可能是：

- Whisper 模型太大
- 本地翻译模型太大
- 显卡/CPU 不够快
- 视频或直播声音切片较长

可以先把转写模型改成 `small` 或 `base`。

### 7.5 电脑正在播放的视频怎么翻译？

在输入框填：

```text
device
```

然后播放视频，小窗口会采集系统声音。

### 7.6 页面/浏览器弹出 MyMemory Http 502 错误？

这个错误来自**网页自己的翻译组件**（MyMemory 是一个免费在线翻译 API，常被网页内嵌翻译小部件使用），不是 mini 小窗口的报错。

mini 小窗口的翻译只走本地 Ollama（`http://127.0.0.1:11434/v1`），不会调用 MyMemory。

处理方式：

1. 关掉那个弹错误的网页小部件，或刷新网页。
2. 如果该网页在 Chrome 里通过 Windmill 访问，超时通常是代理链路慢导致的，刷新或稍后再试即可。
3. mini 小窗口的字幕翻译不受影响；确认页面顶部“状态”不是“翻译失败”即可。

---

## 9. 最简单命令总结

一键启动（推荐）：双击项目目录里的

```text
D:\stream-translator-gpt-main\启动翻译小窗口.bat
```

一键关闭：双击

```text
D:\stream-translator-gpt-main\关闭翻译小窗口.bat
```

从源码手动启动：

```bat
cd /d D:\stream-translator-gpt-main
python -m webui.mini_webui
```

安装入口后启动：

```bat
stream-translator-gpt-mini
```

Ollama 本地翻译模型示例：

```bat
ollama pull qwen2.5:3b
```

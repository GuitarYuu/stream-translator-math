# RESUME.md

更新时间：2026-11-28

## 当前状态

已修复"点开始后一直卡在初始化中"的问题（根因：服务 stdout 被堵死），并通过真实 WebUI API 实测 B 站链接端到端跑通（拉流→识别→翻译全部正常）。服务当前正在运行。

## 2026-11-28 问题修复记录（重要）

1. 症状：mini 小窗口点"开始"后状态永远停在"初始化中"，条目 0，换 B 站链接也一样。
2. 排查：
   - Ollama(11434)、webui(7860) 都活着，页面 HTTP 200；
   - 干净进程里按同样代码路径（含 ThreadPoolExecutor 并行初始化）实测 2 秒完成；
   - 用 py-spy dump 服务进程发现：所有初始化线程全部卡死在 `print()` 上
     （audio_transcriber.py:140、llm_translator.py:65 都是 print 行）；
   - 根因：bat 用 `start /min` 启动，stdout 连着控制台；控制台输出被堵
     （典型为窗口处于文本选中状态/管道无人读），print 永久阻塞，Gradio 主线程
     不打印所以页面还能开，但所有工作线程冻结。
3. 修复：`启动翻译小窗口.bat` 已改为把服务输出重定向到日志文件
   `D:\stream-translator-gpt-main\mini_service.log`（追加模式），并设
   `PYTHONUNBUFFERED=1` 保证日志实时。文件写入永不阻塞，此类卡死不会再发生。
4. 验证：重启后通过 gradio_client 调 /on_start 实测 B 站视频
   （BV1oC816vERg）：状态 正在启动→运行中→翻译完成，字幕和中文译文正常输出。
5. 注意：YouTube 直连仍需代理（本机实测 www.youtube.com 连接超时，且当前没有
   代理端口在监听）；B 站等国内站点直连即可。yt-dlp 提示版本超过 90 天，
   建议有空 `pip install -U yt-dlp`。


## 已完成项

1. 检查运行环境
   - Python 3.12.10 可用。
   - pip 可用。
   - FFmpeg 8.1.2 可用。
   - Gradio、platformdirs、Whisper、Faster-Whisper、OpenAI SDK、yt-dlp 等项目依赖可导入。

2. 安装项目入口
   - 在 `D:\stream-translator-gpt-main` 执行过：
     ```bat
     python -m pip install -e ".[webui]"
     ```
   - `stream-translator-gpt-mini` 命令已可用。

3. 安装本地翻译工具
   - 通过 Microsoft Store 源安装了 Ollama。
   - Ollama 可执行文件位置：
     ```text
     C:\Users\25448\AppData\Local\Programs\Ollama\ollama.exe
     ```
   - 已确认 Ollama 模型列表里有：
     ```text
     qwen2.5:3b
     ```
   - 已验证 OpenAI-compatible 接口：
     ```text
     http://127.0.0.1:11434/v1
     ```
   - 已验证模型能翻译测试句子。

4. 验证 mini 小窗口
   - 已执行：
     ```bat
     stream-translator-gpt-mini --no-browser --server-port 7860
     ```
   - 已通过本地健康检查：
     ```text
     http://127.0.0.1:7860/
     ```
   - 页面标题能返回 `stream-translator-gpt mini`。

5. 界面和网络改进
   - 最近字幕列表按最新在上方显示，并将“当前”标记放在第一条。
   - 支持从“标题 + 网址”粘贴内容中自动提取网址。
   - mini 页面高级设置新增“网址代理（可选）”，用于让 yt-dlp 走本机 HTTP/HTTPS/SOCKS 代理。
   - 当网址流没有收到音频时，页面会显示错误提示，而不是只停在等待状态。

6. Chrome/Python 双模式
   - 新增 `webui/chrome_playback.py`，可自动查找 Chrome 和已安装的 Windmill 扩展。
   - mini 页面新增“抓取方式”：`Python 直连（默认）` / `Chrome 播放 + 系统声音采集`。
   - Chrome 模式打开输入网址和 Windmill 插件页面，并采集 Windows 默认输出设备的声音。
   - Python 模式继续使用原有 yt-dlp；网址代理只对 Python/yt-dlp 生效。

7. Chrome 模式崩溃修复
   - 症状：选择 Chrome 模式点开始后，mini 服务直接退出（exit 2816），Windows 事件日志显示 `_portaudiowpatch` / `AUDIOSES.DLL` 崩溃 (0xc0000005)。
   - 根因：pyaudiowpatch 与 Gradio 进程内的其他库同进程使用时触发原生堆损坏；独立进程中同一采集路径稳定。
   - 修复：新增 `webui/audio_capture_child.py` 子进程采集器；`mini_webui.py` 的 Chrome 模式改用 `SubprocessLoopbackGetter` 从子进程 stdout 读取 float32 音频帧。
   - 验证：子进程采集 60 帧、峰值 0.187、干净停止；服务页面恢复且 Ollama 正常。
   - 已安装过 `soundcard` 包并试验过补丁，但在本机同样不稳定，最终未使用；`cffi` 已还原回 2.0.0。

8. 服务保活与桌面启动脚本
   - 现象：通过后台会话方式启动的 mini 服务会随会话控制台关闭而退出（exit 1073807364），导致桌面快捷方式打不开。
   - 修复：改用 PowerShell `Start-Process -WindowStyle Hidden` 完全脱离会话启动（独立隐藏控制台，PID 与会话无关）。
   - 重启后双击无效的根因：初版脚本写死了商店版 Python 的包路径 `...\Packages\...\python.exe`，重启后的新 cmd 会话无法执行该路径（报“不是内部或外部命令”）。
   - 已重写脚本：ASCII-only + CRLF；不再写死 Python 路径，优先用 `...\Scripts\stream-translator-gpt-mini.exe`，否则回退 PATH 里的 `python -m webui.mini_webui`；等待逻辑改用 `ping`，避免 PATH 里 GNU timeout 冲突。
   - 项目目录新增两个脚本：
     - `D:\stream-translator-gpt-main\启动翻译小窗口.bat`：自动确保 Ollama(11434) 与小窗口(7860) 运行并打开页面。
     - `D:\stream-translator-gpt-main\关闭翻译小窗口.bat`：只停止小窗口，不动 Ollama。
   - 已实测：关闭脚本停止成功；双击启动脚本可拉起服务并打开页面；Ollama 保持运行。
   - Python 解释器路径：`C:\Users\25448\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0\python.exe`。

9. 文档
   - 已新增简易说明：
     ```text
     D:\stream-translator-gpt-main\MINI_USAGE_CN.md
     ```

## 关键命令

### 启动小窗口

```bat
stream-translator-gpt-mini
```

### 启动小窗口但不自动打开浏览器

```bat
stream-translator-gpt-mini --no-browser --server-port 7860
```

然后打开：

```text
http://127.0.0.1:7860/
```

### 检查 Ollama 模型

```bat
"C:\Users\25448\AppData\Local\Programs\Ollama\ollama.exe" list
```

### 拉取当前推荐模型

```bat
"C:\Users\25448\AppData\Local\Programs\Ollama\ollama.exe" pull qwen2.5:3b
```

## 当前推荐配置

mini 小窗口高级设置：

```text
本地翻译服务地址：http://127.0.0.1:11434/v1
本地翻译模型：qwen2.5:3b
转写后端：Faster-Whisper
转写模型：small
语言：auto 或对应语言代码，例如 ja/en/zh
```

## 注意事项

1. 本地部署不需要购买 OpenAI / Gemini 套餐。
2. 当前 PyTorch 是 CPU 版：`torch 2.13.0+cpu`。
3. `ctranslate2` 检测到 CUDA 计算类型可用，Faster-Whisper 可能可以用 GPU；如果实际运行报 CUDA/cuDNN 相关错误，可以切回 Whisper 或安装匹配的 CUDA/cuDNN。
4. Ollama 已安装，但当前 Git Bash 会话可能还没刷新 PATH。如果 `ollama` 命令找不到，用完整路径：
   ```bat
   "C:\Users\25448\AppData\Local\Programs\Ollama\ollama.exe"
   ```
5. 入口命令已安装到用户 Python Scripts 目录：
   ```text
   C:\Users\25448\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0\LocalCache\local-packages\Python312\Scripts
   ```

## 剩余可选优化

1. 实测 Chrome 模式在 B 站/YouTube 上的系统回放采集，并按机器实际情况微调音频设备与延迟参数。
2. 给 Windows 桌面创建一个一键启动快捷方式。
3. 实测一段真实视频或直播 URL，微调模型大小和延迟参数。
4. 如果 Faster-Whisper GPU 运行不稳定，安装匹配的 CUDA/cuDNN 或改用 CPU 模式。
5. 如果希望翻译质量更高，可以后续再拉 `qwen2.5:7b`，但 4GB/8GB 显存环境实时性可能下降。

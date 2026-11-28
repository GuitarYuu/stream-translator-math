from __future__ import annotations

import argparse
import html
import json
import os
import queue
import re
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

import gradio as gr
import platformdirs

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stream_translator_gpt import __version__
from stream_translator_gpt.audio_getter import DeviceAudioGetter, LocalFileAudioGetter, StreamAudioGetter
from stream_translator_gpt.audio_slicer import AudioSlicer
from stream_translator_gpt.audio_transcriber import FasterWhisper, OpenaiWhisper
from stream_translator_gpt.common import ClientPool, ERROR, INFO, WARNING, LoopWorkerBase, SAMPLE_RATE, SAMPLES_PER_FRAME, is_url, sec2str, start_daemon_thread
from stream_translator_gpt.llm_translator import GPTTranslator
from .chrome_playback import launch_chrome_playback


AUDIO_CAPTURE_CHILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'audio_capture_child.py')


class SubprocessLoopbackGetter(LoopWorkerBase):
    """Runs Windows loopback capture in an isolated child process.

    The audio backend (pyaudiowpatch) has crashed with heap corruption when
    used inside the Gradio process on this machine. In a clean child process
    the same capture path runs stable; if the child ever dies, the UI stays
    up and can restart the capture.
    """

    def __init__(self, interval: float = 0.5) -> None:
        self.stop_event = threading.Event()
        self.interval = interval
        self.process = None
        self.device_name = ''

    def loop(self, output_queue: queue.SimpleQueue):
        import subprocess as sp

        creationflags = getattr(sp, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        cmd = [sys.executable, '-u', AUDIO_CAPTURE_CHILD]
        self.process = sp.Popen(cmd, stdout=sp.PIPE, creationflags=creationflags)
        print(f'{INFO}Capturing system loopback in child process (pid={self.process.pid})')

        byte_size = SAMPLES_PER_FRAME * 4  # float32 = 4 bytes per sample
        try:
            stream = self.process.stdout
            while not self.stop_event.is_set():
                data = stream.read(byte_size)
                if not data:
                    break
                if len(data) != byte_size:
                    continue
                output_queue.put(np.frombuffer(data, dtype=np.float32).copy())
        except Exception as exc:
            print(f'{WARNING}Loopback capture error: {exc}')
        finally:
            if self.process and self.process.poll() is None:
                self.process.kill()
            self.process = None
        output_queue.put(None)


APP_NAME = 'stream-translator-gpt-mini'
USER_CONFIG_DIR = Path(platformdirs.user_config_dir('stream-translator-gpt', appauthor=False))
SETTINGS_FILE = USER_CONFIG_DIR / 'mini_webui.json'
EXPORT_DIR = Path(platformdirs.user_data_dir('stream-translator-gpt', appauthor=False)) / 'exports'

DEFAULT_SETTINGS = {
    'source': '',
    'language': 'auto',
    'translate': False,
    'export_translation': False,
    'asr_backend': 'Faster-Whisper',
    'asr_model': 'small',
    'translation_base_url': os.environ.get('STREAM_TRANSLATOR_LOCAL_BASE_URL', 'http://127.0.0.1:11434/v1'),
    'translation_model': os.environ.get('STREAM_TRANSLATOR_LOCAL_MODEL', 'qwen2.5:3b'),
    'translation_prompt': 'Translate the transcript to Chinese. Output only the translation.',
    'input_proxy': '',
    'capture_mode': 'python',
    'chrome_path': '',
    'chrome_profile': 'Default',
    'windmill_extension_id': '',
    'display_limit': 12,
}


CSS = """
.gradio-container {
    max-width: 1020px !important;
}

#subtitle_history {
    min-height: 320px;
    max-height: 56vh;
    overflow-y: auto;
}

.mini-note {
    color: #b5bdca;
    font-size: 14px;
    line-height: 1.5;
}

.mini-status {
    color: #d8dee9;
    font-size: 14px;
}

.subtitle-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
}

.subtitle-card {
    border: 1px solid rgba(120, 140, 180, 0.28);
    border-radius: 14px;
    padding: 12px 14px;
    background: rgba(20, 24, 33, 0.94);
    box-shadow: 0 1px 0 rgba(255, 255, 255, 0.02) inset;
}

.subtitle-card.current {
    border-color: rgba(120, 200, 255, 0.5);
}

.subtitle-time {
    color: #8ea3d9;
    font-size: 12px;
    letter-spacing: 0.02em;
    margin-bottom: 6px;
}

.subtitle-label {
    display: inline-block;
    font-size: 11px;
    color: #ccd3df;
    background: rgba(255, 255, 255, 0.08);
    border-radius: 999px;
    padding: 2px 8px;
    margin-right: 8px;
}

.subtitle-original {
    color: #f4f6fa;
    font-size: 16px;
    line-height: 1.5;
    white-space: normal;
    word-break: break-word;
}

.subtitle-translation {
    color: #94f29b;
    font-size: 15px;
    line-height: 1.5;
    margin-top: 8px;
    white-space: normal;
    word-break: break-word;
}

.subtitle-muted {
    color: #96a0b3;
}
"""


def _default_settings() -> dict:
    return dict(DEFAULT_SETTINGS)


def load_settings() -> dict:
    settings = _default_settings()
    if SETTINGS_FILE.exists():
        try:
            loaded = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                settings.update(loaded)
        except Exception:
            pass
    return settings


def save_settings(settings: dict) -> None:
    USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = {key: settings.get(key, DEFAULT_SETTINGS.get(key)) for key in DEFAULT_SETTINGS}
    SETTINGS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')


SETTINGS = load_settings()


def _normalize_source_input(source: str) -> tuple[str, str]:
    raw = (source or '').strip()
    if not raw:
        return raw, ''
    match = re.search(r'https?://\S+', raw)
    if match:
        extracted = match.group(0).rstrip(')】）』」”"\'.,，。')
        if extracted != raw:
            return extracted, '已从粘贴内容中提取出网址。'
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {'"', "'"}:
        raw = raw[1:-1].strip()
    return raw, ''


@dataclass
class SubtitleEntry:
    index: int
    start: float
    end: float
    transcript: str
    translation: str = ''
    finalized: bool = False
    failed: bool = False


class MiniSession:

    def __init__(self, session_id: str, source: str, language: str, translate: bool, export_translation: bool,
                 capture_mode: str, asr_backend: str, asr_model: str, translation_base_url: str,
                 translation_model: str, translation_prompt: str, input_proxy: str, chrome_path: str,
                 chrome_profile: str, windmill_extension_id: str, display_limit: int) -> None:
        self.session_id = session_id
        self.source = source.strip()
        self.language = language or 'auto'
        self.translate = translate
        self.export_translation = export_translation
        self.capture_mode = capture_mode or 'python'
        self.asr_backend = asr_backend
        self.asr_model = asr_model
        self.translation_base_url = translation_base_url.strip()
        self.translation_model = translation_model.strip()
        self.translation_prompt = translation_prompt.strip()
        self.input_proxy = input_proxy.strip()
        self.chrome_path = chrome_path.strip()
        self.chrome_profile = chrome_profile.strip() or 'Default'
        self.windmill_extension_id = windmill_extension_id.strip()
        self.display_limit = max(3, int(display_limit))
        self.entries: list[SubtitleEntry] = []
        self.pending_ids: deque[int] = deque()
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.done_event = threading.Event()
        self.runner_thread: Optional[threading.Thread] = None
        self.status = '等待开始'
        self.error = ''
        self.audio_getter = None
        self.audio_getter_type = ''
        self.capture_note = ''
        self.export_path: Optional[Path] = None
        self.export_file = None
        self.export_count = 0
        self.translating = False

    def add_transcript(self, task) -> SubtitleEntry:
        entry = SubtitleEntry(index=len(self.entries) + 1,
                              start=task.time_range[0],
                              end=task.time_range[1],
                              transcript=(task.transcript or '').strip())
        self.entries.append(entry)
        self.pending_ids.append(entry.index)
        return entry

    def finalize_entry(self, task) -> SubtitleEntry:
        if self.pending_ids:
            index = self.pending_ids.popleft()
        else:
            index = len(self.entries)
        if index < 1:
            index = 1
        entry = self.entries[index - 1]
        entry.translation = (task.translation or '').strip()
        entry.finalized = True
        entry.failed = bool(getattr(task, 'translation_failed', False))
        return entry

    def latest_entry(self) -> Optional[SubtitleEntry]:
        return self.entries[-1] if self.entries else None

    def summary_text(self) -> str:
        state = self.status
        if self.error:
            state = f'{state}：{self.error}'
        count = len(self.entries)
        export = str(self.export_path) if self.export_path else '未导出'
        note = f' ｜ {self.capture_note}' if self.capture_note else ''
        return f'状态：{state} ｜ 条目：{count} ｜ 导出：{export}{note}'


class TranscriptRouter:

    def __init__(self, session: MiniSession, translator_queue: Optional[queue.SimpleQueue], final_sink) -> None:
        self.session = session
        self.translator_queue = translator_queue
        self.final_sink = final_sink

    def put(self, task) -> None:
        if task is None:
            if self.translator_queue is not None:
                self.translator_queue.put(None)
            else:
                self.final_sink.put(None)
            return

        transcript = (task.transcript or '').strip()
        if not transcript:
            return

        with self.session.lock:
            self.session.add_transcript(task)
            self.session.status = '翻译中' if self.session.translate else '转写完成'

        if self.translator_queue is not None:
            self.translator_queue.put(task)
        else:
            self.final_sink.put(task)


class FinalSink:

    def __init__(self, session: MiniSession) -> None:
        self.session = session

    @staticmethod
    def _fmt_srt_timestamp(seconds: float) -> str:
        total_ms = max(0, int(round(seconds * 1000)))
        hours, rem = divmod(total_ms, 3_600_000)
        minutes, rem = divmod(rem, 60_000)
        secs, ms = divmod(rem, 1000)
        return f'{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}'

    @staticmethod
    def _normalize_text(text: str) -> str:
        return ' '.join((text or '').split())

    def _write_entry(self, entry: SubtitleEntry) -> None:
        if self.session.export_file is None:
            return

        self.session.export_count += 1
        lines = [str(self.session.export_count),
                 f'{self._fmt_srt_timestamp(entry.start)} --> {self._fmt_srt_timestamp(entry.end)}',
                 self._normalize_text(entry.transcript)]
        if self.session.translate:
            if entry.translation:
                lines.append(self._normalize_text(entry.translation))
            elif entry.failed:
                lines.append('（翻译失败）')
        payload = '\n'.join(lines).strip() + '\n\n'
        self.session.export_file.write(payload)
        self.session.export_file.flush()

    def put(self, task) -> None:
        if task is None:
            with self.session.lock:
                if self.session.export_file is not None:
                    self.session.export_file.close()
                    self.session.export_file = None
                if self.session.stop_event.is_set() and not self.session.error:
                    self.session.status = '已停止'
                elif not self.session.error:
                    if self.session.audio_getter_type == 'stream' and not self.session.entries:
                        self.session.status = '错误'
                        self.session.error = '没有收到可用音频流。网址可能无法直连，或需要代理/cookies。'
                    elif self.session.audio_getter_type == 'chrome' and not self.session.entries:
                        self.session.status = '错误'
                        self.session.error = '没有收到 Chrome 的系统声音。请确认 Chrome 页面已播放，并检查 Windows 默认输出设备。'
                    else:
                        self.session.status = '已完成'
                self.session.done_event.set()
            return

        with self.session.lock:
            entry = self.session.finalize_entry(task)
            self._write_entry(entry)
            if self.session.translate:
                if entry.failed:
                    self.session.status = '翻译失败'
                else:
                    self.session.status = '翻译完成'
            else:
                self.session.status = '完成'


class MiniRunner:

    def __init__(self, session: MiniSession) -> None:
        self.session = session
        self.audio_getter = None
        self.slicer = None
        self.transcriber = None
        self.translator = None
        self.getter_to_slicer = queue.SimpleQueue()
        self.slicer_to_transcriber = queue.SimpleQueue()
        self.transcriber_to_translator = queue.SimpleQueue()
        self.final_sink = FinalSink(session)
        self.router = TranscriptRouter(session,
                                       self.transcriber_to_translator if session.translate else None,
                                       self.final_sink)
        self.worker_threads: list[threading.Thread] = []

    @staticmethod
    def _stop_audio_getter(audio_getter) -> None:
        if audio_getter is None:
            return
        try:
            if isinstance(audio_getter, StreamAudioGetter):
                if audio_getter.ffmpeg_process:
                    audio_getter.ffmpeg_process.kill()
                if audio_getter.ytdlp_process:
                    audio_getter.ytdlp_process.kill()
                if hasattr(audio_getter, 'temp_dir') and os.path.exists(audio_getter.temp_dir):
                    import shutil
                    shutil.rmtree(audio_getter.temp_dir, ignore_errors=True)
            elif isinstance(audio_getter, LocalFileAudioGetter):
                if audio_getter.ffmpeg_process:
                    audio_getter.ffmpeg_process.kill()
            elif isinstance(audio_getter, DeviceAudioGetter):
                if audio_getter.stream:
                    audio_getter.stream.stop_stream()
                    audio_getter.stream.close()
                audio_getter.pyaudio.terminate()
            elif isinstance(audio_getter, SubprocessLoopbackGetter):
                audio_getter.stop_event.set()
                if audio_getter.process and audio_getter.process.poll() is None:
                    audio_getter.process.kill()
                return
        except Exception:
            pass

    def stop(self) -> None:
        self.session.stop_event.set()
        self.session.status = '停止中'
        self._stop_audio_getter(self.audio_getter)
        try:
            self.getter_to_slicer.put(None)
        except Exception:
            pass

    def _init_audio_getter(self):
        source = self.session.source
        if source.lower() == 'device':
            self.session.audio_getter_type = 'device'
            return DeviceAudioGetter(device_index=None, use_mic=False, interval=0.5)
        if is_url(source):
            if self.session.capture_mode == 'chrome':
                result = launch_chrome_playback(
                    source,
                    chrome_path=self.session.chrome_path or None,
                    profile_directory=self.session.chrome_profile,
                    windmill_extension_id=self.session.windmill_extension_id or None,
                )
                self.session.audio_getter_type = 'chrome'
                self.session.capture_note = result.message
                return SubprocessLoopbackGetter()
            self.session.audio_getter_type = 'stream'
            return StreamAudioGetter(url=source, format='ba/wa*', cookies=None,
                                     proxy=self.session.input_proxy or None)
        self.session.audio_getter_type = 'file'
        return LocalFileAudioGetter(file_path=source)

    def _init_slicer(self):
        return AudioSlicer(min_audio_length=0.5,
                           max_audio_length=30.0,
                           target_audio_length=5.0,
                           continuous_no_speech_threshold=1.0,
                           dynamic_no_speech_threshold=True,
                           prefix_retention_length=0.5,
                           vad_threshold=0.35,
                           dynamic_vad_threshold=True)

    def _init_transcriber(self):
        common_args = {
            'transcription_filters': 'emoji_filter,repetition_filter',
            'print_result': False,
            'output_timestamps': False,
            'disable_transcription_context': False,
            'transcription_initial_prompt': None,
        }
        language = None if self.session.language in ('', 'auto', None) else self.session.language
        if self.session.asr_backend == 'Whisper':
            return OpenaiWhisper(model=self.session.asr_model, language=language, **common_args)
        return FasterWhisper(model=self.session.asr_model, language=language, proxy=None, **common_args)

    def _init_translator(self):
        if not self.session.translate:
            return None

        from openai import OpenAI
        import httpx

        base_url = self.session.translation_base_url or DEFAULT_SETTINGS['translation_base_url']
        ClientPool._openai_clients = [OpenAI(api_key='local', base_url=base_url, http_client=httpx.Client(verify=False))]
        ClientPool._openai_index = 0
        ClientPool._google_clients = []
        ClientPool._google_index = 0
        return GPTTranslator(model=self.session.translation_model or DEFAULT_SETTINGS['translation_model'],
                             prompt=self.session.translation_prompt or DEFAULT_SETTINGS['translation_prompt'],
                             history_size=0,
                             use_json_result=False,
                             timeout=10,
                             retry_if_translation_fails=False,
                             debug_mode=False)

    def _open_export_file(self) -> None:
        if not self.session.export_translation:
            self.session.export_path = None
            return
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        path = EXPORT_DIR / f'stream-translator-mini-{stamp}.srt'
        self.session.export_path = path
        self.session.export_file = path.open('w', encoding='utf-8')

    def _start_worker(self, func, *args, **kwargs):
        def runner():
            try:
                func(*args, **kwargs)
            except Exception as exc:
                with self.session.lock:
                    if not self.session.error:
                        self.session.error = str(exc)
                        self.session.status = '错误'
                    self.session.done_event.set()
                output_queue = kwargs.get('output_queue')
                if output_queue is not None:
                    try:
                        output_queue.put(None)
                    except Exception:
                        pass
                print(f'{ERROR}{exc}')

        thread = threading.Thread(target=runner, daemon=True)
        thread.start()
        return thread

    def run(self) -> None:
        try:
            with self.session.lock:
                self.session.status = '初始化中'
                self.session.error = ''
                self.session.done_event.clear()
                self.session.stop_event.clear()

            with ThreadPoolExecutor() as executor:
                audio_future = executor.submit(self._init_audio_getter)
                slicer_future = executor.submit(self._init_slicer)
                transcriber_future = executor.submit(self._init_transcriber)
                translator_future = executor.submit(self._init_translator) if self.session.translate else None

                self.audio_getter = audio_future.result()
                self.slicer = slicer_future.result()
                self.transcriber = transcriber_future.result()
                self.translator = translator_future.result() if translator_future is not None else None

            self._open_export_file()
            with self.session.lock:
                self.session.audio_getter = self.audio_getter
                self.session.translating = bool(self.translator)
                if self.session.stop_event.is_set():
                    self.session.status = '已停止'
                    self.session.done_event.set()
                    return
                self.session.status = '运行中'

            self.worker_threads.append(self._start_worker(self.audio_getter.loop, output_queue=self.getter_to_slicer))
            self.worker_threads.append(
                self._start_worker(self.slicer.loop,
                                   input_queue=self.getter_to_slicer,
                                   output_queue=self.slicer_to_transcriber))
            self.worker_threads.append(
                self._start_worker(self.transcriber.loop,
                                   input_queue=self.slicer_to_transcriber,
                                   output_queue=self.router))
            if self.translator is not None:
                self.worker_threads.append(
                    self._start_worker(self.translator.loop,
                                       input_queue=self.transcriber_to_translator,
                                       output_queue=self.final_sink))

            while not self.session.done_event.wait(timeout=0.2):
                if self.session.stop_event.is_set() and self.session.error:
                    break
            if self.session.stop_event.is_set():
                self.stop()
        except Exception as exc:
            with self.session.lock:
                self.session.error = str(exc)
                self.session.status = '错误'
                if self.session.export_file is not None:
                    try:
                        self.session.export_file.close()
                    except Exception:
                        pass
                    self.session.export_file = None
                self.session.done_event.set()
            print(f'{ERROR}{exc}')
        finally:
            self._stop_audio_getter(self.audio_getter)


def _escape_html(text: str) -> str:
    return html.escape(text or '').replace('\n', '<br>')


def _format_timestamp_range(start: float, end: float) -> str:
    return f'{sec2str(start)} → {sec2str(end)}'


def _render_history(session: MiniSession) -> str:
    with session.lock:
        entries = list(reversed(session.entries[-session.display_limit:]))
        translate = session.translate
        if not entries:
            return (
                "<div class='subtitle-list'>"
                "<div class='subtitle-card'>"
                "<div class='subtitle-time'>等待输入</div>"
                "<div class='subtitle-original subtitle-muted'>请输入网址、文件路径，或 device</div>"
                f"<div class='subtitle-translation subtitle-muted'>{'开启翻译后这里会显示译文' if translate else '未开启翻译'}</div>"
                "</div>"
                "</div>"
            )

        cards: list[str] = []
        for idx, entry in enumerate(entries):
            classes = 'subtitle-card current' if idx == 0 else 'subtitle-card'
            time_text = _format_timestamp_range(entry.start, entry.end)
            if entry.finalized:
                if entry.translation:
                    translation_text = _escape_html(entry.translation)
                elif entry.failed and translate:
                    translation_text = "<span class='subtitle-muted'>（翻译失败）</span>"
                elif translate:
                    translation_text = "<span class='subtitle-muted'>（暂无译文）</span>"
                else:
                    translation_text = "<span class='subtitle-muted'>未开启翻译</span>"
            else:
                translation_text = "<span class='subtitle-muted'>翻译中…</span>" if translate else "<span class='subtitle-muted'>未开启翻译</span>"
            label = '当前' if idx == 0 else f'#{entry.index}'
            cards.append(
                f"<div class='{classes}'>"
                f"<div class='subtitle-time'><span class='subtitle-label'>{label}</span>{time_text}</div>"
                f"<div class='subtitle-original'>{_escape_html(entry.transcript)}</div>"
                f"<div class='subtitle-translation'>{translation_text}</div>"
                f"</div>"
            )
        return f"<div class='subtitle-list'>{''.join(cards)}</div>"


def _snapshot(session_id: str, session: Optional[MiniSession]):
    if session is None:
        return session_id, '等待开始', '', '等待输入…', '未开启翻译', _render_placeholder(), ''
    with session.lock:
        latest = session.latest_entry()
        status_text = session.summary_text()
        export_path = str(session.export_path) if session.export_path else ''
        if latest is None:
            current_original = '等待输入…'
            current_translation = '开启翻译后将显示译文' if session.translate else '未开启翻译'
        else:
            current_original = latest.transcript or '（空白字幕）'
            if latest.finalized:
                if latest.translation:
                    current_translation = latest.translation
                elif latest.failed and session.translate:
                    current_translation = '（翻译失败）'
                elif session.translate:
                    current_translation = '（暂无译文）'
                else:
                    current_translation = '未开启翻译'
            else:
                current_translation = '翻译中…' if session.translate else '未开启翻译'
        return session_id, session.status, status_text, current_original, current_translation, _render_history(session), export_path


def _render_placeholder() -> str:
    return (
        "<div class='subtitle-list'>"
        "<div class='subtitle-card'>"
        "<div class='subtitle-time'>等待开始</div>"
        "<div class='subtitle-original subtitle-muted'>先输入网址或 device，再点击开始。</div>"
        "<div class='subtitle-translation subtitle-muted'>翻译内容会在这里显示。</div>"
        "</div>"
        "</div>"
    )


SESSIONS: dict[str, MiniSession] = {}
RUNNERS: dict[str, MiniRunner] = {}


def _prepare_start_settings(source: str, language: str, translate: bool, export_translation: bool,
                            capture_mode: str, asr_backend: str, asr_model: str,
                            translation_base_url: str, translation_model: str,
                            translation_prompt: str, input_proxy: str, chrome_path: str,
                            chrome_profile: str, windmill_extension_id: str, display_limit: int) -> dict:
    settings = {
        'source': source,
        'language': language,
        'translate': translate,
        'export_translation': export_translation,
        'capture_mode': capture_mode,
        'asr_backend': asr_backend,
        'asr_model': asr_model,
        'translation_base_url': translation_base_url,
        'translation_model': translation_model,
        'translation_prompt': translation_prompt,
        'input_proxy': input_proxy,
        'chrome_path': chrome_path,
        'chrome_profile': chrome_profile,
        'windmill_extension_id': windmill_extension_id,
        'display_limit': display_limit,
    }
    save_settings(settings)
    return settings


def start_run(session_id: str, source: str, language: str, translate: bool, export_translation: bool,
              capture_mode: str, asr_backend: str, asr_model: str, translation_base_url: str,
              translation_model: str, translation_prompt: str, input_proxy: str, chrome_path: str,
              chrome_profile: str, windmill_extension_id: str, display_limit: int):
    session_id = session_id or str(uuid.uuid4())
    source, source_note = _normalize_source_input(source)
    if not source:
        return (session_id, '错误：请先输入网址、文件路径，或 device。', '', '等待输入…', '等待输入…', _render_placeholder(), '')

    capture_mode = capture_mode or 'python'
    _prepare_start_settings(source, language, translate, export_translation, capture_mode, asr_backend, asr_model,
                            translation_base_url, translation_model, translation_prompt, input_proxy, chrome_path,
                            chrome_profile, windmill_extension_id, display_limit)

    old_runner = RUNNERS.get(session_id)
    if old_runner is not None:
        old_runner.stop()

    session = MiniSession(session_id=session_id,
                          source=source,
                          language=language,
                          translate=translate,
                          export_translation=export_translation,
                          capture_mode=capture_mode,
                          asr_backend=asr_backend,
                          asr_model=asr_model,
                          translation_base_url=translation_base_url,
                          translation_model=translation_model,
                          translation_prompt=translation_prompt,
                          input_proxy=input_proxy,
                          chrome_path=chrome_path,
                          chrome_profile=chrome_profile,
                          windmill_extension_id=windmill_extension_id,
                          display_limit=display_limit)
    SESSIONS[session_id] = session

    runner = MiniRunner(session)
    RUNNERS[session_id] = runner
    session.runner_thread = start_daemon_thread(runner.run)

    note = '本地部署，不需要套餐；如果开启翻译，请确保本机已启动本地 OpenAI-compatible 服务。'
    if capture_mode == 'chrome' and is_url(source):
        note = 'Chrome 模式：已准备打开 Chrome 和 Windmill，字幕程序会采集 Windows 默认输出声音。网页若未自动播放，请在 Chrome 中点击播放。\n\n' + note
    elif capture_mode == 'python' and is_url(source):
        note = 'Python 模式：由 yt-dlp 直接抓取网址；代理只填本机可被 Python 访问的 HTTP/SOCKS 代理。\n\n' + note
    if source_note:
        note = f'{source_note}\n\n{note}'
    return (session_id, '正在启动…', note, '等待字幕…', '翻译准备中…' if translate else '未开启翻译', _render_history(session), '')


def stop_run(session_id: str):
    session_id = session_id or str(uuid.uuid4())
    runner = RUNNERS.get(session_id)
    if runner is None:
        session = SESSIONS.get(session_id)
        if session is None:
            return _snapshot(session_id, None)
        return _snapshot(session_id, session)

    runner.stop()
    session = SESSIONS.get(session_id)
    if session is None:
        return _snapshot(session_id, None)
    with session.lock:
        session.status = '停止中'
    return _snapshot(session_id, session)


def refresh_view(session_id: str):
    session_id = session_id or str(uuid.uuid4())
    session = SESSIONS.get(session_id)
    return _snapshot(session_id, session)


def build_ui():
    settings = SETTINGS

    with gr.Blocks(css=CSS, title=f'{APP_NAME} {__version__}') as demo:
        gr.Markdown(
            f"# stream-translator-gpt mini <small style='font-weight: normal; color: #8ea3d9;'>{__version__}</small>")
        gr.Markdown(
            "<div class='mini-note'>本地部署不需要付费套餐。输入网址、语言、是否翻译、是否导出翻译，就能得到一个本地小窗口，显示原字幕和译文。你也可以直接粘贴“标题 + 网址”，程序会自动提取网址。</div>")

        session_state = gr.Textbox(value='', visible=False, interactive=False)

        with gr.Row():
            source = gr.Textbox(label='网址 / 文件路径 / device',
                                value=settings['source'],
                                placeholder='例如 https://...、D:\\video.mp4，或输入 device 采集系统声音',
                                scale=3)
            language = gr.Dropdown(
                choices=['auto', 'zh', 'en', 'ja', 'ko', 'fr', 'de', 'es', 'ru', 'it', 'pt'],
                label='语言',
                value=settings['language'],
                allow_custom_value=True,
                scale=1,
            )
            translate = gr.Checkbox(label='翻译', value=settings['translate'])
            export_translation = gr.Checkbox(label='导出翻译',
                                             value=settings['export_translation'],
                                             info='开启后自动保存到本地 exports 目录；开启翻译时会同时导出原文和译文，未开启翻译时只保存原字幕。')

        capture_mode = gr.Radio(
            choices=[('Python 直连（默认）', 'python'), ('Chrome 播放 + 系统声音采集', 'chrome')],
            label='抓取方式',
            value=settings.get('capture_mode', 'python'),
            info='Python 模式由 yt-dlp 抓流；Chrome 模式用现有 Chrome/Windmill 打开网址，再采集系统播放声音。'
        )

        with gr.Accordion('高级（本地模型）', open=False):
            with gr.Row():
                asr_backend = gr.Radio(choices=['Faster-Whisper', 'Whisper'],
                                       label='转写后端',
                                       value=settings['asr_backend'])
                asr_model = gr.Dropdown(
                    choices=['tiny', 'base', 'small', 'medium', 'large', 'turbo'],
                    label='转写模型',
                    value=settings['asr_model'],
                    allow_custom_value=True,
                )
            with gr.Row():
                translation_base_url = gr.Textbox(label='本地翻译服务地址',
                                                  value=settings['translation_base_url'],
                                                  placeholder='例如 http://127.0.0.1:11434/v1')
                translation_model = gr.Textbox(label='本地翻译模型',
                                               value=settings['translation_model'],
                                               placeholder='例如 qwen2.5:3b')
            with gr.Row():
                input_proxy = gr.Textbox(label='网址代理（可选）',
                                         value=settings.get('input_proxy', ''),
                                         placeholder='例如 http://127.0.0.1:7890；仅用于 Python/yt-dlp 模式')
            with gr.Row():
                chrome_path = gr.Textbox(label='Chrome 路径（可选）',
                                         value=settings.get('chrome_path', ''),
                                         placeholder='留空自动查找 Chrome')
                chrome_profile = gr.Textbox(label='Chrome 配置目录',
                                            value=settings.get('chrome_profile', 'Default'),
                                            placeholder='Default')
                windmill_extension_id = gr.Textbox(label='Windmill 扩展 ID（可选）',
                                                   value=settings.get('windmill_extension_id', ''),
                                                   placeholder='留空自动检测')
            translation_prompt = gr.Textbox(label='翻译提示词',
                                            value=settings['translation_prompt'],
                                            lines=2,
                                            placeholder='例如 Translate the transcript to Chinese. Output only the translation.')
            display_limit = gr.Slider(3, 30, value=settings['display_limit'], step=1, label='历史字幕条数')


        with gr.Row():
            start_btn = gr.Button('开始', variant='primary')
            stop_btn = gr.Button('停止', variant='stop')

        status_line = gr.Markdown(value='状态：等待开始')
        note_line = gr.Markdown(value='')
        export_line = gr.Markdown(value='')

        with gr.Row():
            current_original = gr.Textbox(label='原字幕', lines=4, interactive=False, value='等待开始')
            current_translation = gr.Textbox(label='翻译', lines=4, interactive=False, value='未开启翻译')

        gr.Markdown('## 最近字幕')
        history = gr.HTML(value=_render_placeholder(), elem_id='subtitle_history')

        timer = gr.Timer(0.5, active=True)

        def on_start(session_id, source, language, translate, export_translation, capture_mode, asr_backend, asr_model,
                     translation_base_url, translation_model, translation_prompt, input_proxy, chrome_path,
                     chrome_profile, windmill_extension_id, display_limit):
            new_session_id, status, note, original, translated, history_html, export_path = start_run(
                session_id, source, language, translate, export_translation, capture_mode, asr_backend, asr_model,
                translation_base_url, translation_model, translation_prompt, input_proxy, chrome_path, chrome_profile,
                windmill_extension_id, int(display_limit))
            export_msg = f'导出文件：{export_path}' if export_path else ''
            return new_session_id, f'状态：{status}', note, original, translated, history_html, export_msg

        def on_stop(session_id):
            new_session_id, status, note, original, translated, history_html, export_path = stop_run(session_id)
            export_msg = f'导出文件：{export_path}' if export_path else ''
            return new_session_id, f'状态：{status}', note, original, translated, history_html, export_msg

        def on_refresh(session_id):
            new_session_id, status, note, original, translated, history_html, export_path = refresh_view(session_id)
            export_msg = f'导出文件：{export_path}' if export_path else ''
            return new_session_id, f'状态：{status}', note, original, translated, history_html, export_msg

        start_btn.click(on_start,
                        inputs=[session_state, source, language, translate, export_translation, capture_mode,
                                asr_backend, asr_model, translation_base_url, translation_model, translation_prompt,
                                input_proxy, chrome_path, chrome_profile, windmill_extension_id, display_limit],
                        outputs=[session_state, status_line, note_line, current_original, current_translation, history,
                                 export_line])
        stop_btn.click(on_stop,
                       inputs=[session_state],
                       outputs=[session_state, status_line, note_line, current_original, current_translation, history,
                                export_line])
        timer.tick(on_refresh,
                   inputs=[session_state],
                   outputs=[session_state, status_line, note_line, current_original, current_translation, history,
                            export_line])

        demo.load(on_refresh,
                  inputs=[session_state],
                  outputs=[session_state, status_line, note_line, current_original, current_translation, history,
                           export_line])

    return demo


def main():
    parser = argparse.ArgumentParser(description='Stream Translator GPT Mini WebUI')
    parser.add_argument('--share', action='store_true', help='Create a public link to your interface (for Colab etc.)')
    parser.add_argument('--no-browser', action='store_true', help='Start the local server without opening a browser.')
    parser.add_argument('--server-port', type=int, default=None, help='Local server port. Uses a free Gradio port if omitted.')
    args = parser.parse_args()

    demo = build_ui()
    demo.queue().launch(inbrowser=not args.no_browser,
                        share=args.share,
                        server_name='127.0.0.1',
                        server_port=args.server_port)


if __name__ == '__main__':
    main()

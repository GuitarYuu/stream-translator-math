from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


# This is the installed Windmill extension ID observed in the user's Chrome profile.
WINDMILL_EXTENSION_ID = 'ggackgngljinccllcmbgnpgpllcjepgc'


@dataclass(frozen=True)
class ChromePlaybackResult:
    chrome_path: str
    profile_directory: str
    extension_id: Optional[str]
    command: tuple[str, ...]
    message: str


def _candidate_chrome_paths() -> list[Path]:
    candidates: list[Path] = []
    program_files = os.environ.get('PROGRAMFILES')
    if program_files:
        candidates.append(Path(program_files) / 'Google/Chrome/Application/chrome.exe')
    program_files_x86 = os.environ.get('PROGRAMFILES(X86)')
    if program_files_x86:
        candidates.append(Path(program_files_x86) / 'Google/Chrome/Application/chrome.exe')
    local_app_data = os.environ.get('LOCALAPPDATA')
    if local_app_data:
        candidates.append(Path(local_app_data) / 'Google/Chrome/Application/chrome.exe')
    return candidates


def find_chrome_path(configured_path: str | None = None) -> Path:
    if configured_path and configured_path.strip():
        path = Path(os.path.expandvars(os.path.expanduser(configured_path.strip())))
        if path.is_file():
            return path
        raise FileNotFoundError(f'Chrome executable not found: {path}')

    discovered = shutil.which('chrome')
    if discovered:
        return Path(discovered)

    for path in _candidate_chrome_paths():
        if path.is_file():
            return path

    raise FileNotFoundError('Chrome executable was not found.')


def _default_user_data_dir() -> Path:
    local_app_data = os.environ.get('LOCALAPPDATA')
    if not local_app_data:
        raise FileNotFoundError('LOCALAPPDATA is not available; cannot find the Chrome profile.')
    return Path(local_app_data) / 'Google/Chrome/User Data'


def _read_manifest(manifest_path: Path) -> dict | None:
    try:
        return json.loads(manifest_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return None


def _manifest_is_windmill(manifest_path: Path) -> bool:
    manifest = _read_manifest(manifest_path)
    if not manifest:
        return False
    searchable = ' '.join(str(manifest.get(key, '')) for key in ('name', 'short_name', 'description', 'author'))
    return 'windmill' in searchable.lower()


def _manifest_paths(extension_dir: Path) -> list[Path]:
    if not extension_dir.is_dir():
        return []
    return list(extension_dir.glob('*/manifest.json'))


def find_windmill_extension_id(profile_directory: str = 'Default', configured_id: str | None = None) -> Optional[str]:
    extensions_dir = _default_user_data_dir() / (profile_directory.strip() or 'Default') / 'Extensions'

    if configured_id:
        configured_path = extensions_dir / configured_id.strip()
        if _manifest_paths(configured_path):
            return configured_id.strip()

    known_path = extensions_dir / WINDMILL_EXTENSION_ID
    if _manifest_paths(known_path):
        return WINDMILL_EXTENSION_ID

    if not extensions_dir.is_dir():
        return None

    for extension_dir in sorted(extensions_dir.iterdir()):
        if any(_manifest_is_windmill(path) for path in _manifest_paths(extension_dir)):
            return extension_dir.name
    return None


def build_chrome_command(url: str, chrome_path: str | None = None, profile_directory: str = 'Default',
                         windmill_extension_id: str | None = None) -> ChromePlaybackResult:
    source_url = (url or '').strip()
    if not source_url:
        raise ValueError('A URL is required to open Chrome playback.')

    chrome = find_chrome_path(chrome_path)
    profile = profile_directory.strip() or 'Default'
    extension_id = find_windmill_extension_id(profile, windmill_extension_id)
    command = [str(chrome), f'--profile-directory={profile}', '--new-window', source_url]

    if extension_id:
        command.append(f'chrome-extension://{extension_id}/popup.html')
        message = (
            f'已用 Chrome 的 {profile} 配置打开网址，并打开 Windmill 插件页面。'
            '请回到视频页点击播放；字幕程序会采集 Windows 默认输出声音。'
        )
    else:
        message = (
            f'已用 Chrome 的 {profile} 配置打开网址，但没有找到 Windmill 插件。'
            '请确认插件安装在这个 Chrome 配置中；字幕程序仍会采集 Windows 默认输出声音。'
        )

    return ChromePlaybackResult(
        chrome_path=str(chrome),
        profile_directory=profile,
        extension_id=extension_id,
        command=tuple(command),
        message=message,
    )


def launch_chrome_playback(url: str, chrome_path: str | None = None, profile_directory: str = 'Default',
                           windmill_extension_id: str | None = None) -> ChromePlaybackResult:
    result = build_chrome_command(url, chrome_path, profile_directory, windmill_extension_id)
    creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    subprocess.Popen(result.command, close_fds=True, creationflags=creationflags)
    return result

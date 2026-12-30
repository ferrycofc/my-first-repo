"""检查 GitHub Release，校验下载并在原窗口启动新版。"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen


REPO = "ferrycofc/my-first-repo"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
VERSION_PATTERN = r"[0-9]+\.[0-9]+\.[0-9]+"


class UpdateError(Exception):
    """可以直接展示给用户的更新提示。"""


@dataclass(frozen=True)
class Release:
    tag: str
    url: str
    size: int
    digest: str


def _version(tag):
    if not re.fullmatch(r"v?" + VERSION_PATTERN, tag):
        raise ValueError("版本号格式不对")
    return tuple(int(part) for part in tag.removeprefix("v").split("."))


def cleanup_backups(current):
    """只在正常启动时清理旧版，更新重启时仍可能需要回退。"""
    exe = Path(sys.executable)
    pattern = re.compile(re.escape(exe.name) + rf"\.v({VERSION_PATTERN})\.bak")
    try:
        backups = list(exe.parent.glob("*.bak"))
    except OSError:
        return

    for backup in backups:
        match = pattern.fullmatch(backup.name)
        if not match or _version(match[1]) >= _version(current):
            continue
        try:
            if backup.is_symlink() or not backup.is_file():
                continue
            with backup.open("rb") as file:
                if file.read(2) != b"MZ":  # Windows 可执行文件的头两个字节
                    continue
            backup.unlink()
        except OSError:
            # 文件仍被占用或没有权限时，下次打开再试。
            continue


def find_update(current):
    request = Request(LATEST, headers={"Accept": "application/vnd.github+json"})
    try:
        with urlopen(request, timeout=5) as response:
            data = json.load(response)
        tag = data["tag_name"]
        if data["draft"] or data["prerelease"] or _version(tag) <= _version(current):
            return None

        for asset in data["assets"]:
            if asset["name"] != "hello.exe":
                continue
            url = f"https://github.com/{REPO}/releases/download/{tag}/hello.exe"
            size, digest = asset["size"], asset["digest"]
            if (asset["browser_download_url"] == url
                    and asset["state"] == "uploaded"
                    and type(size) is int and size > 0
                    and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
                return Release(tag, url, size, digest)
            break
    except (OSError, HTTPException) as exc:
        raise UpdateError("连不上 GitHub，先用当前版本吧。") from exc
    except (ValueError, TypeError, KeyError) as exc:
        raise UpdateError("没能读懂新版信息，先用当前版本吧。") from exc
    raise UpdateError("找不到可核对的新版文件，先用当前版本吧。")


def _download(release, path):
    sha256 = hashlib.sha256()
    total = 0
    with urlopen(release.url, timeout=10) as response, path.open("xb") as output:
        while chunk := response.read(64 * 1024):
            total += len(chunk)
            if total > release.size:
                break
            output.write(chunk)
            sha256.update(chunk)
    if total != release.size or "sha256:" + sha256.hexdigest() != release.digest:
        raise UpdateError("新版文件没下完整或已损坏，先用当前版本吧。")


def _restore_backup(backup, exe):
    # 新版启动失败后，Windows 可能还会短暂占用它。
    deadline = time.monotonic() + 3
    while True:
        try:
            backup.replace(exe)
            return
        except OSError as exc:
            if isinstance(exc, PermissionError) and time.monotonic() < deadline:
                time.sleep(0.1)
                continue
            raise UpdateError(
                f"没能自动恢复旧版，请关闭程序后用 {backup.name} 替换 {exe.name}。"
            ) from exc


def install(release, current):
    exe = Path(sys.executable)
    backup = exe.with_name(f"{exe.name}.v{current}.bak")
    try:
        with tempfile.TemporaryDirectory(dir=exe.parent, prefix=".hello-") as folder:
            new = Path(folder) / "hello.exe"
            _download(release, new)

            # Windows 允许运行中的程序改名，但不能直接覆盖它。
            exe.rename(backup)
            try:
                new.rename(exe)
                # 让 PyInstaller 解压新版，并让原终端一直等到新版退出。
                env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
                subprocess.run([exe, "--updated"], env=env, check=True)
            except (OSError, subprocess.CalledProcessError):
                _restore_backup(backup, exe)
                raise
    except (OSError, HTTPException, subprocess.CalledProcessError) as exc:
        raise UpdateError("这次更新没成功，先用当前版本吧。") from exc

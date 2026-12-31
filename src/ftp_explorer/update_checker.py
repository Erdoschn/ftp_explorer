"""GitHub Releases update checks and portable executable updates."""

# 模块职责：更新服务：查询 GitHub Releases、验证版本/下载完整性，并安全启动替换程序的更新流程。
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__

REPO = "Erdoschn/ftp_explorer"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ROOT = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share")) / "FTPExplorer"
SETTINGS = ROOT / "settings.json"
ASSET_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
MAX_UPDATE_BYTES = 250 * 1024 * 1024
STABLE_VERSION = re.compile(r"^v?(\d+\.\d+\.\d+)$")
SHA256_DIGEST = re.compile(r"^sha256:[0-9a-fA-F]{64}$")


# 职责说明：内部辅助函数：封装 version 相关处理，供本模块其他流程调用。
def _version(value):
    match = STABLE_VERSION.fullmatch(str(value))
    return tuple(int(part) for part in match.group(1).split(".")) if match else (0,)


# 职责说明：内部辅助函数：封装 settings 相关处理，供本模块其他流程调用。
def _settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# 职责说明：内部辅助函数：封装 save update snooze 相关处理，供本模块其他流程调用。
def save_update_snooze():
    ROOT.mkdir(parents=True, exist_ok=True)
    data = _settings()
    data["update_snoozed_until"] = int(time.time()) + 7 * 86400
    SETTINGS.write_text(json.dumps(data, indent=2), encoding="utf-8")

# 职责说明：内部辅助函数：封装 developer mode enabled 相关处理，供本模块其他流程调用。
def developer_mode_enabled():
    return bool(_settings().get("developer_mode", False))


# 职责说明：内部辅助函数：封装 save developer mode 相关处理，供本模块其他流程调用。
def save_developer_mode(enabled):
    ROOT.mkdir(parents=True, exist_ok=True)
    data = _settings()
    data["developer_mode"] = bool(enabled)
    temporary = SETTINGS.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temporary, SETTINGS)


# 职责说明：查询 GitHub 最新发行版本并整理可供界面使用的元数据。
def check_latest_release(force=False):
    """Return a newer stable release after validating its tag and asset metadata.

    Set force=True for a user-initiated check that must bypass reminder snoozing.
    """
    if not force and int(_settings().get("update_snoozed_until", 0)) > int(time.time()):
        return None
    request = urllib.request.Request(API, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "FTP-Explorer-Updater"
    })
    with urllib.request.urlopen(request, timeout=8) as response:
        release = json.loads(response.read(1_000_000).decode("utf-8"))

    tag = str(release.get("tag_name", ""))
    match = STABLE_VERSION.fullmatch(tag)
    if not match:
        return None
    version = match.group(1)
    if _version(version) <= _version(__version__):
        return None

    release_url = release.get("html_url", f"https://github.com/{REPO}/releases/latest")
    parsed_release_url = urllib.parse.urlparse(release_url)
    if parsed_release_url.scheme != "https" or parsed_release_url.netloc.lower() != "github.com":
        release_url = f"https://github.com/{REPO}/releases/latest"

    asset = next((a for a in release.get("assets", []) if a.get("name") == "FTPExplorer.exe"), None)
    asset_url = asset.get("browser_download_url") if asset else None
    digest = asset.get("digest") if asset else None

    # Do not silently install an asset without a GitHub-provided SHA-256 digest.
    if not isinstance(digest, str) or not SHA256_DIGEST.fullmatch(digest):
        asset_url = None
        digest = None

    return {
        "version": version,
        "url": release_url,
        "notes": str(release.get("body", "")),
        "asset_url": asset_url,
        "digest": digest,
    }


CHANGELOG_URL = f"https://raw.githubusercontent.com/{REPO}/main/docs/changelog.json"


# 职责说明：读取版本更新记录并转换为展示所需结构。
def fetch_changelog(current_version, latest_version):
    """Fetch maintained Chinese release notes and return only versions in the upgrade path."""
    request = urllib.request.Request(CHANGELOG_URL, headers={
        "Accept": "application/json", "User-Agent": "FTP-Explorer-Updater"
    })
    with urllib.request.urlopen(request, timeout=8) as response:
        final_url = urllib.parse.urlparse(response.geturl())
        if final_url.scheme != "https" or final_url.netloc.lower() != "raw.githubusercontent.com":
            raise ValueError("Changelog source redirected outside the approved GitHub host.")
        payload = json.loads(response.read(500_000).decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("releases"), list):
        raise ValueError("Changelog format is invalid.")
    lower, upper = _version(current_version), _version(latest_version)
    selected = []
    for item in payload["releases"]:
        if not isinstance(item, dict):
            continue
        version = item.get("version")
        title = item.get("title")
        changes = item.get("changes")
        if (isinstance(version, str) and STABLE_VERSION.fullmatch(version)
                and isinstance(title, str) and isinstance(changes, list)
                and all(isinstance(change, str) for change in changes)
                and lower < _version(version) <= upper):
            selected.append({"version": version, "title": title, "changes": changes})
    return sorted(selected, key=lambda item: _version(item["version"]), reverse=True)


# 职责说明：内部辅助函数：封装 open release page 相关处理，供本模块其他流程调用。
def open_release_page(url):
    """Open only HTTPS GitHub release pages in the user's default browser."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.netloc.lower() == "github.com":
        webbrowser.open(url)


# 职责说明：内部辅助函数：封装 desktop directory 相关处理，供本模块其他流程调用。
def _desktop_directory():
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            path = ctypes.create_unicode_buffer(32768)
            result = ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, path)
            if result == 0 and path.value:
                return Path(path.value)
        except (AttributeError, OSError):
            pass
    return Path.home() / "Desktop"


# 职责说明：把指定发行资产下载到桌面并验证文件完整性。
def download_release_to_desktop(release, progress_callback=None):
    """Download the verified standalone EXE to the user's Windows Desktop."""
    version = release.get("version", "")
    if not STABLE_VERSION.fullmatch(version):
        raise ValueError("Update version is invalid.")
    expected = release.get("digest")
    if not isinstance(expected, str) or not SHA256_DIGEST.fullmatch(expected):
        raise ValueError("Update has no valid GitHub SHA-256 digest; download was blocked.")
    url = release.get("asset_url") or ""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in ASSET_HOSTS:
        raise ValueError("Update URL is not an approved HTTPS GitHub release asset.")

    desktop = _desktop_directory()
    desktop.mkdir(parents=True, exist_ok=True)
    target = desktop / f"FTPExplorer-{version}.exe"
    import tempfile
    fd, temporary = tempfile.mkstemp(prefix="FTPExplorer-update-", suffix=".part", dir=desktop)
    os.close(fd)
    digest = hashlib.sha256()
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "FTP-Explorer-Updater"})
        with urllib.request.urlopen(request, timeout=30) as response, open(temporary, "wb") as out:
            final = urllib.parse.urlparse(response.geturl())
            if final.scheme != "https" or final.netloc.lower() not in ASSET_HOSTS:
                raise ValueError("Update redirected outside approved GitHub HTTPS hosts.")
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_UPDATE_BYTES:
                raise ValueError("Update exceeds the maximum permitted download size.")
            total = 0
            expected_bytes = int(content_length) if content_length and content_length.isdigit() else 0
            if progress_callback:
                progress_callback(0, expected_bytes)
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPDATE_BYTES:
                    raise ValueError("Update exceeds the maximum permitted download size.")
                digest.update(chunk)
                out.write(chunk)
                if progress_callback:
                    progress_callback(total, expected_bytes)

        _, _, expected_hex = expected.partition(":")
        if digest.hexdigest().lower() != expected_hex.lower():
            raise ValueError("Update failed SHA-256 integrity verification.")
        os.replace(temporary, target)
        return str(target)
    except Exception:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


# 职责说明：内部辅助函数：封装 update helper script 相关处理，供本模块其他流程调用。
def _update_helper_script():
    """Build a resilient updater that verifies replacement and rolls back on failure."""
    return (
        "param([int]$ProcessId, [string]$DownloadedExe, [string]$InstalledExe, [string]$StatusFile)\n"
        "$ErrorActionPreference = 'Stop'\n"
        "# A fresh PyInstaller one-file process must not reuse the old bootloader environment.\n"
        "$env:PYINSTALLER_RESET_ENVIRONMENT = '1'\n"
        "$log = Join-Path (Split-Path -Parent $StatusFile) 'apply_update.log'\n"
        "function Write-UpdateLog([string]$Message) { Add-Content -LiteralPath $log -Value ('[' + (Get-Date -Format o) + '] ' + $Message) }\n"
        "function Get-Sha256([string]$Path) { return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }\n"
        "$backup = $InstalledExe + '.rollback'\n"
        "$staged = $InstalledExe + '.update-new'\n"
        "$newProcess = $null\n"
        "Write-UpdateLog ('Updater started. Downloaded=' + $DownloadedExe + '; Installed=' + $InstalledExe)\n"
        "try {\n"
        "  # Prove the downloaded binary can initialize before closing the working application.\n"
        "  Write-UpdateLog 'Starting downloaded executable self-test.'\n"
        "  $test = Start-Process -FilePath $DownloadedExe -ArgumentList @('--update-self-test') -PassThru\n"
        "  if (-not $test.WaitForExit(60000)) { Stop-Process -Id $test.Id -Force -ErrorAction SilentlyContinue; throw 'Downloaded application self-test timed out.' }\n"
        "  if ($test.ExitCode -ne 0) { throw ('Downloaded application self-test failed (exit code ' + $test.ExitCode + ').') }\n"
        "  $expectedHash = Get-Sha256 $DownloadedExe\n"
        "  Write-UpdateLog ('Downloaded executable self-test passed; SHA256=' + $expectedHash)\n"
        "  Set-Content -LiteralPath $StatusFile -Value 'ready' -Encoding ASCII\n"
        "  # Wait for the old process to exit completely before touching its executable.\n"
        "  Wait-Process -Id $ProcessId -ErrorAction SilentlyContinue\n"
        "  $deadline = (Get-Date).AddSeconds(30)\n"
        "  while ((Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 250 }\n"
        "  if (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) { throw 'The previous application process did not exit; the installed file was not replaced.' }\n"
        "  # Stage beside the destination so the final replacement stays on the same volume.\n"
        "  Remove-Item -LiteralPath $staged -Force -ErrorAction SilentlyContinue\n"
        "  Copy-Item -LiteralPath $DownloadedExe -Destination $staged -Force\n"
        "  if ((Get-Sha256 $staged) -ne $expectedHash) { throw 'Staged update failed SHA-256 verification.' }\n"
        "  Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue\n"
        "  # Atomic replacement with bounded retries handles transient Windows file locks.\n"
        "  $replaced = $false\n"
        "  for ($attempt = 1; $attempt -le 12; $attempt++) {\n"
        "    try { [System.IO.File]::Replace($staged, $InstalledExe, $backup, $true); $replaced = $true; break }\n"
        "    catch { Write-UpdateLog ('Replace attempt ' + $attempt + ' failed: ' + $_.Exception.Message); Start-Sleep -Milliseconds 750 }\n"
        "  }\n"
        "  if (-not $replaced) { throw 'Could not replace the installed executable after 12 attempts.' }\n"
        "  if ((Get-Sha256 $InstalledExe) -ne $expectedHash) { throw 'Installed executable hash does not match the verified download.' }\n"
        "  Write-UpdateLog 'Installed executable atomically replaced and SHA256 verified.'\n"
        "  # Launch from the original path and ensure it remains alive through startup.\n"
        "  $newProcess = Start-Process -FilePath $InstalledExe -PassThru\n"
        "  if (-not $newProcess.WaitForInputIdle(8000)) { $newProcess.Refresh(); if ($newProcess.HasExited) { throw ('Updated application exited during startup (code ' + $newProcess.ExitCode + ').') } }\n"
        "  Start-Sleep -Seconds 3\n"
        "  $newProcess.Refresh()\n"
        "  if ($newProcess.HasExited) { throw ('Updated application exited during startup (code ' + $newProcess.ExitCode + ').') }\n"
        "  Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue\n"
        "  Write-UpdateLog 'Update completed; replacement process is running.'\n"
        "} catch {\n"
        "  $message = $_.Exception.Message\n"
        "  Write-UpdateLog ('Update failed: ' + $message)\n"
        "  if (Test-Path -LiteralPath $backup) {\n"
        "    if ($newProcess) { $newProcess.Refresh(); if (-not $newProcess.HasExited) { Stop-Process -Id $newProcess.Id -Force -ErrorAction SilentlyContinue } }\n"
        "    Copy-Item -LiteralPath $backup -Destination $InstalledExe -Force\n"
        "    Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue\n"
        "    Write-UpdateLog 'Previous executable restored from rollback copy.'\n"
        "  }\n"
        "  Remove-Item -LiteralPath $staged -Force -ErrorAction SilentlyContinue\n"
        "  $oldProcess = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue\n"
        "  if (-not $oldProcess -and (Test-Path -LiteralPath $InstalledExe)) { Start-Process -FilePath $InstalledExe }\n"
        "  Add-Type -AssemblyName PresentationFramework\n"
        "  [System.Windows.MessageBox]::Show(('Update failed. The previous version was restored when possible.' + [Environment]::NewLine + $message), 'FTP Explorer Update', 'OK', 'Error') | Out-Null\n"
        "}\n"
    )


# 职责说明：下载并校验更新程序，准备安全替换和重启。
def download_and_launch(release, progress_callback=None):
    """Verify and stage a release executable, then launch the platform updater."""
    if not getattr(sys, "frozen", False):
        open_release_page(release["url"])
        return release["url"]

    version = release.get("version", "")
    if not STABLE_VERSION.fullmatch(version):
        raise ValueError("Update version is invalid.")
    expected = release.get("digest")
    if not isinstance(expected, str) or not SHA256_DIGEST.fullmatch(expected):
        raise ValueError("Update has no valid GitHub SHA-256 digest; automatic installation was blocked.")

    url = release.get("asset_url") or ""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in ASSET_HOSTS:
        raise ValueError("Update URL is not an approved HTTPS GitHub release asset.")

    ROOT.mkdir(parents=True, exist_ok=True)
    folder = ROOT / "Updates"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"FTPExplorer-{version}.exe"
    import tempfile
    fd, temporary = tempfile.mkstemp(prefix="ftp-update-", suffix=".part", dir=folder)
    os.close(fd)
    digest = hashlib.sha256()
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "FTP-Explorer-Updater"})
        with urllib.request.urlopen(request, timeout=30) as response, open(temporary, "wb") as out:
            final = urllib.parse.urlparse(response.geturl())
            if final.scheme != "https" or final.netloc.lower() not in ASSET_HOSTS:
                raise ValueError("Update redirected outside approved GitHub HTTPS hosts.")
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_UPDATE_BYTES:
                raise ValueError("Update exceeds the maximum permitted download size.")
            total = 0
            expected_bytes = int(content_length) if content_length and content_length.isdigit() else 0
            if progress_callback:
                progress_callback(0, expected_bytes)
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPDATE_BYTES:
                    raise ValueError("Update exceeds the maximum permitted download size.")
                digest.update(chunk)
                out.write(chunk)
                if progress_callback:
                    progress_callback(total, expected_bytes)

        algorithm, _, expected_hex = expected.partition(":")
        if algorithm.lower() != "sha256" or digest.hexdigest().lower() != expected_hex.lower():
            raise ValueError("Update failed SHA-256 integrity verification.")

        os.replace(temporary, target)
        if sys.platform == "win32":
            # The helper first runs the downloaded EXE in a self-test mode.
            # The current app stays open until that test proves Python can start.
            helper = folder / "apply_update.ps1"
            status_file = folder / f"update-{os.getpid()}.status"
            try:
                status_file.unlink()
            except FileNotFoundError:
                pass
            helper.write_text(_update_helper_script(), encoding="utf-8")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen([
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(helper), "-ProcessId", str(os.getpid()),
                "-DownloadedExe", str(target), "-InstalledExe", sys.executable,
                "-StatusFile", str(status_file),
            ], close_fds=True, creationflags=flags)
            # Do not signal the UI to close until the downloaded executable has
            # demonstrably loaded Python and imported the application modules.
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if status_file.exists():
                    status = status_file.read_text(encoding="utf-8", errors="replace").strip()
                    if status == "ready":
                        return str(target)
                    if status.startswith("failed:"):
                        raise RuntimeError(status.partition(":")[2].strip())
                time.sleep(0.2)
            raise RuntimeError("The updater did not confirm that the downloaded application passed its startup self-test. The current version was left running.")
        else:
            subprocess.Popen([str(target)], close_fds=True)
        return str(target)
    except Exception:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise

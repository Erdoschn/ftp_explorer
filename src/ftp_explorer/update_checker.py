"""GitHub Releases update checks and portable executable updates."""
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


def _version(value):
    match = STABLE_VERSION.fullmatch(str(value))
    return tuple(int(part) for part in match.group(1).split(".")) if match else (0,)


def _settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_update_snooze():
    ROOT.mkdir(parents=True, exist_ok=True)
    data = _settings()
    data["update_snoozed_until"] = int(time.time()) + 7 * 86400
    SETTINGS.write_text(json.dumps(data, indent=2), encoding="utf-8")

def developer_mode_enabled():
    return bool(_settings().get("developer_mode", False))


def save_developer_mode(enabled):
    ROOT.mkdir(parents=True, exist_ok=True)
    data = _settings()
    data["developer_mode"] = bool(enabled)
    temporary = SETTINGS.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temporary, SETTINGS)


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


def open_release_page(url):
    """Open only HTTPS GitHub release pages in the user's default browser."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.netloc.lower() == "github.com":
        webbrowser.open(url)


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
            helper = folder / "apply_update.ps1"
            helper.write_text(
                "param([int]$ProcessId, [string]$DownloadedExe, [string]$InstalledExe)\n"
                "$ErrorActionPreference = 'Stop'\n"
                "try {\n"
                "  Wait-Process -Id $ProcessId -ErrorAction SilentlyContinue\n"
                "  Start-Sleep -Milliseconds 700\n"
                "  Copy-Item -LiteralPath $DownloadedExe -Destination $InstalledExe -Force\n"
                "  Start-Process -FilePath $InstalledExe\n"
                "} catch { Start-Process -FilePath $DownloadedExe }\n",
                encoding="utf-8",
            )
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen([
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(helper), "-ProcessId", str(os.getpid()),
                "-DownloadedExe", str(target), "-InstalledExe", sys.executable,
            ], close_fds=True, creationflags=flags)
        else:
            subprocess.Popen([str(target)], close_fds=True)
        return str(target)
    except Exception:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise

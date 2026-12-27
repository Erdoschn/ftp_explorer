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


def _version(value):
    parts = re.findall(r"\d+", value)
    return tuple(int(part) for part in parts[:4]) if parts else (0,)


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


def check_latest_release():
    if int(_settings().get("update_snoozed_until", 0)) > int(time.time()):
        return None
    request = urllib.request.Request(API, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "FTP-Explorer-Updater"
    })
    with urllib.request.urlopen(request, timeout=8) as response:
        release = json.loads(response.read(1_000_000).decode("utf-8"))
    version = str(release.get("tag_name", "")).lstrip("vV")
    if not version or _version(version) <= _version(__version__):
        return None
    asset = next((a for a in release.get("assets", []) if a.get("name") == "FTPExplorer.exe"), None)
    return {
        "version": version,
        "url": release.get("html_url", f"https://github.com/{REPO}/releases/latest"),
        "notes": str(release.get("body", "")),
        "asset_url": asset.get("browser_download_url") if asset else None,
        "digest": asset.get("digest") if asset else None,
    }


def open_release_page(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.netloc.lower() == "github.com":
        webbrowser.open(url)


def download_and_launch(release):
    if not getattr(sys, "frozen", False):
        open_release_page(release["url"])
        return release["url"]
    url = release.get("asset_url") or ""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in ASSET_HOSTS:
        raise ValueError("Update URL is not an approved HTTPS GitHub release asset.")
    ROOT.mkdir(parents=True, exist_ok=True)
    folder = ROOT / "Updates"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"FTPExplorer-{release['version']}.exe"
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
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                out.write(chunk)
        expected = release.get("digest")
        if expected:
            algorithm, _, expected_hex = expected.partition(":")
            if algorithm.lower() != "sha256" or digest.hexdigest().lower() != expected_hex.lower():
                raise ValueError("Update failed SHA-256 integrity verification.")
        os.replace(temporary, target)
        if sys.platform == "win32":
            # Wait for the running app to exit, replace its executable, then restart it.
            helper = folder / "apply_update.ps1"
            helper.write_text(
                "$ErrorActionPreference = 'Stop'\n"
                "param([int]$ProcessId, [string]$DownloadedExe, [string]$InstalledExe)\n"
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

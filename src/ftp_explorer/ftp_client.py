"""FTP protocol operations. This module intentionally contains no Tkinter code."""

from __future__ import annotations

import ftplib
import os
import re
import ssl
import tempfile
import threading
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit


class FTPSUnavailable(RuntimeError):
    """Server explicitly rejected AUTH TLS; safe to offer a user-confirmed fallback."""


class DownloadCancelled(Exception):
    """Raised when the user cancels a file transfer at a data-block boundary."""


@dataclass(frozen=True)
class FTPSettings:
    """Immutable connection parameters; password is excluded from repr output."""

    host: str
    port: int
    username: str = "anonymous"
    password: str = field(default="", repr=False)
    initial_path: str = "/"


def parse_ftp_url(raw_url: str) -> FTPSettings:
    """Parse an FTP(S) URL and reject control characters before issuing commands."""
    parsed = urlsplit(raw_url.strip())
    if parsed.scheme.lower() not in ("ftp", "ftps"):
        raise ValueError("URL must start with ftp:// or ftps://")
    if not parsed.hostname:
        raise ValueError("Missing FTP hostname")
    try:
        port = parsed.port or 21
    except ValueError as exc:
        raise ValueError("Invalid FTP port") from exc
    path = unquote(parsed.path or "/")
    if not path.startswith("/"):
        path = "/" + path
    username = unquote(parsed.username or "anonymous")
    password = unquote(parsed.password or "")
    for label, value in (("username", username), ("password", password), ("path", path)):
        if any(char in value for char in ("\r", "\n", "\x00")):
            raise ValueError(f"FTP {label} contains unsupported control characters")
    return FTPSettings(
        host=parsed.hostname,
        port=port,
        username=username,
        password=password,
        initial_path=path,
    )


def parse_list_line(line: str) -> dict | None:
    """Parse common Unix and Windows FTP LIST rows; return None if unknown."""
    # Unix: permissions links owner group size month day year-or-time name
    unix = re.match(
        r"^([bcdlps-][rwxStTs-]{9})\s+\d+\s+\S+\s+\S+\s+(\d+)\s+"
        r"([A-Za-z]{3}\s+\d{1,2}\s+(?:\d{4}|\d{1,2}:\d{2}))\s+(.+)$",
        line,
    )
    if unix:
        permissions, size, modified, name = unix.groups()
        if name in (".", ".."):
            return None
        if permissions.startswith("l") and " -> " in name:
            name = name.split(" -> ", 1)[0]
        return {
            "name": name,
            "type": "Folder" if permissions.startswith("d") else "File",
            "size": "" if permissions.startswith("d") else size,
            "modified": modified,
        }

    # Windows IIS-style: 01-23-24  03:45PM <DIR> folder OR ... 1234 file
    windows = re.match(
        r"^(\d{2}-\d{2}-\d{2,4})\s+(\d{1,2}:\d{2}[AP]M)\s+(<DIR>|\d+)\s+(.+)$",
        line,
        re.IGNORECASE,
    )
    if windows:
        date, time, size_or_dir, name = windows.groups()
        is_dir = size_or_dir.upper() == "<DIR>"
        return {
            "name": name,
            "type": "Folder" if is_dir else "File",
            "size": "" if is_dir else size_or_dir,
            "modified": f"{date} {time}",
        }
    return None


class FTPClient:
    """Manage one FTP or explicit-FTPS session and its remote file operations."""

    def __init__(self, settings: FTPSettings, passive: bool = True, timeout: int = 20, secure: bool = True):
        self.settings = settings
        self.passive = passive
        self.timeout = timeout
        self.secure = secure
        self.ftp: ftplib.FTP | ftplib.FTP_TLS | None = None

    def connect(self, progress_callback=None) -> None:
        """Establish and authenticate the control connection, reporting completed phases."""
        def report(value):
            if progress_callback is not None:
                progress_callback(value)
        if self.secure:
            ftp = ftplib.FTP_TLS(timeout=self.timeout, encoding="utf-8", context=ssl.create_default_context())
        else:
            ftp = ftplib.FTP(timeout=self.timeout, encoding="utf-8")
        try:
            ftp.connect(self.settings.host, self.settings.port)
            report(0.18)
            if self.secure:
                try:
                    ftp.auth()
                except ftplib.error_perm as exc:
                    # Only explicit "AUTH TLS unsupported" responses may trigger a downgrade prompt.
                    if str(exc)[:3] in {"500", "502", "504"}:
                        raise FTPSUnavailable(str(exc)) from exc
                    raise
                report(0.38)
            ftp.login(self.settings.username, self.settings.password)
            report(0.62 if self.secure else 0.72)
            if self.secure:
                ftp.prot_p()
                report(0.84)
            ftp.set_pasv(self.passive)
            report(1.0)
        except Exception:
            ftp.close()
            raise
        self.ftp = ftp

    def close(self) -> None:
        """Close the active session, tolerating servers that reject QUIT."""
        if self.ftp is None:
            return
        try:
            self.ftp.quit()
        except Exception:
            self.ftp.close()
        finally:
            self.ftp = None

    def __enter__(self) -> "FTPClient":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def _require_connection(self) -> ftplib.FTP:
        if self.ftp is None:
            raise RuntimeError("FTP client is not connected")
        return self.ftp

    @staticmethod
    def _validate_command_argument(value: str, label: str) -> None:
        if any(char in value for char in ("\r", "\n", "\x00")):
            raise ValueError(f"{label} contains unsupported control characters")

    def list_directory(self, path: str, progress_callback=None) -> list[dict]:
        """Change to path and return normalized MLSD or supported LIST entries."""
        def report(value):
            if progress_callback is not None:
                progress_callback(value)
        ftp = self._require_connection()
        self._validate_command_argument(path, "Remote path")
        ftp.cwd(path)
        report(0.2)
        try:
            entries = []
            for name, facts in ftp.mlsd():
                if name in (".", ".."):
                    continue
                kind = facts.get("type", "unknown")
                entries.append({
                    "name": name,
                    "type": "Folder" if kind == "dir" else "File" if kind == "file" else kind,
                    "size": facts.get("size", ""),
                    "modified": facts.get("modify", ""),
                })
                # Directory size is unknown until the server closes the listing.
                # Advance on real entries, approaching (but never reaching) completion.
                received = len(entries)
                report(0.2 + 0.72 * (1.0 - 1.0 / (1.0 + received / 18.0)))
            report(1.0)
            return entries
        except ftplib.all_errors as mlsd_error:
            report(0.48)
            mlsd_error_text = str(mlsd_error)

        lines: list[str] = []
        try:
            def collect_line(line):
                lines.append(line)
                received = len(lines)
                report(0.48 + 0.44 * (1.0 - 1.0 / (1.0 + received / 18.0)))
            ftp.retrlines("LIST", collect_line)
            report(1.0)
        except ftplib.all_errors as list_error:
            raise RuntimeError(
                f"Directory listing failed. MLSD: {mlsd_error_text}; LIST: {list_error}"
            ) from list_error
        return [entry for line in lines if (entry := parse_list_line(line)) is not None]

    def download_file(
        self, remote_directory: str, filename: str, destination: str,
        progress_callback=None, total_size_hint=None,
        pause_event: threading.Event | None = None,
        cancel_event: threading.Event | None = None,
    ) -> str:
        """Download atomically, supporting pause and cancellation between data blocks.

        progress_callback receives (transferred_bytes, total_bytes). A cleared
        pause_event suspends consumption of incoming blocks; cancel_event aborts
        the transfer and removes the temporary file without replacing destination.
        """
        ftp = self._require_connection()
        if any(char in filename for char in ("\\r", "\\n", "\\x00")):
            raise ValueError("Remote filename contains unsupported control characters")
        self._validate_command_argument(remote_directory, "Remote path")
        ftp.cwd(remote_directory)
        try:
            total_size = int(total_size_hint) if total_size_hint not in (None, "") else None
        except (TypeError, ValueError):
            total_size = None
        try:
            reported_size = ftp.size(filename)
            if reported_size is not None:
                total_size = int(reported_size)
        except ftplib.all_errors:
            # SIZE is optional on some FTP servers; retain the size from MLSD if available.
            pass
        destination = os.path.abspath(destination)
        directory = os.path.dirname(destination) or os.curdir
        prefix = f".{os.path.basename(destination)}."
        fd, temporary_path = tempfile.mkstemp(prefix=prefix, suffix=".part", dir=directory)
        os.close(fd)
        transferred = 0
        try:
            with open(temporary_path, "wb") as output:
                def write_block(block):
                    nonlocal transferred
                    # Wait without touching Tk or the FTP control socket. The worker
                    # resumes as soon as the UI sets pause_event again.
                    while pause_event is not None and not pause_event.wait(timeout=0.1):
                        if cancel_event is not None and cancel_event.is_set():
                            raise DownloadCancelled("Download cancelled by user")
                    if cancel_event is not None and cancel_event.is_set():
                        raise DownloadCancelled("Download cancelled by user")
                    output.write(block)
                    transferred += len(block)
                    if progress_callback:
                        progress_callback(transferred, total_size)
                ftp.retrbinary("RETR " + filename, write_block)
            os.replace(temporary_path, destination)
            if progress_callback:
                progress_callback(transferred, total_size if total_size is not None else transferred)
            return destination
        except Exception:
            try:
                os.remove(temporary_path)
            except OSError:
                pass
            raise

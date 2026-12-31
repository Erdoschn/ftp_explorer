"""FTP protocol operations. This module intentionally contains no Tkinter code."""

# 模块职责：FTP/FTPS 服务层：解析地址、建立安全连接、读取远程目录并可靠下载文件；不依赖 Tkinter。

from __future__ import annotations

import ftplib
import os
import re
import socket
import ssl
import time
import tempfile
import threading
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit


# The server may take longer to finalize a large RETR after the data socket closes.
# Keep this independent from the data-channel inactivity timeout and normal commands.
FINAL_REPLY_TIMEOUT = 300


class FTPSUnavailable(RuntimeError):
    """Server explicitly rejected AUTH TLS; safe to offer a user-confirmed fallback."""


class DownloadCancelled(Exception):
    """Raised when the user cancels a file transfer at a data-block boundary."""


class DownloadIntegrityError(IOError):
    """Raised when the received file does not match the server-reported size."""


class DownloadFinalReplyError(IOError):
    """Raised when the data stream ends but FTP completion cannot be confirmed."""


@dataclass(frozen=True)
class FTPSettings:
    """Immutable connection parameters; password is excluded from repr output."""

    host: str
    port: int
    username: str = "anonymous"
    password: str = field(default="", repr=False)
    initial_path: str = "/"
    secure: bool = True


# 职责说明：解析 FTP/FTPS URL，提取主机、端口、凭据和远程路径。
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
        secure=parsed.scheme.lower() == "ftps",
    )


# 职责说明：解析传统 LIST 命令的一行文本，提取文件元数据。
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

    # 职责说明：初始化控制器状态、加载本地偏好并启动界面与定时事件处理。
    def __init__(self, settings: FTPSettings, passive: bool = True, timeout: int = 20, secure: bool = True, diagnostic_callback=None):
        self.settings = settings
        self.passive = passive
        self.timeout = timeout
        self.secure = secure
        self.diagnostic_callback = diagnostic_callback
        self.ftp: ftplib.FTP | ftplib.FTP_TLS | None = None
        # MLSD capability is cached only for this authenticated session.
        self._mlsd_unsupported = False

    # 职责说明：内部辅助函数：封装 diagnostic 相关处理，供本模块其他流程调用。
    def _diagnostic(self, message: str) -> None:
        if self.diagnostic_callback is not None:
            self.diagnostic_callback(message)

    # 职责说明：建立 FTP/FTPS 会话并执行登录及传输模式配置。
    def connect(self, progress_callback=None) -> None:
        """Establish and authenticate the control connection with phase diagnostics."""
        # 职责说明：内部辅助函数：封装 report 相关处理，供本模块其他流程调用。
        def report(value):
            if progress_callback is not None:
                progress_callback(value)
        # A reconnect starts a new capability-detection session.
        self._mlsd_unsupported = False
        if self.secure:
            ftp = ftplib.FTP_TLS(timeout=self.timeout, encoding="utf-8", context=ssl.create_default_context())
        else:
            ftp = ftplib.FTP(timeout=self.timeout, encoding="utf-8")
        # 职责说明：内部辅助函数：封装 run phase 相关处理，供本模块其他流程调用。
        def run_phase(name, action, start, end):
            # Log actual elapsed time and the exact protocol phase that failed.
            report(start)
            started = time.monotonic()
            self._diagnostic(f"[FTP] {name}: started")
            try:
                result = action()
            except Exception as exc:
                elapsed = time.monotonic() - started
                self._diagnostic(
                    f"[FTP] {name}: FAILED after {elapsed:.3f}s; "
                    f"{type(exc).__name__}: {exc}"
                )
                raise
            elapsed = time.monotonic() - started
            self._diagnostic(f"[FTP] {name}: completed in {elapsed:.3f}s")
            if result is not None and name in {"TCP connect", "FTP login"}:
                self._diagnostic(f"[FTP] {name} server reply: {result}")
            report(end)
            return result

        self._diagnostic(
            f"[FTP] Starting {'explicit FTPS' if self.secure else 'plain FTP'} "
            f"connection to {self.settings.host}:{self.settings.port}; "
            f"socket timeout={self.timeout}s; passive mode={self.passive}"
        )
        try:
            dns_started = time.monotonic()
            self._diagnostic(f"[DNS] Resolving {self.settings.host}...")
            try:
                addresses = socket.getaddrinfo(self.settings.host, self.settings.port, type=socket.SOCK_STREAM)
            except Exception as exc:
                self._diagnostic(
                    f"[DNS] FAILED after {time.monotonic() - dns_started:.3f}s; "
                    f"{type(exc).__name__}: {exc}"
                )
                raise
            unique_addresses = list(dict.fromkeys(item[4][0] for item in addresses))
            self._diagnostic(
                f"[DNS] Resolved in {time.monotonic() - dns_started:.3f}s: "
                f"{', '.join(unique_addresses)}"
            )
            if self.secure:
                run_phase("TCP connect", lambda: ftp.connect(self.settings.host, self.settings.port), 0.00, 0.20)
                try:
                    run_phase("TLS AUTH handshake", ftp.auth, 0.20, 0.42)
                except ftplib.error_perm as exc:
                    # Only explicit "AUTH TLS unsupported" responses may trigger a downgrade prompt.
                    if str(exc)[:3] in {"500", "502", "504"}:
                        raise FTPSUnavailable(str(exc)) from exc
                    raise
                run_phase("FTP login", lambda: ftp.login(self.settings.username, self.settings.password), 0.42, 0.68)
                run_phase("TLS data-channel protection (PROT P)", ftp.prot_p, 0.68, 0.86)
                run_phase("Passive-mode setup", lambda: ftp.set_pasv(self.passive), 0.86, 0.99)
            else:
                run_phase("TCP connect", lambda: ftp.connect(self.settings.host, self.settings.port), 0.00, 0.34)
                run_phase("FTP login", lambda: ftp.login(self.settings.username, self.settings.password), 0.34, 0.76)
                run_phase("Passive-mode setup", lambda: ftp.set_pasv(self.passive), 0.76, 0.99)

        except Exception:
            ftp.close()
            raise
        self.ftp = ftp
        self._diagnostic("[FTP] Control connection established successfully")

    # 职责说明：关闭底层 FTP 控制连接和数据会话资源。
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

    # 职责说明：内部辅助函数：封装 enter   相关处理，供本模块其他流程调用。
    def __enter__(self) -> "FTPClient":
        self.connect()
        return self

    # 职责说明：内部辅助函数：封装 exit   相关处理，供本模块其他流程调用。
    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    # 职责说明：内部辅助函数：封装 require connection 相关处理，供本模块其他流程调用。
    def _require_connection(self) -> ftplib.FTP:
        if self.ftp is None:
            raise RuntimeError("FTP client is not connected")
        return self.ftp

    @staticmethod
    def _validate_command_argument(value: str, label: str) -> None:
        if any(char in value for char in ("\r", "\n", "\x00")):
            raise ValueError(f"{label} contains unsupported control characters")

    # 职责说明：读取远程目录，优先使用结构化列表并在需要时回退。
    def list_directory(self, path: str, progress_callback=None) -> list[dict]:
        """Change to path and return normalized MLSD or supported LIST entries."""
        # 职责说明：内部辅助函数：封装 report 相关处理，供本模块其他流程调用。
        def report(value):
            if progress_callback is not None:
                progress_callback(value)
        ftp = self._require_connection()
        self._validate_command_argument(path, "Remote path")
        # One continuous directory phase: change directory, retrieve listing,
        # then let the outer operation report 100% after its UI callback succeeds.
        report(0.0)
        self._diagnostic(f"[FTP] Directory change (CWD): {path}")
        started = time.monotonic()
        try:
            reply = ftp.cwd(path)
        except Exception as exc:
            self._diagnostic(f"[FTP] CWD FAILED after {time.monotonic() - started:.3f}s; {type(exc).__name__}: {exc}")
            raise
        self._diagnostic(f"[FTP] CWD completed in {time.monotonic() - started:.3f}s; server reply: {reply}")
        report(0.18)
        mlsd_error_text = None
        if self._mlsd_unsupported:
            self._diagnostic("[FTP] MLSD is unsupported for this session; skipping MLSD and using LIST")
        else:
            try:
                # FTP servers do not expose the total entry count. Hold at this phase
                # boundary while entries stream instead of inventing a percentage.
                entries = []
                listing_started = time.monotonic()
                self._diagnostic("[FTP] Directory listing: trying MLSD")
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
                self._diagnostic(f"[FTP] MLSD completed in {time.monotonic() - listing_started:.3f}s; {len(entries)} entries")
                report(0.99)
                return entries
            except ftplib.all_errors as mlsd_error:
                mlsd_error_text = str(mlsd_error)
                # Cache only explicit command-not-understood / unsupported replies.
                # Transient network, permission, and data-channel errors are retried
                # on the next directory request rather than poisoning the session.
                reply_code = str(mlsd_error)[:3]
                if isinstance(mlsd_error, ftplib.error_perm) and reply_code in {"500", "501", "502", "504"}:
                    self._mlsd_unsupported = True
                    self._diagnostic(
                        f"[FTP] MLSD unsupported by server (reply {reply_code}); "
                        "using LIST for the remainder of this session"
                    )
                else:
                    self._diagnostic(
                        f"[FTP] MLSD failed after {time.monotonic() - listing_started:.3f}s; "
                        f"{type(mlsd_error).__name__}: {mlsd_error}; trying LIST fallback"
                    )

        lines: list[str] = []
        try:
            # Once MLSD is rejected, stay on LIST for this authenticated session.
            list_started = time.monotonic()
            ftp.retrlines("LIST", lines.append)
            parsed = [entry for line in lines if (entry := parse_list_line(line)) is not None]
            self._diagnostic(
                f"[FTP] LIST completed in {time.monotonic() - list_started:.3f}s; "
                f"{len(lines)} raw rows, {len(parsed)} parsed entries"
            )
            report(0.99)
            return parsed
        except ftplib.all_errors as list_error:
            self._diagnostic(f"[FTP] LIST fallback failed; {type(list_error).__name__}: {list_error}")
            if mlsd_error_text is not None:
                raise RuntimeError(
                    f"Directory listing failed. MLSD: {mlsd_error_text}; LIST: {list_error}"
                ) from list_error
            raise

    # 职责说明：在目标文件暂时被 Windows 占用时有限重试原子替换。
    def _replace_with_retry(
        self, temporary_path: str, destination: str,
        cancel_event: threading.Event | None = None,
    ) -> None:
        """Atomically commit a completed download, retrying transient Windows locks.

        Windows antivirus scanners and other processes can briefly hold either
        path open. Retry only sharing/access failures, with a bounded delay;
        never delete or move the previous destination as a workaround.
        """
        retry_delays = (0.25, 0.5, 1.0, 2.0, 2.0)
        for attempt in range(len(retry_delays) + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled("Download cancelled before file commit")
            try:
                os.replace(temporary_path, destination)
                return
            except OSError as exc:
                retryable = (
                    isinstance(exc, PermissionError)
                    or getattr(exc, "winerror", None) in {5, 32, 33}
                )
                if not retryable or attempt >= len(retry_delays):
                    raise
                delay = retry_delays[attempt]
                self._diagnostic(
                    f"[DOWNLOAD] Commit temporarily blocked ({type(exc).__name__}: {exc}); "
                    f"retry {attempt + 1}/{len(retry_delays)} in {delay:.2f}s"
                )
                if cancel_event is not None:
                    if cancel_event.wait(delay):
                        raise DownloadCancelled("Download cancelled while waiting to commit") from exc
                else:
                    time.sleep(delay)

    # 职责说明：将远程文件分块写入临时文件，校验后再提交到目标路径。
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
        phase_started = time.monotonic()
        self._diagnostic(f"[DOWNLOAD] CWD {remote_directory}: started")
        try:
            reply = ftp.cwd(remote_directory)
            self._diagnostic(
                f"[DOWNLOAD] CWD completed in {time.monotonic() - phase_started:.3f}s; "
                f"server reply: {reply}"
            )
        except Exception as exc:
            self._diagnostic(
                f"[DOWNLOAD] CWD FAILED after {time.monotonic() - phase_started:.3f}s; "
                f"{type(exc).__name__}: {exc}"
            )
            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled("Download cancelled by user") from exc
            raise
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled("Download cancelled by user")
        try:
            total_size = int(total_size_hint) if total_size_hint not in (None, "") else None
        except (TypeError, ValueError):
            total_size = None
        # TYPE I is mandatory for byte-exact transfers. FTP sessions may still be
        # in ASCII mode after a previous listing or server-side command; relying on
        # the server default can silently corrupt binary files.
        type_started = time.monotonic()
        try:
            type_reply = ftp.voidcmd("TYPE I")
        except ftplib.all_errors as exc:
            self._diagnostic(
                f"[DOWNLOAD] TYPE I failed after {time.monotonic() - type_started:.3f}s; "
                f"{type(exc).__name__}: {exc}"
            )
            raise
        self._diagnostic(
            f"[DOWNLOAD] Binary transfer mode (TYPE I) enabled in "
            f"{time.monotonic() - type_started:.3f}s; server reply={type_reply!r}"
        )
        size_started = time.monotonic()
        try:
            reported_size = ftp.size(filename)
            if reported_size is not None:
                total_size = int(reported_size)
            self._diagnostic(
                f"[DOWNLOAD] SIZE completed in {time.monotonic() - size_started:.3f}s; "
                f"reported size={reported_size!r}; progress total={total_size!r}"
            )
        except ftplib.all_errors as exc:
            # SIZE is optional on some servers; retain the size from MLSD if available.
            self._diagnostic(
                f"[DOWNLOAD] SIZE unavailable after {time.monotonic() - size_started:.3f}s; "
                f"{type(exc).__name__}: {exc}; using listing size={total_size!r}"
            )
        # A cancellation during SIZE/CWD must not create a new partial file.
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled("Download cancelled by user")
        destination = os.path.abspath(destination)
        directory = os.path.dirname(destination) or os.curdir
        prefix = f".{os.path.basename(destination)}."
        fd, temporary_path = tempfile.mkstemp(prefix=prefix, suffix=".part", dir=directory)
        transferred = 0
        self._diagnostic(
            f"[DOWNLOAD] Temporary file created: {temporary_path}; destination={destination}; "
            f"expected bytes={total_size!r}"
        )
        try:
            # Keep the exclusive mkstemp handle open; closing and reopening by
            # path creates a race with scanners and other processes on Windows.
            with os.fdopen(fd, "wb") as output:
                # 职责说明：内部辅助函数：封装 write block 相关处理，供本模块其他流程调用。
                def write_block(block):
                    nonlocal transferred
                    # Wait without touching Tk or the FTP control socket. The worker
                    # resumes as soon as the UI sets pause_event again.
                    while pause_event is not None and not pause_event.wait(timeout=0.1):
                        if cancel_event is not None and cancel_event.is_set():
                            raise DownloadCancelled("Download cancelled by user")
                    if cancel_event is not None and cancel_event.is_set():
                        raise DownloadCancelled("Download cancelled by user")
                    written = output.write(block)
                    if written != len(block):
                        raise OSError(
                            f"Short local write: expected {len(block)} bytes, wrote {written!r}"
                        )
                    transferred += written
                    if progress_callback:
                        progress_callback(transferred, total_size)
                transfer_started = time.monotonic()
                self._diagnostic(
                    f"[DOWNLOAD] RETR {filename}: started; cancellation polling=1s; "
                    f"inactivity timeout={self.timeout}s"
                )
                data_socket = None
                try:
                    # Use the public ftplib transfer primitives so cancellation is
                    # checked even when recv() is blocked waiting for the next packet.
                    data_socket = ftp.transfercmd("RETR " + filename)
                    data_socket.settimeout(min(1.0, float(self.timeout)))
                    last_activity = time.monotonic()
                    while True:
                        if cancel_event is not None and cancel_event.is_set():
                            raise DownloadCancelled("Download cancelled by user")
                        if pause_event is not None and not pause_event.is_set():
                            while not pause_event.wait(timeout=0.1):
                                if cancel_event is not None and cancel_event.is_set():
                                    raise DownloadCancelled("Download cancelled by user")
                            last_activity = time.monotonic()
                        try:
                            block = data_socket.recv(64 * 1024)
                        except socket.timeout:
                            if time.monotonic() - last_activity >= self.timeout:
                                raise TimeoutError(
                                    f"FTP data connection inactive for {self.timeout}s"
                                )
                            continue
                        if not block:
                            break
                        last_activity = time.monotonic()
                        write_block(block)
                    # EOF 只代表数据通道结束；先把已接收内容同步到磁盘，
                    # 再等待独立的 FTP 控制通道最终响应，避免等待超时时丢失缓冲数据。
                    self._diagnostic(
                        f"[DOWNLOAD] Data channel EOF after {time.monotonic() - transfer_started:.3f}s; "
                        f"received={transferred} bytes; waiting for server completion reply"
                    )
                    data_socket.close()
                    data_socket = None
                    output.flush()
                    os.fsync(output.fileno())
                    self._diagnostic(
                        f"[DOWNLOAD] Data payload flushed to disk before final reply; "
                        f"temporary file={temporary_path}; bytes={transferred}"
                    )
                    final_reply_started = time.monotonic()
                    control_socket = getattr(ftp, "sock", None)
                    previous_control_timeout = None
                    self._diagnostic(
                        f"[DOWNLOAD] Final FTP response: waiting for server reply "
                        f"(control socket timeout={FINAL_REPLY_TIMEOUT}s; "
                        f"normal socket timeout={self.timeout}s)"
                    )
                    try:
                        # Temporarily extend only the control-socket read timeout for
                        # the server's post-RETR completion reply. Data-channel
                        # inactivity detection and ordinary FTP commands keep their
                        # existing timeout. Restore the previous value after success.
                        if control_socket is not None:
                            previous_control_timeout = control_socket.gettimeout()
                            control_socket.settimeout(FINAL_REPLY_TIMEOUT)
                        final_reply = ftp.voidresp()
                    except Exception as exc:
                        elapsed = time.monotonic() - final_reply_started
                        self._diagnostic(
                            f"[DOWNLOAD] Final FTP response FAILED after {elapsed:.3f}s; "
                            f"configured wait limit={FINAL_REPLY_TIMEOUT}s; "
                            f"data channel had ended; received={transferred} bytes; "
                            f"{type(exc).__name__}: {exc}"
                        )
                        # voidresp failure leaves the control-channel protocol state
                        # uncertain. Close it without sending QUIT and require reconnect.
                        try:
                            ftp.close()
                        except Exception as close_exc:
                            self._diagnostic(
                                f"[DOWNLOAD] Control connection cleanup failed; "
                                f"{type(close_exc).__name__}: {close_exc}"
                            )
                        if self.ftp is ftp:
                            self.ftp = None
                        raise DownloadFinalReplyError(
                            f"FTP data transfer ended after {transferred} bytes, but the "
                            f"server's final completion reply failed "
                            f"({type(exc).__name__}: {exc}). The temporary file is preserved "
                            f"at {temporary_path}; verify its contents before using it."
                        ) from exc
                    if control_socket is not None and getattr(ftp, "sock", None) is control_socket:
                        try:
                            control_socket.settimeout(previous_control_timeout)
                        except Exception as exc:
                            # The transfer is confirmed, so a timeout-restore failure
                            # must not discard valid file data. Retire the session.
                            self._diagnostic(
                                f"[DOWNLOAD] Could not restore control socket timeout; "
                                f"closing FTP session: {type(exc).__name__}: {exc}"
                            )
                            try:
                                ftp.close()
                            except Exception:
                                pass
                            if self.ftp is ftp:
                                self.ftp = None
                    self._diagnostic(
                        f"[DOWNLOAD] Final FTP response received in "
                        f"{time.monotonic() - final_reply_started:.3f}s; reply={final_reply!r}"
                    )
                except Exception as exc:
                    self._diagnostic(
                        f"[DOWNLOAD] RETR FAILED after {time.monotonic() - transfer_started:.3f}s; "
                        f"received={transferred} bytes; {type(exc).__name__}: {exc}"
                    )
                    raise
                finally:
                    if data_socket is not None:
                        try:
                            data_socket.close()
                        except OSError:
                            pass
                self._diagnostic(
                    f"[DOWNLOAD] RETR completed in {time.monotonic() - transfer_started:.3f}s; "
                    f"received={transferred} bytes; final server reply={final_reply!r}"
                )
                # voidresp() validates the final 2xx FTP reply. Independently
                # validate the byte count before allowing the temporary file to
                # replace an existing destination.
                if total_size is not None and transferred != total_size:
                    raise DownloadIntegrityError(
                        f"Downloaded size mismatch for {filename!r}: "
                        f"server/listing expected {total_size} bytes, received {transferred} bytes"
                    )
                # The server may finish its final reply after the user has
                # already requested cancellation. Check before committing the
                # temporary file to its final destination.
                if cancel_event is not None and cancel_event.is_set():
                    raise DownloadCancelled("Download cancelled by user")
                # 数据通道 EOF 后已在等待最终响应前完成 flush/fsync；
                # 这里不重复同步，直接关闭文件句柄并执行本地大小校验。
            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled("Download cancelled by user")
            actual_size = os.path.getsize(temporary_path)
            if actual_size != transferred:
                raise DownloadIntegrityError(
                    f"Local file size mismatch for {filename!r}: "
                    f"write counter={transferred} bytes, file on disk={actual_size} bytes"
                )
            if total_size is not None and actual_size != total_size:
                raise DownloadIntegrityError(
                    f"Local file size mismatch for {filename!r}: "
                    f"expected {total_size} bytes, file on disk={actual_size} bytes"
                )
            self._diagnostic(
                f"[DOWNLOAD] Integrity checks passed: received={transferred} bytes; "
                f"on-disk={actual_size} bytes; expected={total_size!r}"
            )
            replace_started = time.monotonic()
            self._diagnostic(f"[DOWNLOAD] Commit: replacing {destination} with temporary file")
            try:
                self._replace_with_retry(temporary_path, destination, cancel_event)
            except OSError as exc:
                self._diagnostic(
                    f"[DOWNLOAD] COMMIT FAILED after {time.monotonic() - replace_started:.3f}s; "
                    f"{type(exc).__name__}: {exc}; partial file preserved at {temporary_path}"
                )
                raise
            self._diagnostic(
                f"[DOWNLOAD] COMMIT completed in {time.monotonic() - replace_started:.3f}s; "
                f"final file={destination}; bytes={transferred}"
            )
            if progress_callback:
                try:
                    progress_callback(transferred, total_size if total_size is not None else transferred)
                except Exception as exc:
                    # The file is already committed. A UI/event notification
                    # failure must not turn a successful download into a failed task.
                    self._diagnostic(
                        f"[DOWNLOAD] Post-commit progress notification failed; "
                        f"download remains committed: {type(exc).__name__}: {exc}"
                    )
            return destination
        except DownloadCancelled:
            try:
                os.remove(temporary_path)
                self._diagnostic(f"[DOWNLOAD] Cancelled; temporary file removed: {temporary_path}")
            except OSError as exc:
                self._diagnostic(
                    f"[DOWNLOAD] Cancel cleanup failed for {temporary_path}; "
                    f"{type(exc).__name__}: {exc}"
                )
            raise
        except Exception as exc:
            # If cancellation raced with a socket/server/filesystem error, the
            # explicit user cancellation takes precedence and its partial file
            # must not be left behind.
            if cancel_event is not None and cancel_event.is_set():
                try:
                    os.remove(temporary_path)
                    self._diagnostic(
                        f"[DOWNLOAD] Cancelled during failure; temporary file removed: {temporary_path}"
                    )
                except FileNotFoundError:
                    pass
                except OSError as cleanup_exc:
                    self._diagnostic(
                        f"[DOWNLOAD] Cancel cleanup failed for {temporary_path}; "
                        f"{type(cleanup_exc).__name__}: {cleanup_exc}"
                    )
                raise DownloadCancelled("Download cancelled by user") from exc
            # Preserve the .part file on genuine failures so antivirus
            # interference or a filesystem commit error remains diagnosable.
            self._diagnostic(
                f"[DOWNLOAD] FAILED; received={transferred} bytes; "
                f"temporary file preserved at {temporary_path}; "
                f"{type(exc).__name__}: {exc}"
            )
            raise

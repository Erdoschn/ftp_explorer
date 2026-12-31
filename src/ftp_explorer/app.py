"""Tkinter user interface for FTP Explorer."""

# 模块职责：主界面控制器：把用户操作、Tkinter 控件、后台工作线程和事件队列连接起来；不直接实现 FTP 协议。
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .ftp_client import (
    FTPClient, DownloadCancelled, DownloadFinalReplyError, DownloadIntegrityError,
    FTPSUnavailable, parse_ftp_url,
)
from .i18n import translate
from .sorting import sort_entries_by
from .update_checker import (
    check_latest_release, download_and_launch, download_release_to_desktop, save_update_snooze,
)
from .preferences import (
    developer_mode_enabled, passive_mode_enabled, load_preferences, save_preferences,
)
from .presentation.theme_loader import load_theme


class FTPExplorerApp:
    """Coordinate Tkinter views, serialized FTP work, and asynchronous update events."""

    # 职责说明：初始化控制器状态、加载本地偏好并启动界面与定时事件处理。
    def __init__(self, root: tk.Tk):
        self.root = root
        self.language = load_preferences().get("language", "en")
        if self.language not in {"en", "zh"}:
            self.language = "en"
        self.events = queue.Queue()
        self.settings = None
        self.current_path = "/"
        self.connected = False
        self.busy = False
        self.update_check_in_progress = False
        self._settings_update_dialog = None
        self.status_error = False
        self.status_error_key = "operation_failed"
        self.operation_status = None
        self._connecting = False
        self._url_placeholder_active = True
        self._indicator_phase = False
        self._indicator_level = 0.0
        self._indicator_direction = 1
        self._indicator_after_id = None
        self._operation_progress = 0.0
        self._pending_directory_path = None
        self._pending_directory_snapshot = None
        self._download_pause_event = None
        self._download_cancel_event = None
        self._download_paused = False
        self.download_queue = []
        self._next_download_id = 1
        self._queue_active_task = None
        self._download_manager_dialog = None
        self._download_tree = None
        self.progress_label = None
        self.download_progress = None
        self.download_pause_button = None
        self.download_cancel_button = None
        self.secure = True
        self.ftp_client = None  # Reuse one authenticated session for navigation and downloads.
        self.developer_mode = developer_mode_enabled()
        self.passive_var = tk.BooleanVar(value=passive_mode_enabled())
        self.language_var = tk.StringVar(value="中文" if self.language == "zh" else "English")
        self.entries = []
        self.items = {}
        self.sort_column = None
        self.sort_ascending = True
        self._build_ui()
        self.root.after(100, self._process_events)
        self.root.after(1800, self._check_updates_async)

    # 职责说明：按当前语言解析界面文案，并转发格式化参数。
    def tr(self, key, *args):
        return translate(key, self.language, *args)

    # 职责说明：内部辅助函数：封装 attach entry context menu 相关处理，供本模块其他流程调用。
    def _attach_entry_context_menu(self, entry):
        """Add a native-feeling right-click edit menu to an editable entry."""
        menu = tk.Menu(entry, tearoff=0)

        # 职责说明：内部辅助函数：封装 has selection 相关处理，供本模块其他流程调用。
        def has_selection():
            try:
                return bool(entry.selection_present())
            except (AttributeError, tk.TclError):
                return False

        # 职责说明：内部辅助函数：封装 can paste 相关处理，供本模块其他流程调用。
        def can_paste():
            try:
                entry.clipboard_get()
                return str(entry.cget("state")) != "readonly"
            except tk.TclError:
                return False

        # 职责说明：内部辅助函数：封装 paste 相关处理，供本模块其他流程调用。
        def paste():
            entry.event_generate("<<Paste>>")

        # 职责说明：内部辅助函数：封装 copy 相关处理，供本模块其他流程调用。
        def copy():
            if has_selection():
                entry.event_generate("<<Copy>>")

        # 职责说明：内部辅助函数：封装 delete 相关处理，供本模块其他流程调用。
        def delete():
            if has_selection() and str(entry.cget("state")) != "readonly":
                entry.delete("sel.first", "sel.last")

        # 职责说明：内部辅助函数：封装 select all 相关处理，供本模块其他流程调用。
        def select_all():
            entry.selection_range(0, "end")
            entry.icursor("end")

        menu.add_command(label=self.tr("paste"), command=paste)
        menu.add_command(label=self.tr("copy"), command=copy)
        menu.add_command(label=self.tr("delete"), command=delete)
        menu.add_separator()
        menu.add_command(label=self.tr("select_all"), command=select_all)

        # 职责说明：内部辅助函数：封装 show menu 相关处理，供本模块其他流程调用。
        def show_menu(event):
            entry.focus_set()
            menu.entryconfigure(0, state="normal" if can_paste() else "disabled")
            menu.entryconfigure(1, state="normal" if has_selection() else "disabled")
            menu.entryconfigure(
                2,
                state="normal" if has_selection() and str(entry.cget("state")) != "readonly"
                else "disabled",
            )
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"

        entry.bind("<Button-3>", show_menu, add="+")
        entry._edit_context_menu = menu

    # 职责说明：内部辅助函数：封装 set log visibility 相关处理，供本模块其他流程调用。
    def _set_log_visibility(self):
        if self.developer_mode:
            if not self.log_frame.winfo_manager():
                self.log_frame.pack(side="bottom", fill="x", pady=(12, 0))
        elif self.log_frame.winfo_manager():
            self.log_frame.pack_forget()

    # 职责说明：内部辅助函数：封装 open settings 相关处理，供本模块其他流程调用。
    def open_settings(self):
        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("settings"))
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.grab_set()
        frame, frame_content = self.theme.create_card(dialog, padding=22)
        frame.pack(fill="both", expand=True, padx=12, pady=12)

        ttk.Label(frame_content, text=self.tr("settings_description"), style="Muted.TLabel",
                  wraplength=390).pack(anchor="w", pady=(0, 18))

        ttk.Label(frame_content, text=self.tr("language"), style="Section.TLabel").pack(anchor="w")
        language_var = tk.StringVar(value="中文" if self.language == "zh" else "English")
        language_box = ttk.Combobox(
            frame_content, textvariable=language_var,
            values=("English", "中文"), state="readonly", width=18,
            style="Minimal.TCombobox",
        )
        language_box.pack(anchor="w", fill="x", pady=(5, 16))

        ttk.Label(frame_content, text=self.tr("transfer_mode"), style="Section.TLabel").pack(anchor="w")
        transfer_var = tk.StringVar(value="passive" if self.passive_var.get() else "active")
        options = ttk.Frame(frame_content, style="Card.TFrame")
        options.pack(fill="x", pady=(5, 2))
        ttk.Radiobutton(options, text=self.tr("passive_mode"), value="passive",
                        variable=transfer_var).pack(anchor="w", pady=2)
        ttk.Radiobutton(options, text=self.tr("active_mode"), value="active",
                        variable=transfer_var).pack(anchor="w", pady=2)
        ttk.Label(frame_content, text=self.tr("passive_hint"), style="Muted.TLabel",
                  wraplength=390).pack(anchor="w", pady=(2, 18))

        ttk.Label(frame_content, text=self.tr("advanced_settings"), style="Section.TLabel").pack(anchor="w")
        developer_var = tk.BooleanVar(value=self.developer_mode)
        ttk.Checkbutton(frame_content, text=self.tr("developer_mode"), style="Minimal.TCheckbutton",
                        variable=developer_var).pack(anchor="w", pady=(5, 2))
        ttk.Label(frame_content, text=self.tr("developer_mode_hint"), style="Muted.TLabel",
                  wraplength=390).pack(anchor="w", pady=(0, 14))

        update_row = ttk.Frame(frame_content, style="Card.TFrame")
        update_row.pack(fill="x", pady=(0, 18))
        self.settings_update_button = self.theme.create_button(
            update_row, text=self.tr("check_updates"), style="Quiet.TButton",
            command=lambda: self._check_updates_async(manual=True, settings_dialog=dialog),
        )
        self.settings_update_button.pack(side="left")
        self.settings_update_status = ttk.Label(
            update_row, text="", style="Muted.TLabel",
        )
        self.settings_update_status.pack(side="left", padx=(12, 0))
        self.settings_update_spinner = ttk.Progressbar(
            update_row, mode="determinate", maximum=100, length=42,
        )

        buttons = ttk.Frame(frame_content, style="Card.TFrame")
        buttons.pack(fill="x")

        # 职责说明：内部辅助函数：封装 save 相关处理，供本模块其他流程调用。
        def save():
            enabled = developer_var.get()
            passive = transfer_var.get() == "passive"
            try:
                save_preferences({"passive_mode": passive, "developer_mode": enabled, "language": "zh" if language_var.get() == "中文" else "en"})
            except OSError as exc:
                messagebox.showerror(self.tr("settings"), str(exc), parent=dialog)
                return
            self.passive_var.set(passive)
            self.developer_mode = enabled
            self._set_log_visibility()
            next_language = "zh" if language_var.get() == "中文" else "en"
            dialog.destroy()
            if next_language != self.language:
                self.language = next_language
                self.language_var.set("中文" if next_language == "zh" else "English")
                self._refresh_language()

        self.theme.create_button(buttons, text=self.tr("save"), style="Accent.TButton",
                                  command=save).pack(side="right")
        self.theme.create_button(buttons, text=self.tr("cancel"), style="Quiet.TButton",
                                  command=dialog.destroy).pack(side="right", padx=(0, 8))
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")

    # 职责说明：创建主窗口布局、文件列表、连接区和下载入口。
    def _build_ui(self):
        self.theme = load_theme(self.root)
        self.root.title(self.tr("app_title"))
        self.root.geometry("1280x820")
        self.root.minsize(960, 640)

        content = ttk.Frame(self.root, padding=(26, 20, 26, 20))
        content.pack(fill="both", expand=True)
        self.content = content

        header = ttk.Frame(content)
        header.pack(fill="x", pady=(0, 18))
        brand = ttk.Frame(header)
        brand.pack(side="left", fill="x", expand=True)
        self.header_title = ttk.Label(brand, text="FTP Explorer", style="Title.TLabel")
        self.header_title.pack(anchor="w")
        self.header_subtitle = ttk.Label(brand, text=self.tr("app_subtitle"),
                                         style="Subtitle.TLabel")
        self.header_subtitle.pack(anchor="w", pady=(2, 0))
        self.settings_button = self.theme.create_button(
            header, text=self.tr("settings"), style="Quiet.TButton",
            command=self.open_settings,
        )
        self.settings_button.pack(side="right", padx=(0, 4), pady=5)

        connection, connection_content = self.theme.create_card(content, padding=18)
        connection.pack(fill="x", pady=(0, 14))
        self.connection_title = ttk.Label(connection_content, text=self.tr("connection"), style="Section.TLabel")
        self.connection_title.pack(anchor="w")
        self.connection_hint_label = ttk.Label(connection_content, text=self.tr("connection_hint"), style="Muted.TLabel")
        self.connection_hint_label.pack(anchor="w", pady=(3, 12))
        self.url_label = ttk.Label(connection_content, text=self.tr("url_label"), style="Card.TLabel")
        self.url_label.pack(anchor="w", pady=(0, 5))
        connect_row = ttk.Frame(connection_content, style="Card.TFrame")
        connect_row.pack(fill="x")
        self.url_entry = ttk.Entry(connect_row, width=80)
        # Keep the address field at a stable 80-character width.
        self.url_entry.pack(side="left", padx=(0, 12))
        self.url_entry.insert(0, "ftps://")
        self.url_entry.configure(foreground=self.theme.palette["muted"])
        self.url_entry.bind("<FocusIn>", self._activate_url_entry)
        self.url_entry.bind("<FocusOut>", self._normalize_url_entry)
        self.url_entry.bind("<KeyRelease>", self._mark_url_entry_edited)
        self._attach_entry_context_menu(self.url_entry)

        # Anchor the status and connection controls to the right edge as one group.
        # Packing the children left-to-right preserves their existing relative order.
        connection_actions = ttk.Frame(connect_row, style="Card.TFrame")
        connection_actions.pack(side="right")
        self.status_frame = ttk.Frame(connection_actions, style="Card.TFrame")
        self.status_frame.pack(side="left", padx=(0, 12))
        self.status_indicator = tk.Canvas(self.status_frame, width=16, height=16,
            highlightthickness=0, bd=0, background=self.theme.palette["surface"])
        self.status_indicator.pack(side="left", padx=(0, 7))
        self.status = ttk.Label(self.status_frame, text="", style="Status.TLabel")
        self.status.pack(side="left")
        self.status_warning = ttk.Label(self.status_frame, text="", style="Status.TLabel")
        self.status_warning.pack(side="left")
        self.status_spinner = ttk.Progressbar(self.status_frame, mode="determinate",
            maximum=100, length=54, style="Horizontal.TProgressbar")
        self.status_progress_label = ttk.Label(self.status_frame, text="0%", style="Status.TLabel")
        self.connect_button = self.theme.create_button(connection_actions, text=self.tr("connect"),
                                                style="Accent.TButton", command=self.connect)
        self.connect_button.pack(side="left")
        self.disconnect_button = self.theme.create_button(connection_actions, text=self.tr("disconnect"),
                                                    style="Quiet.TButton", command=self.disconnect)
        self.disconnect_button.pack(side="left", padx=(8, 0))

        toolbar = ttk.Frame(content)
        toolbar.pack(fill="x", pady=(0, 10))
        self.up_button = self.theme.create_icon_button(toolbar, glyph="↑", command=self.go_up,
                                                       tooltip=self.tr("up"))
        self.up_button.pack(side="left", padx=(0, 6))
        self.refresh_button = self.theme.create_icon_button(toolbar, glyph="⟳", command=self.refresh,
                                                             tooltip=self.tr("refresh"))
        self.refresh_button.pack(side="left")
        self.download_button = self.theme.create_button(toolbar, text=self.tr("download"),
                                          style="Accent.TButton", command=self.download)
        self.download_button.pack(side="right")
        self.download_queue_button = self.theme.create_button(
            toolbar, text=self.tr("download_queue_count", 0),
            style="Quiet.TButton", command=self.open_download_manager,
        )
        self.download_queue_button.pack(side="right", padx=(0, 8))

        # Download progress controls live inside the Download Manager so the
        # file browser keeps its full height while transfers are running.
        self.update_progress_dialog = None

        self.path_card, path_content = self.theme.create_card(content, padding=(14, 10))
        self.path_card.pack(fill="x", pady=(0, 10))

        # Reserve the bottom of the content area for diagnostics before the
        # expandable file browser is packed; otherwise the browser can consume
        # the entire cavity and leave this panel clipped out of view.
        self.log_frame, log_content = self.theme.create_card(content, padding=10)
        self.log_title = ttk.Label(log_content, text=self.tr("connection_log"), style="Section.TLabel")
        self.log_title.pack(anchor="w")
        self.log_text = tk.Text(
            log_content, height=7, state="disabled", relief="flat",
            borderwidth=0, padx=8, pady=8, wrap="word",
            background=self.theme.palette["surface"],
            foreground=self.theme.palette["text"],
        )
        self.log_text.pack(fill="both", expand=True, pady=(6, 0))
        self._set_log_visibility()
        self.path_title = ttk.Label(path_content, text=self.tr("remote_path"), style="Muted.TLabel")
        self.path_title.pack(side="left")
        self.path_label = ttk.Label(path_content, text="/", style="Path.TLabel")
        self.path_label.pack(side="left", padx=(10, 0))

        self.file_frame, self.file_content = self.theme.create_card(content, padding=(14, 12))
        self.file_frame.pack(fill="both", expand=True)
        files_header = ttk.Frame(self.file_content, style="Card.TFrame")
        files_header.pack(fill="x", pady=(0, 8))
        self.files_title = ttk.Label(files_header, text=self.tr("remote_files"), style="Section.TLabel")
        self.files_title.pack(side="left")
        self.files_hint_label = ttk.Label(files_header, text=self.tr("files_hint"), style="Muted.TLabel")
        self.files_hint_label.pack(side="right")

        table = ttk.Frame(self.file_content, style="Card.TFrame")
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            table, columns=("name", "type", "size", "modified"),
            show="headings", selectmode="extended",
        )
        for col in ("name", "type", "size", "modified"):
            self.tree.heading(col, text=self.tr(col), command=lambda key=col: self.sort_by_column(key))
        # Configure fixed metadata columns and a filename column that fills the
        # remaining Treeview width as the application window is resized.
        self._configure_file_columns()
        self._restore_column_widths()
        self.tree.bind("<ButtonRelease-1>", self._save_column_widths, add="+")
        scrollbar = self.theme.create_scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.theme.configure_tree(self.tree)
        self.tree.bind("<Double-1>", self.open_selected)


    # 职责说明：内部辅助函数：封装 activate url entry 相关处理，供本模块其他流程调用。
    def _activate_url_entry(self, event=None):
        """Remove the visual FTPS placeholder so pasted URLs replace it directly."""
        if self._url_placeholder_active:
            self.url_entry.delete(0, "end")
            self._url_placeholder_active = False
        self.url_entry.configure(foreground=self.theme.palette["text"])

    # 职责说明：内部辅助函数：封装 mark url entry edited 相关处理，供本模块其他流程调用。
    def _mark_url_entry_edited(self, event=None):
        """Use normal text color as soon as the user edits the address."""
        self._url_placeholder_active = False
        self.url_entry.configure(foreground=self.theme.palette["text"])

    # 职责说明：内部辅助函数：封装 normalize url entry 相关处理，供本模块其他流程调用。
    def _normalize_url_entry(self, event=None):
        """Restore the hint when empty, or add FTPS to a bare hostname."""
        value = self.url_entry.get().strip()
        if not value:
            self.url_entry.delete(0, "end")
            self.url_entry.insert(0, "ftps://")
            self._url_placeholder_active = True
            self.url_entry.configure(foreground=self.theme.palette["muted"])
            return
        self._url_placeholder_active = False
        if not value.lower().startswith(("ftp://", "ftps://")):
            value = "ftps://" + value.lstrip("/")
            self.url_entry.delete(0, "end")
            self.url_entry.insert(0, value)
        self.url_entry.configure(foreground=self.theme.palette["text"])

    # 职责说明：内部辅助函数：封装 change language 相关处理，供本模块其他流程调用。
    def change_language(self, event=None):
        # Compatibility hook; language is now changed from Settings.
        self._refresh_language()

    # 职责说明：内部辅助函数：封装 refresh language 相关处理，供本模块其他流程调用。
    def _refresh_language(self):
        self.root.title(self.tr("app_title"))
        self.header_subtitle.config(text=self.tr("app_subtitle"))
        self.settings_button.config(text=self.tr("settings"))
        self.connection_title.config(text=self.tr("connection"))
        self.connection_hint_label.config(text=self.tr("connection_hint"))
        self.url_label.config(text=self.tr("url_label"))
        self.connect_button.config(text=self.tr("connect"))
        self.disconnect_button.config(text=self.tr("disconnect"))
        self.download_button.config(text=self.tr("download"))
        self.download_queue_button.config(text=self.tr("download_queue_count", len(self.download_queue)))
        # The download controls are created lazily with the Download Manager.
        if self.download_pause_button is not None:
            self.download_pause_button.config(
                text=self.tr("resume_download" if self._download_paused else "pause_download")
            )
        if self.download_cancel_button is not None:
            self.download_cancel_button.config(text=self.tr("cancel_download"))
        self.path_title.config(text=self.tr("remote_path"))
        self.files_title.config(text=self.tr("remote_files"))
        self.files_hint_label.config(text=self.tr("files_hint"))
        self.log_title.config(text=self.tr("connection_log"))
        self._update_sort_headings()
        self._refresh_download_manager()
        self._update_status()

    # 职责说明：内部辅助函数：封装 configure file columns 相关处理，供本模块其他流程调用。
    def _configure_file_columns(self):
        """Keep metadata columns readable and let the filename use remaining width."""
        self.tree.column("name", width=280, minwidth=130, anchor="w", stretch=True)
        self.tree.column("type", width=140, minwidth=100, anchor="w", stretch=False)
        self.tree.column("size", width=120, minwidth=90, anchor="e", stretch=False)
        self.tree.column("modified", width=220, minwidth=150, anchor="w", stretch=False)

    # 职责说明：内部辅助函数：封装 restore column widths 相关处理，供本模块其他流程调用。
    def _restore_column_widths(self):
        saved = load_preferences().get("column_widths", {})
        minimums = {"name": 130, "type": 100, "size": 90, "modified": 150}
        # Older preferences may contain the previous oversized name-column width.
        maximums = {"name": 320}
        if not isinstance(saved, dict):
            return
        for column, minimum in minimums.items():
            try:
                width = int(saved.get(column, self.tree.column(column, "width")))
                width = min(width, maximums.get(column, 1600))
                self.tree.column(column, width=max(minimum, width))
            except (TypeError, ValueError, tk.TclError):
                continue

    # 职责说明：内部辅助函数：封装 save column widths 相关处理，供本模块其他流程调用。
    def _save_column_widths(self, event=None):
        if event is not None and self.tree.identify_region(event.x, event.y) != "separator":
            return
        widths = {column: self.tree.column(column, "width")
                  for column in ("name", "type", "size", "modified")}
        try:
            save_preferences({"column_widths": widths})
        except OSError as exc:
            self.log(self.tr("error_prefix", exc))

    # 职责说明：内部辅助函数：封装 set indicator 相关处理，供本模块其他流程调用。
    def _set_indicator(self, color):
        """Draw a centered circular status lamp with no outline distortion."""
        self.status_indicator.delete("all")
        self.status_indicator.create_oval(2, 2, 14, 14, fill=color, outline=color)

    @staticmethod
    def _blend_hex(start, end, amount):
        """Interpolate two RGB colors for a smooth connection pulse."""
        amount = max(0.0, min(1.0, amount))
        left = tuple(int(start[index:index + 2], 16) for index in (1, 3, 5))
        right = tuple(int(end[index:index + 2], 16) for index in (1, 3, 5))
        return "#" + "".join(f"{round(a + (b - a) * amount):02X}" for a, b in zip(left, right))

    # 职责说明：内部辅助函数：封装 animate connecting indicator 相关处理，供本模块其他流程调用。
    def _animate_connecting_indicator(self):
        """Fade smoothly between two amber tones while the connection is pending."""
        if not self.busy or not self._connecting:
            self._indicator_after_id = None
            return
        self._indicator_level += self._indicator_direction * 0.06
        if self._indicator_level >= 1.0:
            self._indicator_level = 1.0
            self._indicator_direction = -1
        elif self._indicator_level <= 0.0:
            self._indicator_level = 0.0
            self._indicator_direction = 1
        color = self._blend_hex("#F0B429", "#F9E3A2", self._indicator_level)
        self._set_indicator(color)
        self._indicator_after_id = self.root.after(55, self._animate_connecting_indicator)

    # 职责说明：内部辅助函数：封装 update status 相关处理，供本模块其他流程调用。
    def _update_status(self):
        """Render connection state separately from download activity."""
        show_operation = self.busy and self._queue_active_task is None
        if show_operation:
            key = self.operation_status or "working"
            text_color = self.theme.palette["accent"]
            if not self.status_spinner.winfo_manager():
                self.status_spinner.pack(side="left", padx=(8, 0))
                self.status_progress_label.pack(side="left", padx=(5, 0))
            self.status_spinner["value"] = max(0, min(100, self._operation_progress))
            self.status_progress_label.config(text=f"{int(self._operation_progress)}%")
        else:
            self.status_spinner.stop()
            self.status_spinner.pack_forget()
            self.status_progress_label.pack_forget()
            if self.status_error:
                key, text_color = self.status_error_key, self.theme.palette["danger"]
            elif self.connected:
                key, text_color = "connected", self.theme.palette["success"]
            else:
                key, text_color = "disconnected", self.theme.palette["danger"]
        if self._connecting:
            if self._indicator_after_id is None:
                self._animate_connecting_indicator()
        else:
            if self._indicator_after_id is not None:
                try:
                    self.root.after_cancel(self._indicator_after_id)
                except tk.TclError:
                    pass
                self._indicator_after_id = None
            lamp_color = self.theme.palette["success"] if self.connected else self.theme.palette["danger"]
            self._set_indicator(lamp_color)
        if not self.busy and not self.status_error and self.connected and not self.secure:
            self.status.config(foreground=text_color, text=self.tr("connected_plain_lead"))
            self.status_warning.config(foreground=self.theme.palette["warning"],
                                       text=self.tr("unencrypted"))
        else:
            self.status.config(foreground=text_color, text=self.tr(key))
            self.status_warning.config(text="")

    # 职责说明：内部辅助函数：封装 toggle download pause 相关处理，供本模块其他流程调用。
    def _toggle_download_pause(self):
        """Pause at the next FTP data block boundary, or resume the waiting worker."""
        if self._download_pause_event is None or self._download_cancel_event is None:
            return
        if self._download_paused:
            self._download_paused = False
            self._download_pause_event.set()
            if self._queue_active_task is not None:
                self._queue_active_task["status"] = "downloading"
            self.operation_status = "downloading_file"
        else:
            self._download_paused = True
            self._download_pause_event.clear()
            if self._queue_active_task is not None:
                self._queue_active_task["status"] = "paused"
            self.operation_status = "download_paused"
        self._refresh_download_manager()
        self._update_status()

    # 职责说明：内部辅助函数：封装 cancel download 相关处理，供本模块其他流程调用。
    def _cancel_download(self):
        """Request cancellation and release a paused worker so it can clean up."""
        if self._download_cancel_event is None:
            return
        self._download_cancel_event.set()
        if self._download_pause_event is not None:
            self._download_pause_event.set()
        if self._queue_active_task is not None:
            self._queue_active_task["status"] = "canceling"
        self.operation_status = "canceling_download"
        self._refresh_download_manager()
        self._update_status()

    # 职责说明：内部辅助函数：封装 start download progress 相关处理，供本模块其他流程调用。
    def _start_download_progress(self):
        self._download_paused = False
        self._refresh_download_manager()

    # 职责说明：内部辅助函数：封装 update download progress 相关处理，供本模块其他流程调用。
    def _update_download_progress(self, transferred, total):
        if self._queue_active_task is not None:
            self._queue_active_task["transferred"] = transferred
            self._queue_active_task["total"] = total
        self._refresh_download_manager()

    # 职责说明：内部辅助函数：封装 hide download progress 相关处理，供本模块其他流程调用。
    def _hide_download_progress(self):
        self._download_paused = False
        self._download_pause_event = None
        self._download_cancel_event = None
        self._refresh_download_manager()

    @staticmethod
    def _format_file_size(value):
        from .sorting import parse_size

        if value is None or str(value).strip() == "":
            return ""
        byte_count = parse_size(value)
        if byte_count is None:
            return str(value)
        return FTPExplorerApp._format_bytes(byte_count)

    @staticmethod
    def _format_bytes(value):
        amount = float(value)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if amount < 1024 or unit == "TB":
                return f"{amount:.1f} {unit}" if unit != "B" else f"{int(amount)} B"
            amount /= 1024
        return f"{amount:.1f} TB"

    # 职责说明：内部辅助函数：封装 update sort headings 相关处理，供本模块其他流程调用。
    def _update_sort_headings(self):
        for column in ("name", "type", "size", "modified"):
            label = self.tr(column)
            if self.sort_column == column:
                label += " ↑" if self.sort_ascending else " ↓"
            self.tree.heading(
                column, text=label,
                command=lambda key=column: self.sort_by_column(key),
            )

    # 职责说明：内部辅助函数：封装 log 相关处理，供本模块其他流程调用。
    def log(self, message):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", str(message) + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    # 职责说明：统一封装后台任务线程、进度/诊断回调及完成事件投递。
    def _run_async(self, task, callback, with_progress=False, status_message=None,
                   connecting=False, staged=False):
        """Run one FTP operation off the UI thread and report measured stage progress."""
        if self.busy:
            return
        passive = self.passive_var.get()  # Read Tk state only on the UI thread.
        self.busy = True
        self.status_error = False
        self.status_error_key = "operation_failed"
        self.operation_status = status_message
        self._connecting = connecting
        self._operation_progress = 0.0
        self._update_status()

        # 职责说明：内部辅助函数：封装 worker 相关处理，供本模块其他流程调用。
        def worker():
            try:
                last_progress_at = 0.0
                # 职责说明：内部辅助函数：封装 report progress 相关处理，供本模块其他流程调用。
                def report_progress(transferred, total):
                    nonlocal last_progress_at
                    now = time.monotonic()
                    if now - last_progress_at >= 0.08 or (
                        total is not None and transferred >= total
                    ):
                        self.events.put(("progress", (transferred, total), None))
                        last_progress_at = now
                # 职责说明：内部辅助函数：封装 report diagnostic 相关处理，供本模块其他流程调用。
                def report_diagnostic(message):
                    self.events.put(("diagnostic", message, None))
                # 职责说明：内部辅助函数：封装 report stage 相关处理，供本模块其他流程调用。
                def report_stage(progress):
                    # All phases share one operation-wide range. The UI applies a
                    # second monotonic guard in case callbacks arrive out of order.
                    value = max(0.0, min(99.0, float(progress) * 100.0))
                    self.events.put(("operation_progress", value, None))
                if staged:
                    result = task(passive, report_stage)
                else:
                    result = task(passive, report_progress) if with_progress else task(passive)
                self.events.put(("success", callback, result))
            except Exception as exc:
                self.events.put(("error", exc, None))

        threading.Thread(target=worker, daemon=True).start()

    # 职责说明：在 Tk 主线程消费后台事件，更新状态、进度和界面控件。
    def _process_events(self):
        """Apply worker results on Tk's main thread; workers never mutate widgets.

        Only FTP task completion events may clear the FTP busy flag. Update checks
        and update downloads are independent background tasks and must not unlock
        the FTP controls while an FTP operation is still running.
        """
        try:
            while True:
                event, data, result = self.events.get_nowait()
                if event == "diagnostic":
                    self.log(data)
                    continue
                if event == "progress":
                    self._update_download_progress(*data)
                    continue
                if event == "operation_progress":
                    # Progress is monotonic for the lifetime of one operation.
                    self._operation_progress = max(
                        self._operation_progress, min(99.0, float(data)),
                    )
                    self.status_spinner["value"] = self._operation_progress
                    self.status_progress_label.config(text=f"{int(self._operation_progress)}%")
                    continue
                if event == "update_progress":
                    self._update_update_progress(*data)
                    continue
                if event == "success":
                    # Completion is reported only after the worker and UI callback finish.
                    try:
                        data(result)
                        self._operation_progress = 100.0
                        self.status_spinner["value"] = 100
                        self.status_progress_label.config(text="100%")
                        self.status_spinner.update_idletasks()
                        self.status_error = False
                        self.status_error_key = "operation_failed"
                        self._pending_directory_path = None
                        self._pending_directory_snapshot = None
                    except Exception as exc:
                        self.log(self.tr("interface_error", exc))
                        self.status_error = True
                    self.busy = False
                    self.operation_status = None
                    self._connecting = False
                    self._update_status()
                elif event == "error":
                    was_connecting = self._connecting
                    self.busy = False
                    self.operation_status = None
                    self._connecting = False
                    self._operation_progress = 0.0
                    self._update_status()
                    if isinstance(data, DownloadCancelled):
                        if self._queue_active_task is not None:
                            self._queue_active_task["status"] = "cancelled"
                            self._queue_active_task = None
                            self._hide_download_progress()
                            self._refresh_download_manager()
                        self.status_error = False
                        self.log(self.tr("download_cancelled"))
                        self._update_status()
                        self._start_next_download()
                    elif isinstance(data, FTPSUnavailable):
                        # Retry in plain FTP only after an explicitly requested FTPS
                        # connection receives a server response saying AUTH TLS is unsupported.
                        self._offer_plain_ftp_fallback(data)
                    elif self._queue_active_task is not None:
                        failed = self._queue_active_task
                        failed["status"] = "failed"
                        failed["error"] = str(data)
                        failed["status_detail"] = self._download_error_status_key(data)
                        self._queue_active_task = None
                        self._hide_download_progress()
                        self.log(self.tr("error_prefix", data))
                        self._refresh_download_manager()
                        self.status_error = True
                        self._update_status()
                        self._start_next_download()
                    else:
                        self.log(self.tr("error_prefix", data))
                        if was_connecting:
                            self.status_error = True
                            self.status_error_key = "connection_failed"
                            self._update_status()
                elif event == "update_available":
                    self._finish_update_check(self.tr("update_found", data["version"]))
                    self._show_update_dialog(data)
                elif event == "changelog_loaded":
                    dialog, changelog, current, latest = data
                    if dialog.winfo_exists():
                        self._populate_changelog_page(dialog, changelog, current, latest)
                elif event == "update_ready":
                    self._complete_update_progress()
                    self.root.after(250, self._close_update_progress)
                    self.log(self.tr("update_downloaded", data))
                    if getattr(sys, "frozen", False):
                        self.root.destroy()
                elif event == "update_saved":
                    self._complete_update_progress()
                    self.root.after(250, self._close_update_progress)
                    messagebox.showinfo(self.tr("update_title"), self.tr("update_saved", data))
                elif event == "update_check_none":
                    self._finish_update_check(self.tr("up_to_date"))
                elif event == "update_check_error":
                    if result:
                        self._finish_update_check(self.tr("update_check_failed_short"))
                        messagebox.showerror(
                            self.tr("update_title"), self.tr("update_check_failed", data),
                            parent=self._settings_update_dialog if self._settings_update_dialog and self._settings_update_dialog.winfo_exists() else self.root,
                        )
                elif event == "update_error":
                    self._close_update_progress()
                    messagebox.showerror(self.tr("update_title"), str(data))
                elif isinstance(data, FTPSUnavailable):
                    if self._queue_active_task is not None:
                        self._queue_active_task["status"] = "queued"
                        self._queue_active_task = None
                        self._hide_download_progress()
                        self._refresh_download_manager()
                    self._offer_plain_ftp_fallback(data)
                elif event == "error" and self._queue_active_task is not None:
                    failed = self._queue_active_task
                    failed["status"] = "failed"
                    failed["error"] = str(data)
                    self._queue_active_task = None
                    self._hide_download_progress()
                    self.log(self.tr("error_prefix", data))
                    self._refresh_download_manager()
                    self.status_error = True
                    self._update_status()
                    self._start_next_download()
                else:
                    if self._pending_directory_path is not None:
                        snapshot = self._pending_directory_snapshot
                        if snapshot is not None:
                            self.current_path = snapshot["path"]
                            self.entries = list(snapshot["entries"])
                            self.sort_column = snapshot["sort_column"]
                            self.sort_ascending = snapshot["sort_ascending"]
                            self._render_entries(self.entries)
                            self._update_sort_headings()
                        else:
                            self.path_label.config(text=self.current_path)
                        self._pending_directory_path = None
                        self._pending_directory_snapshot = None
                    self._hide_download_progress()
                    self.connect_button.config(state="normal")
                    self.log(self.tr("error_prefix", data))
                    self.status_error = True
                    self._update_status()
        except queue.Empty:
            pass
        self.root.after(100, self._process_events)

    # 职责说明：按当前连接参数创建或取得 FTP 客户端实例。
    def _client(self, passive):
        if self.settings is None:
            raise RuntimeError("FTP connection settings are missing")
        return FTPClient(
            self.settings, passive=passive, secure=self.secure,
            diagnostic_callback=lambda message: self.events.put(("diagnostic", message, None)),
        )

    # 职责说明：建立 FTP/FTPS 会话并执行登录及传输模式配置。
    def connect(self):
        # A visible placeholder is not a server address and must never be parsed.
        if self._url_placeholder_active:
            self.url_entry.focus_set()
            return
        # Normalize the address before parsing so a bare hostname is accepted.
        self._normalize_url_entry()
        try:
            self.settings = parse_ftp_url(self.url_entry.get())
        except Exception as exc:
            self.log(self.tr("error_prefix", exc))
            self.status_error = True
            self.status_error_key = "connection_failed"
            self._update_status()
            return
        self.current_path = self.settings.initial_path
        # Respect the explicitly selected URL scheme: ftp:// never attempts TLS.
        self.secure = self.settings.secure
        protocol = "FTPS" if self.secure else "FTP"
        log_key = "connecting_ftps" if self.secure else "connecting"
        self.log(self.tr(log_key, self.settings.host, self.settings.port))
        self.log(f"[CONNECT] Requested scheme: {'ftps' if self.secure else 'ftp'}; target={self.settings.host}:{self.settings.port}; timeout=20s; passive={self.passive_var.get()}")

        # 职责说明：内部辅助函数：封装 task 相关处理，供本模块其他流程调用。
        def task(passive, report_stage):
            client = self._client(passive)
            try:
                # Connection and initial listing are consecutive phases of one bar.
                client.connect(progress_callback=lambda value: report_stage(value * 0.64))
                entries = client.list_directory(
                    self.current_path,
                    progress_callback=lambda value: report_stage(0.64 + value * 0.35),
                )
                return client, entries
            except Exception:
                client.close()
                raise

        # 职责说明：内部辅助函数：封装 done 相关处理，供本模块其他流程调用。
        def done(result):
            client, entries = result
            self._close_session()
            self.ftp_client = client
            self.connected = True
            self._show_entries(entries)
            self.log(self.tr("login_success"))
            self.log(self.tr("connection_security", "FTPS" if self.secure else "FTP"))
            self.log(self.tr("current_directory", self.current_path))
            self._update_status()
            self._start_next_download()

        self._run_async(task, done, status_message="connecting_status", connecting=True, staged=True)

    # 职责说明：仅在服务端明确拒绝 FTPS 时询问是否降级到明文 FTP。
    def _offer_plain_ftp_fallback(self, error):
        # Downgrade only after the server explicitly rejects AUTH TLS.
        # The user requested an automatic retry; make the loss of encryption visible.
        self.secure = False
        self.connected = False
        self.log(self.tr("fallback_auto", error))
        self.log(self.tr("fallback_plain_ftp"))
        self.connect_button.config(state="disabled")

        # 职责说明：内部辅助函数：封装 task 相关处理，供本模块其他流程调用。
        def task(passive, report_stage):
            client = self._client(passive)
            try:
                # Connection and initial listing are consecutive phases of one bar.
                client.connect(progress_callback=lambda value: report_stage(value * 0.64))
                entries = client.list_directory(
                    self.current_path,
                    progress_callback=lambda value: report_stage(0.64 + value * 0.35),
                )
                return client, entries
            except Exception:
                client.close()
                raise

        # 职责说明：内部辅助函数：封装 done 相关处理，供本模块其他流程调用。
        def done(result):
            client, entries = result
            self._close_session()
            self.ftp_client = client
            self.connect_button.config(state="normal")
            self.connected = True
            self._show_entries(entries)
            self.log(self.tr("login_success"))
            self.log(self.tr("connection_security", "FTP"))
            self.log(self.tr("current_directory", self.current_path))
            self._update_status()
            self._start_next_download()

        self._run_async(task, done, status_message="connecting_status", connecting=True, staged=True)

    # 职责说明：收尾更新检查状态，并处理检查结果或错误提示。
    def _finish_update_check(self, message):
        """Restore the settings controls and show the result of a manual update check."""
        self.update_check_in_progress = False
        dialog = getattr(self, "_settings_update_dialog", None)
        if dialog is not None:
            try:
                if dialog.winfo_exists():
                    self.settings_update_spinner.stop()
                    self.settings_update_spinner.pack_forget()
                    self.settings_update_status.config(text=message)
                    self.settings_update_button.config(state="normal")
            except tk.TclError:
                pass
        self._settings_update_dialog = None

    # 职责说明：在后台检查 GitHub Releases，避免网络请求阻塞界面。
    def _check_updates_async(self, manual=False, settings_dialog=None):
        # Ignore repeated clicks while the same check is still running.
        if manual and self.update_check_in_progress:
            return
        if manual:
            self.update_check_in_progress = True
            self._settings_update_dialog = settings_dialog
            self.settings_update_button.config(state="disabled")
            self.settings_update_status.config(text=self.tr("checking_updates"))
            # The update checker exposes no intermediate milestones; show its
            # text state rather than a timer-driven animation that implies progress.

        # 职责说明：内部辅助函数：封装 worker 相关处理，供本模块其他流程调用。
        def worker():
            try:
                release = check_latest_release(force=manual)
                if release:
                    self.events.put(("update_available", release, None))
                elif manual:
                    self.events.put(("update_check_none", None, None))
            except Exception as exc:
                self.events.put(("update_check_error", exc, manual))
        threading.Thread(target=worker, daemon=True).start()

    # 职责说明：展示版本更新信息并绑定稍后、安装或下载到桌面的操作。
    def _show_update_dialog(self, release):
        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("update_title"))
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        # Keep the version notice and release-notes action on one compact line.
        top_row = ttk.Frame(frame)
        top_row.pack(fill="x", pady=(0, 12))
        ttk.Label(top_row, text=self.tr("update_available", release["version"]),
                  wraplength=250).pack(side="left", anchor="w")
        self.theme.create_button(
            top_row, text=self.tr("release_notes"),
            style="Quiet.TButton",
            command=lambda: self._open_changelog_page(release["version"]),
        ).pack(side="left", padx=(12, 0))
        suppress = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text=self.tr("dont_remind_week"),
                        variable=suppress, style="Update.TCheckbutton").pack(anchor="w", pady=(0, 12))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")

        # 职责说明：内部辅助函数：封装 later 相关处理，供本模块其他流程调用。
        def later():
            if suppress.get():
                save_update_snooze()
            dialog.destroy()

        # 职责说明：内部辅助函数：封装 install 相关处理，供本模块其他流程调用。
        def install():
            if suppress.get():
                save_update_snooze()
            dialog.destroy()
            self._install_update(release)

        # 职责说明：内部辅助函数：封装 download to desktop 相关处理，供本模块其他流程调用。
        def download_to_desktop():
            if suppress.get():
                save_update_snooze()
            dialog.destroy()
            self._download_update_to_desktop(release)

        self.theme.create_button(buttons, text=self.tr("later"), command=later).pack(side="right")
        self.theme.create_button(buttons, text=self.tr("install_now"), style="Accent.TButton",
                                 command=install).pack(side="right", padx=(6, 0))
        self.theme.create_button(buttons, text=self.tr("download_desktop"),
                                 command=download_to_desktop).pack(side="left")
        dialog.protocol("WM_DELETE_WINDOW", later)
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")

    # 职责说明：内部辅助函数：封装 open changelog page 相关处理，供本模块其他流程调用。
    def _open_changelog_page(self, latest_version):
        """Open a dedicated, scrollable page with Chinese notes for all intervening releases."""
        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("release_notes"))
        dialog.transient(self.root)
        dialog.geometry("780x520")
        dialog.minsize(620, 400)
        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=self.tr("changelog_title"), style="Section.TLabel").pack(anchor="w")
        hint = ttk.Label(frame, text=self.tr("changelog_loading"), style="Muted.TLabel")
        hint.pack(anchor="w", pady=(4, 12))
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        dialog.changelog_hint = hint
        dialog.changelog_body = body

        # 职责说明：内部辅助函数：封装 worker 相关处理，供本模块其他流程调用。
        def worker():
            try:
                from .update_checker import fetch_changelog
                entries = fetch_changelog(__version__, latest_version)
                self.events.put(("changelog_loaded", (dialog, entries, __version__, latest_version), None))
            except Exception as exc:
                self.events.put(("changelog_loaded", (dialog, {"error": str(exc)}, __version__, latest_version), None))
        from . import __version__
        threading.Thread(target=worker, daemon=True).start()
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")

    # 职责说明：内部辅助函数：封装 populate changelog page 相关处理，供本模块其他流程调用。
    def _populate_changelog_page(self, dialog, entries, current_version, latest_version):
        """Render version navigation on the left and the selected release details on the right."""
        dialog.changelog_hint.config(
            text=self.tr("changelog_range", current_version, latest_version)
        )
        body = dialog.changelog_body
        for child in body.winfo_children():
            child.destroy()
        if isinstance(entries, dict) and entries.get("error"):
            ttk.Label(body, text=self.tr("changelog_failed", entries["error"]),
                      wraplength=680).pack(anchor="w")
            return
        if not entries:
            ttk.Label(body, text=self.tr("changelog_empty")).pack(anchor="w")
            return
        left = ttk.Frame(body, width=150)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)
        ttk.Label(left, text=self.tr("changelog_versions"), style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        version_list = tk.Listbox(left, exportselection=False, activestyle="none",
                                  borderwidth=0, highlightthickness=0)
        version_list.pack(fill="both", expand=True)
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True)
        title = ttk.Label(right, text="", style="Section.TLabel")
        title.pack(anchor="w", pady=(0, 8))
        details = tk.Text(right, wrap="word", relief="flat", borderwidth=0,
                          padx=12, pady=10, font=("Microsoft YaHei UI", 10))
        details.pack(fill="both", expand=True)
        scrollbar = ttk.Scrollbar(right, orient="vertical", command=details.yview)
        details.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        details.configure(state="disabled")
        for item in entries:
            version_list.insert("end", item["version"])
        # 职责说明：内部辅助函数：封装 show selected 相关处理，供本模块其他流程调用。
        def show_selected(event=None):
            selection = version_list.curselection()
            if not selection:
                return
            item = entries[selection[0]]
            title.config(text=f'{item["version"]}  ·  {item["title"]}')
            details.configure(state="normal")
            details.delete("1.0", "end")
            for change in item["changes"]:
                details.insert("end", "• " + change + "\n\n")
            details.configure(state="disabled")
        version_list.bind("<<ListboxSelect>>", show_selected)
        version_list.selection_set(0)
        show_selected()

    # 职责说明：内部辅助函数：封装 show update progress 相关处理，供本模块其他流程调用。
    def _show_update_progress(self, version):
        """Show download state in a dedicated window without blocking Tk's event loop."""
        self._close_update_progress()
        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("update_title"))
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.protocol("WM_DELETE_WINDOW", lambda: None)
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill="both", expand=True)
        self.update_progress_label = ttk.Label(
            frame, text=self.tr("update_progress_start", version), style="Muted.TLabel",
        )
        self.update_progress_label.pack(fill="x", pady=(0, 10))
        self.update_progress_bar = ttk.Progressbar(
            frame, mode="determinate", maximum=100, length=360,
        )
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")
        self.update_progress_dialog = dialog

    # 职责说明：内部辅助函数：封装 update update progress 相关处理，供本模块其他流程调用。
    def _update_update_progress(self, transferred, total):
        """Render byte progress; use an animated bar when the server omits Content-Length."""
        if self.update_progress_dialog is None or not self.update_progress_dialog.winfo_exists():
            return
        if total > 0:
            self.update_progress_bar.pack(fill="x")
            self.update_progress_bar.stop()
            self.update_progress_bar.configure(mode="determinate", maximum=total)
            self.update_progress_bar["value"] = min(transferred, total)
            # Bytes received are not completion until stream close, digest
            # verification, and atomic staging have all succeeded.
            percent = min(99.0, transferred * 100.0 / total)
            self.update_progress_label.config(
                text=self.tr("update_progress_bytes", self._format_bytes(transferred),
                             self._format_bytes(total), percent),
            )
        else:
            # Content-Length is optional; report bytes without inventing a
            # percentage or showing an indeterminate bouncing bar.
            self.update_progress_bar.stop()
            self.update_progress_bar.pack_forget()
            self.update_progress_label.config(
                text=self.tr("update_progress_unknown", self._format_bytes(transferred)),
            )

    # 职责说明：内部辅助函数：封装 complete update progress 相关处理，供本模块其他流程调用。
    def _complete_update_progress(self):
        """Show 100% only after download, digest verification, and staging succeed."""
        dialog = self.update_progress_dialog
        if dialog is None or not dialog.winfo_exists():
            return
        self.update_progress_bar.pack(fill="x")
        self.update_progress_bar.stop()
        self.update_progress_bar.configure(mode="determinate", maximum=100)
        self.update_progress_bar["value"] = 100
        self.update_progress_label.config(text="100%")

    # 职责说明：内部辅助函数：封装 close update progress 相关处理，供本模块其他流程调用。
    def _close_update_progress(self):
        """Close the updater window after download, verification, or an error."""
        dialog, self.update_progress_dialog = getattr(self, "update_progress_dialog", None), None
        if dialog is not None:
            try:
                if dialog.winfo_exists():
                    self.update_progress_bar.stop()
                    dialog.destroy()
            except tk.TclError:
                pass

    # 职责说明：在后台把经过校验的发行文件保存到桌面。
    def _download_update_to_desktop(self, release):
        if not release.get("asset_url"):
            from .update_checker import open_release_page
            open_release_page(release["url"])
            return

        self._show_update_progress(release["version"])

        # 职责说明：内部辅助函数：封装 worker 相关处理，供本模块其他流程调用。
        def worker():
            try:
                path = download_release_to_desktop(
                    release,
                    progress_callback=lambda transferred, total: self.events.put(
                        ("update_progress", (transferred, total), None)
                    ),
                )
                self.events.put(("update_saved", path, None))
            except Exception as exc:
                self.events.put(("update_error", exc, None))
        threading.Thread(target=worker, daemon=True).start()

    # 职责说明：启动更新下载与替换流程，并将结果事件交回主线程。
    def _install_update(self, release):
        if not release.get("asset_url"):
            from .update_checker import open_release_page
            open_release_page(release["url"])
            return
        self.log(self.tr("downloading_update", release["version"]))
        self._show_update_progress(release["version"])

        # 职责说明：内部辅助函数：封装 worker 相关处理，供本模块其他流程调用。
        def worker():
            try:
                path = download_and_launch(
                    release,
                    progress_callback=lambda transferred, total: self.events.put(
                        ("update_progress", (transferred, total), None)
                    ),
                )
                self.events.put(("update_ready", path, None))
            except Exception as exc:
                self.events.put(("update_error", exc, None))
        threading.Thread(target=worker, daemon=True).start()

    # 职责说明：更新当前目录数据并刷新文件列表显示。
    def _show_entries(self, entries):
        """Reset sorting and render a newly loaded directory listing."""
        self.entries = list(entries)
        self.sort_column = None
        self.sort_ascending = True
        self._render_entries(self.entries)
        self._update_sort_headings()

    # 职责说明：把远程目录条目转换为 Treeview 行。
    def _render_entries(self, entries):
        self.tree.delete(*self.tree.get_children())
        self.items.clear()
        for index, item in enumerate(entries):
            iid = str(index)
            self.items[iid] = item
            self.tree.insert("", "end", iid=iid, tags=("odd" if index % 2 else "even",), values=(
                item.get("name", ""), item.get("type", ""),
                self._format_file_size(item.get("size", "")), item.get("modified", ""),
            ))
        self.path_label.config(text=self.current_path)

    # 职责说明：切换指定列的升降序，并重新排列当前目录条目。
    def sort_by_column(self, column):
        if self.sort_column == column:
            self.sort_ascending = not self.sort_ascending
        else:
            self.sort_column = column
            # Modified timestamps are most useful newest-first on first click.
            self.sort_ascending = column != "modified"
        ordered = sort_entries_by(self.entries, column, ascending=self.sort_ascending)
        self._render_entries(ordered)
        self._update_sort_headings()
        direction = "ascending" if self.sort_ascending else "descending"
        self.log(self.tr("sorted_column", self.tr(column), self.tr(direction)))

    # 职责说明：关闭当前 FTP 会话并清理连接状态。
    def _close_session(self):
        client, self.ftp_client = self.ftp_client, None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    # 职责说明：取得当前可用于操作的 FTP 客户端；未连接时拒绝继续。
    def _active_client(self, passive, progress_callback=None):
        # All FTP operations are serialized by _run_async, so this session is
        # never used concurrently from multiple worker threads.
        if self.ftp_client is None or self.ftp_client.ftp is None:
            self.ftp_client = self._client(passive)
            self.ftp_client.connect(progress_callback=progress_callback)
        else:
            # Apply a changed passive-mode preference without a new TLS login.
            self.ftp_client.passive = passive
            self.ftp_client.ftp.set_pasv(passive)
        return self.ftp_client

    # 职责说明：执行远程目录读取任务并返回目录内容。
    def _list_task(self, path, passive, report_stage=None):
        # If a session must be recreated, reserve the first part of this same
        # operation bar for login; otherwise directory listing uses the full range.
        needs_connection = self.ftp_client is None or self.ftp_client.ftp is None
        if needs_connection:
            client = self._client(passive)
            self.ftp_client = client
            client.connect(
                progress_callback=lambda value: report_stage(value * 0.45)
                if report_stage is not None else None,
            )
            listing_start = 0.45
        else:
            client = self._active_client(passive)
            listing_start = 0.0
        try:
            return client.list_directory(
                path,
                progress_callback=lambda value: report_stage(
                    listing_start + value * (0.99 - listing_start)
                ) if report_stage is not None else None,
            )
        except Exception:
            self._close_session()
            raise

    # 职责说明：准备目录切换时的目标路径与界面快照。
    def _prepare_directory_read(self, target_path):
        """Clear stale rows before a directory request and show its intended path."""
        self._pending_directory_snapshot = {
            "path": self.current_path,
            "entries": list(self.entries),
            "sort_column": self.sort_column,
            "sort_ascending": self.sort_ascending,
        }
        self._pending_directory_path = target_path
        self.tree.delete(*self.tree.get_children())
        self.items.clear()
        self.entries.clear()
        self.path_label.config(text=target_path)

    # 职责说明：重新读取当前远程目录。
    def refresh(self):
        if self.connected and not self.busy:
            self._prepare_directory_read(self.current_path)
            self._run_async(
                lambda passive, report: self._list_task(self.current_path, passive, report),
                self._show_entries, status_message="opening_folder", staged=True,
            )

    # 职责说明：安全断开当前会话，并处理正在进行的操作限制。
    def disconnect(self):
        if self.busy:
            self.log(self.tr("wait_before_disconnect"))
            return
        self.connected = False
        self._close_session()
        self.tree.delete(*self.tree.get_children())
        self.items.clear()
        self.entries.clear()
        self._update_status()
        self.log(self.tr("disconnected_log"))

    # 职责说明：读取当前文件列表中的选中条目。
    def selected_item(self):
        selection = self.tree.selection()
        return self.items.get(selection[0]) if selection else None

    # 职责说明：根据双击条目类型进入文件夹或触发文件下载。
    def open_selected(self, event=None):
        # Tk may deliver the double-click before selection state is refreshed;
        # explicitly select the row under the pointer before dispatching the action.
        if event is not None:
            row = self.tree.identify_row(event.y)
            if row:
                self.tree.selection_set(row)
        item = self.selected_item()
        if not item:
            return
        if item.get("type") == "Folder":
            path = self.current_path.rstrip("/") + "/" + item["name"]
            self.change_directory(path or "/")
        elif item.get("type") == "File":
            self.download()

    # 职责说明：异步切换远程目录，完成后更新路径和列表。
    def change_directory(self, path):
        if not self.connected or self.busy:
            return

        # 职责说明：内部辅助函数：封装 done 相关处理，供本模块其他流程调用。
        def done(entries):
            self.current_path = path
            self._show_entries(entries)
            self.log(self.tr("directory_changed", path))

        self._prepare_directory_read(path)
        self._run_async(
            lambda passive, report: self._list_task(path, passive, report),
            done, status_message="opening_folder", staged=True,
        )

    # 职责说明：导航到当前远程目录的父目录。
    def go_up(self):
        if not self.connected or self.current_path == "/":
            return
        parent = self.current_path.rstrip("/").rsplit("/", 1)[0] or "/"
        self.change_directory(parent)

    # 职责说明：检查当前状态是否允许将选中文件加入下载队列。
    def _can_enqueue_downloads(self):
        """Allow queue additions during an active transfer, but not during other FTP work."""
        return self.connected and (not self.busy or self._queue_active_task is not None)

    # 职责说明：收集选中文件并创建下载任务。
    def download(self):
        """Add selected remote files to the serial download queue."""
        if not self._can_enqueue_downloads():
            return
        selected = [self.items[iid] for iid in self.tree.selection() if iid in self.items]
        files = [item for item in selected if item.get("type") == "File"]
        if not files:
            messagebox.showinfo(self.tr("download"), self.tr("select_file"))
            return
        for item in files:
            if any(char in item.get("name", "") for char in ("\\r", "\\n", "\\x00")):
                messagebox.showerror(self.tr("invalid_url"), self.tr("invalid_filename"))
                return
        if len(files) == 1:
            destination = filedialog.asksaveasfilename(initialfile=files[0]["name"].split("/")[-1])
            if not destination:
                return
            destinations = [destination]
        else:
            directory = filedialog.askdirectory(mustexist=True)
            if not directory:
                return
            destinations, reserved = [], set()
            for item in files:
                basename = item["name"].split("/")[-1]
                candidate = os.path.join(directory, basename)
                stem, extension = os.path.splitext(candidate)
                suffix = 2
                while candidate.lower() in reserved or os.path.exists(candidate):
                    candidate = f"{stem} ({suffix}){extension}"
                    suffix += 1
                reserved.add(candidate.lower())
                destinations.append(candidate)

        added = 0
        for item, destination in zip(files, destinations):
            remote_path = self.current_path
            identity = (remote_path, item["name"], os.path.normcase(os.path.abspath(destination)))
            if any(task["identity"] == identity for task in self.download_queue):
                continue
            self.download_queue.append({
                "id": self._next_download_id, "identity": identity,
                "remote_path": remote_path, "filename": item["name"],
                "destination": destination, "size": item.get("size"),
                "transferred": 0, "total": None, "status": "queued",
                "pause_event": None, "cancel_event": None, "error": "",
            })
            self._next_download_id += 1
            added += 1
        self._refresh_download_manager()
        if added:
            self.log(self.tr("download_queue_added", added))
        self._start_next_download()

    # 职责说明：打开下载管理窗口并显示任务状态和操作按钮。
    def open_download_manager(self):
        """Show queued, active, and completed transfers for this session."""
        if self._download_manager_dialog is not None:
            try:
                if self._download_manager_dialog.winfo_exists():
                    self._download_manager_dialog.deiconify()
                    self._download_manager_dialog.lift()
                    return
            except tk.TclError:
                pass
        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("download_manager"))
        dialog.transient(self.root)
        # Reserve enough width for the row controls and enough height for their hit targets.
        dialog.geometry("1040x520")
        dialog.minsize(820, 360)
        self._download_manager_dialog = dialog

        # Pack the footer first so it always reserves space at the bottom.
        actions = ttk.Frame(dialog, padding=(14, 0, 14, 14))
        actions.pack(side="bottom", fill="x")
        self.theme.create_button(actions, text=self.tr("remove_queued"), style="Quiet.TButton",
                                 command=self._remove_queued_downloads).pack(side="left")
        self.theme.create_button(actions, text=self.tr("clear_finished"), style="Quiet.TButton",
                                 command=self._clear_finished_downloads).pack(side="left", padx=(8, 0))
        self.theme.create_button(actions, text=self.tr("close"), style="Accent.TButton",
                                 command=dialog.destroy).pack(side="right")

        outer = ttk.Frame(dialog, padding=14)
        outer.pack(fill="both", expand=True)

        # Reserve the progress/control strip before allowing the table to expand.
        progress_panel = ttk.Frame(outer, padding=(0, 12, 0, 8))
        progress_panel.pack(side="bottom", fill="x")
        self.progress_label = ttk.Label(progress_panel, text=self.tr("download_starting"), style="Muted.TLabel")
        self.progress_label.pack(side="left", padx=(0, 10))
        self.download_progress = ttk.Progressbar(progress_panel, mode="determinate", maximum=100)
        self.download_progress.pack(side="left", fill="x", expand=True)
        self.download_cancel_button = self.theme.create_button(
            progress_panel, text=self.tr("cancel_download"), style="Quiet.TButton",
            command=self._cancel_download,
        )
        self.download_cancel_button.pack(side="right", padx=(8, 0))
        self.download_pause_button = self.theme.create_button(
            progress_panel, text=self.tr("pause_download"), style="Quiet.TButton",
            command=self._toggle_download_pause,
        )
        self.download_pause_button.pack(side="right", padx=(8, 0))

        list_frame = ttk.Frame(outer)
        list_frame.pack(fill="both", expand=True)
        columns = ("name", "destination", "progress", "status", "actions")
        # Keep the taller row geometry local to this dialog; the remote-file table
        # retains its existing compact spacing.
        ttk.Style(dialog).configure("Download.Treeview", rowheight=54)
        tree = ttk.Treeview(
            list_frame, columns=columns, show="headings", selectmode="extended",
            style="Download.Treeview",
        )
        self._download_tree = tree
        for key, width in (("name", 190), ("destination", 280), ("progress", 130),
                           ("status", 110), ("actions", 190)):
            tree.heading(key, text=self.tr("queue_" + key))
            tree.column(
                key, width=width, minwidth=width if key == "actions" else 80,
                anchor="w", stretch=key in {"name", "destination"},
            )
        self._queue_action_buttons = {}
        scrollbar = self.theme.create_scrollbar(list_frame, orient="vertical", command=tree.yview)

        # 职责说明：内部辅助函数：封装 on tree scroll 相关处理，供本模块其他流程调用。
        def on_tree_scroll(first, last):
            scrollbar.set(first, last)
            self.root.after_idle(self._render_queue_action_buttons)

        tree.configure(yscrollcommand=on_tree_scroll)
        tree.bind("<Configure>", lambda _event: self.root.after_idle(self._render_queue_action_buttons), add="+")
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.bind("<Destroy>", lambda event: self._on_download_manager_destroy(event, dialog))
        self._refresh_download_manager()

    # 职责说明：内部辅助函数：封装 on download manager destroy 相关处理，供本模块其他流程调用。
    def _on_download_manager_destroy(self, event, dialog):
        if event.widget is dialog:
            self._download_manager_dialog = None
            self._download_tree = None
            self.progress_label = None
            self.download_progress = None
            self.download_pause_button = None
            self.download_cancel_button = None
            self._queue_action_buttons = {}

    @staticmethod
    def _download_error_status_key(error):
        """Map a transfer exception to a short, actionable queue status."""
        if isinstance(error, DownloadIntegrityError):
            return "queue_error_integrity"
        if isinstance(error, DownloadFinalReplyError):
            message = str(error).lower()
            return "queue_error_reply_timeout" if "timeout" in message else "queue_error_reply"
        if isinstance(error, TimeoutError):
            return "queue_error_timeout"

        message = str(error).lower()
        if isinstance(error, PermissionError) or getattr(error, "errno", None) in {13, 28, 112}:
            return "queue_error_save"
        if any(code in message for code in ("530 ", "550 ", "553 ")):
            return "queue_error_server"
        if isinstance(error, (ConnectionError, EOFError)) or any(
            phrase in message for phrase in (
                "connection reset", "connection aborted", "connection refused",
                "broken pipe", "not connected", "unexpected eof",
            )
        ):
            return "queue_error_connection"
        if isinstance(error, ValueError):
            return "queue_error_invalid"
        return "queue_error_generic"

    # 职责说明：根据下载队列当前状态刷新管理窗口。
    def _refresh_download_manager(self):
        count = sum(task["status"] in {"queued", "downloading", "paused", "canceling"} for task in self.download_queue)
        active = self._queue_active_task
        if active is not None:
            total = active.get("total")
            if self._download_paused:
                suffix = self.tr("queue_button_paused")
            elif total and total > 0:
                # FTP byte count may reach the advertised size before the final
                # server reply; reserve 100% for the completed queue state.
                suffix = self.tr("queue_button_progress", min(99, active.get("transferred", 0) * 100 / total))
            else:
                suffix = self.tr("queue_button_active")
        elif any(task["status"] == "failed" for task in self.download_queue):
            suffix = self.tr("queue_button_failed")
        else:
            suffix = ""
        button_text = self.tr("download_queue_count", count)
        if suffix:
            button_text += " · " + suffix
        self.download_queue_button.config(text=button_text)
        tree = self._download_tree
        if tree is None:
            return
        try:
            if not tree.winfo_exists():
                return
            labels = {key: self.tr("queue_status_" + key) for key in
                      ("queued", "downloading", "paused", "canceling", "completed", "failed", "cancelled")}
            visible_ids = set()
            for task in self.download_queue:
                iid = str(task["id"])
                visible_ids.add(iid)
                total, transferred = task.get("total"), task.get("transferred", 0)
                if total:
                    percent = 100 if task["status"] == "completed" else min(99, transferred * 100 / total)
                    progress = self.tr("download_progress", self._format_bytes(transferred),
                                       self._format_bytes(total), percent)
                else:
                    progress = self._format_bytes(transferred)
                status_label = (
                    self.tr(task.get("status_detail", "queue_status_failed"))
                    if task["status"] == "failed"
                    else labels.get(task["status"], task["status"])
                )
                values = (
                    task["filename"], task["destination"], progress,
                    status_label, "",
                )
                if tree.exists(iid):
                    tree.item(iid, values=values)
                else:
                    tree.insert("", "end", iid=iid, values=values)
            for iid in tree.get_children():
                if iid not in visible_ids:
                    tree.delete(iid)
            self._render_queue_action_buttons()

            active = self._queue_active_task
            progress_bar = self.download_progress
            if progress_bar is not None and progress_bar.winfo_exists():
                if active is None:
                    progress_bar.stop()
                    progress_bar.configure(mode="determinate", maximum=100)
                    progress_bar["value"] = 0
                    self.progress_label.config(text=self.tr("download_starting"))
                    self.download_pause_button.config(state="disabled", text=self.tr("pause_download"))
                    self.download_cancel_button.config(state="disabled", text=self.tr("cancel_download"))
                else:
                    total = active.get("total")
                    transferred = active.get("transferred", 0)
                    if total and total > 0:
                        progress_bar.pack(side="left", fill="x", expand=True)
                        progress_bar.stop()
                        progress_bar.configure(mode="determinate", maximum=total)
                        progress_bar["value"] = min(transferred, total)
                        percent = 100 if active.get("status") == "completed" else min(99, transferred * 100 / total)
                        progress_text = self.tr(
                            "download_progress", self._format_bytes(transferred),
                            self._format_bytes(total), percent,
                        )
                    else:
                        # Without a server-reported total, bytes transferred are
                        # factual but cannot be converted into a completion percentage.
                        progress_bar.stop()
                        progress_bar.pack_forget()
                        progress_text = self.tr("download_transferred", self._format_bytes(transferred))
                    if self._download_paused:
                        progress_text = self.tr("download_paused") + " · " + progress_text
                    self.progress_label.config(text=progress_text)
                    self.download_pause_button.config(
                        state="normal",
                        text=self.tr("resume_download" if self._download_paused else "pause_download"),
                    )
                    self.download_cancel_button.config(
                        state="disabled" if active.get("cancel_event") and active["cancel_event"].is_set() else "normal",
                        text=self.tr("canceling_download" if active.get("cancel_event") and active["cancel_event"].is_set() else "cancel_download"),
                    )
        except tk.TclError:
            pass

    # 职责说明：内部辅助函数：封装 render queue action buttons 相关处理，供本模块其他流程调用。
    def _render_queue_action_buttons(self):
        """Place real theme buttons inside the visible action cells of the queue."""
        tree = self._download_tree
        if tree is None:
            return
        try:
            if not tree.winfo_exists():
                return
            buttons = getattr(self, "_queue_action_buttons", None)
            if buttons is None:
                buttons = self._queue_action_buttons = {}
            desired = {}
            for task in self.download_queue:
                status = task["status"]
                task_id = task["id"]
                if status in {"downloading", "paused"} and task is self._queue_active_task:
                    desired[(task_id, "pause")] = (
                        self.tr("resume_download" if status == "paused" else "pause_download"),
                        "Accent.TButton", 0,
                    )
                    desired[(task_id, "cancel")] = (
                        self.tr("cancel_download"), "Danger.TButton", 999,
                    )
                elif status == "queued":
                    desired[(task_id, "cancel")] = (
                        self.tr("cancel_download"), "Danger.TButton", 999,
                    )
                elif status == "failed":
                    desired[(task_id, "remove")] = (
                        self.tr("remove_task"), "Quiet.TButton", 999,
                    )

            for key, (label, style, _action_x) in desired.items():
                button = buttons.get(key)
                if button is None:
                    button = self.theme.create_button(
                        tree, text=label, style=style,
                        command=lambda task_id=key[0], x=_action_x: self._act_on_download_task(task_id, x),
                    )
                    buttons[key] = button
                elif button.label != label:
                    button.configure(text=label)
                button.configure(state="normal")

            task_ids = {key[0] for key in desired}
            for task_id in task_ids:
                cell = tree.bbox(str(task_id), "#5")
                if not cell:
                    for key in [key for key in buttons if key[0] == task_id]:
                        buttons[key].place_forget()
                    continue
                x, y, width, height = cell
                keys = [key for key in desired if key[0] == task_id]
                total_width = sum(buttons[key].winfo_reqwidth() for key in keys)
                total_width += 5 * max(0, len(keys) - 1)
                cursor = x + max(3, width - total_width - 5)
                button_height = min(34, max(28, height - 10))
                for key in keys:
                    button = buttons[key]
                    button_width = button.winfo_reqwidth()
                    button.place(x=cursor, y=y + (height - button_height) // 2,
                                 width=button_width, height=button_height)
                    cursor += button_width + 5

            for key in list(buttons):
                if key not in desired:
                    buttons.pop(key).destroy()
        except tk.TclError:
            pass

    # 职责说明：内部辅助函数：封装 handle queue action click 相关处理，供本模块其他流程调用。
    def _handle_queue_action_click(self, event):
        """Dispatch the action clicked in the queue row's final column."""
        tree = self._download_tree
        if tree is None or tree.identify_column(event.x) != "#5":
            return
        iid = tree.identify_row(event.y)
        if not iid:
            return
        cell = tree.bbox(iid, "#5")
        self._act_on_download_task(int(iid), event.x - cell[0] if cell else 0)

    # 职责说明：内部辅助函数：封装 act on download task 相关处理，供本模块其他流程调用。
    def _act_on_download_task(self, task_id, local_x=0):
        """Apply pause, resume, cancel, or remove to exactly one queue item."""
        task = next((item for item in self.download_queue if item["id"] == task_id), None)
        if task is None:
            return
        status = task["status"]
        if status == "queued":
            task["status"] = "cancelled"
        elif status == "downloading" and task is self._queue_active_task:
            width = self._download_tree.column("#5", "width") if self._download_tree else 150
            if local_x >= width * 0.52:
                self._cancel_task(task)
            else:
                self._toggle_download_pause()
        elif status == "paused" and task is self._queue_active_task:
            width = self._download_tree.column("#5", "width") if self._download_tree else 150
            if local_x >= width * 0.52:
                self._cancel_task(task)
            else:
                self._toggle_download_pause()
        elif status == "failed":
            self.download_queue.remove(task)
        self._refresh_download_manager()

    # 职责说明：内部辅助函数：封装 cancel task 相关处理，供本模块其他流程调用。
    def _cancel_task(self, task):
        """Cancel one active task, releasing a paused worker for cleanup."""
        if task is not self._queue_active_task:
            if task["status"] == "queued":
                task["status"] = "cancelled"
            return
        cancel_event = task.get("cancel_event")
        pause_event = task.get("pause_event")
        if cancel_event is not None:
            cancel_event.set()
        if pause_event is not None:
            pause_event.set()
        task["status"] = "canceling"

    # 职责说明：内部辅助函数：封装 remove queued downloads 相关处理，供本模块其他流程调用。
    def _remove_queued_downloads(self):
        if self._download_tree is None:
            return
        selected = {int(iid) for iid in self._download_tree.selection()}
        self.download_queue = [task for task in self.download_queue
                               if task["id"] not in selected or task["status"] != "queued"]
        self._refresh_download_manager()

    # 职责说明：内部辅助函数：封装 clear finished downloads 相关处理，供本模块其他流程调用。
    def _clear_finished_downloads(self):
        self.download_queue = [task for task in self.download_queue
                               if task["status"] not in {"completed", "failed", "cancelled"}]
        self._refresh_download_manager()

    # 职责说明：按队列顺序启动下一个可执行下载任务。
    def _start_next_download(self):
        """Run one queued transfer at a time on the shared FTP control session."""
        if self.busy or self._queue_active_task is not None or not self.connected:
            return
        task_item = next((task for task in self.download_queue if task["status"] == "queued"), None)
        if task_item is None:
            self._hide_download_progress()
            return
        task_item["status"] = "downloading"
        task_item["pause_event"] = threading.Event()
        task_item["pause_event"].set()
        task_item["cancel_event"] = threading.Event()
        self._queue_active_task = task_item
        self._download_pause_event = task_item["pause_event"]
        self._download_cancel_event = task_item["cancel_event"]
        self._download_paused = False
        self._start_download_progress()
        self._refresh_download_manager()
        self.log(self.tr("downloading", task_item["filename"]))

        # 职责说明：内部辅助函数：封装 run 相关处理，供本模块其他流程调用。
        def run(passive, report_progress):
            client = self._active_client(passive)
            try:
                return client.download_file(
                    task_item["remote_path"], task_item["filename"], task_item["destination"],
                    progress_callback=report_progress, total_size_hint=task_item.get("size"),
                    pause_event=task_item["pause_event"], cancel_event=task_item["cancel_event"],
                )
            except Exception:
                self._close_session()
                raise

        # 职责说明：内部辅助函数：封装 done 相关处理，供本模块其他流程调用。
        def done(path):
            task_item["status"] = "completed"
            task_item["transferred"] = task_item.get("total") or task_item.get("transferred", 0)
            self._queue_active_task = None
            self._hide_download_progress()
            self.log(self.tr("downloaded", path))
            self._refresh_download_manager()
            self._start_next_download()

        self._run_async(run, done, with_progress=True, status_message="downloading_file")


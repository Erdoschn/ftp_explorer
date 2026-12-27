"""Tkinter user interface for FTP Explorer."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .ftp_client import FTPClient, parse_ftp_url
from .i18n import translate
from .sorting import sort_entries


class FTPExplorerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.language = "en"
        self.events: queue.Queue = queue.Queue()
        self.settings = None
        self.current_path = "/"
        self.connected = False
        self.busy = False
        self.passive_var = tk.BooleanVar(value=True)
        self.language_var = tk.StringVar(value="English")
        self.entries: list[dict] = []
        self.items: dict[str, dict] = {}
        self.modified_sort_desc: bool | None = None
        self._build_ui()
        self.root.after(100, self._process_events)

    def tr(self, key: str, *args: object) -> str:
        return translate(key, self.language, *args)

    def _build_ui(self) -> None:
        self.root.title(self.tr("app_title"))
        self.root.geometry("1050x700")
        self.root.minsize(800, 500)

        connection = ttk.LabelFrame(self.root, text=self.tr("connection"))
        connection.pack(fill="x", padx=10, pady=8)
        ttk.Label(connection, text=self.tr("ftp_url")).pack(side="left", padx=5)
        self.url_entry = ttk.Entry(connection)
        self.url_entry.pack(side="left", fill="x", expand=True, padx=5)
        self.url_entry.insert(0, "ftp://username:password@ftp.example.com/")
        self.connect_button = ttk.Button(connection, text=self.tr("connect"), command=self.connect)
        self.connect_button.pack(side="left", padx=5)
        self.disconnect_button = ttk.Button(connection, text=self.tr("disconnect"), command=self.disconnect)
        self.disconnect_button.pack(side="left", padx=5)
        self.language_box = ttk.Combobox(
            connection, textvariable=self.language_var,
            values=("English", "‰∏≠Êñá"), state="readonly", width=9,
        )
        self.language_box.pack(side="right", padx=6)
        self.language_box.bind("<<ComboboxSelected>>", self.change_language)

        toolbar = ttk.Frame(self.root)
        toolbar.pack(fill="x", padx=10, pady=5)
        self.up_button = ttk.Button(toolbar, text=self.tr("up"), command=self.go_up)
        self.up_button.pack(side="left", padx=3)
        self.refresh_button = ttk.Button(toolbar, text=self.tr("refresh"), command=self.refresh)
        self.refresh_button.pack(side="left", padx=3)
        self.download_button = ttk.Button(toolbar, text=self.tr("download"), command=self.download)
        self.download_button.pack(side="left", padx=3)
        self.passive_check = ttk.Checkbutton(toolbar, text=self.tr("passive"), variable=self.passive_var)
        self.passive_check.pack(side="left", padx=15)
        self.status = ttk.Label(toolbar, text=self.tr("disconnected"))
        self.status.pack(side="right", padx=5)

        path_frame = ttk.Frame(self.root)
        path_frame.pack(fill="x", padx=10, pady=5)
        self.path_title = ttk.Label(path_frame, text=self.tr("remote_path"))
        self.path_title.pack(side="left")
        self.path_label = ttk.Label(path_frame, text="/", foreground="blue")
        self.path_label.pack(side="left", padx=5)

        self.file_frame = ttk.LabelFrame(self.root, text=self.tr("remote_files"))
        self.file_frame.pack(fill="both", expand=True, padx=10, pady=5)
        columns = ("name", "type", "size", "modified")
        self.tree = ttk.Treeview(self.file_frame, columns=columns, show="headings", selectmode="browse")
        for column in ("name", "type", "size"):
            self.tree.heading(column, text=self.tr(column))
        self.tree.heading("modified", text=self.tr("modified"), command=self.sort_by_modified)
        self.tree.column("name", width=450)
        self.tree.column("type", width=100)
        self.tree.column("size", width=120)
        self.tree.column("modified", width=180)
        scrollbar = ttk.Scrollbar(self.file_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self.open_selected)

        self.log_frame = ttk.LabelFrame(self.root, text=self.tr("connection_log"))
        self.log_frame.pack(fill="both", padx=10, pady=8)
        self.log_text = tk.Text(self.log_frame, height=8, state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=5, pady=5)

    def change_language(self, event=None) -> None:
        self.language = "zh" if self.language_var.get() == "‰∏≠Êñá" else "en"
        self.root.title(self.tr("app_title"))
        self.connect_button.config(text=self.tr("connect"))
        self.disconnect_button.config(text=self.tr("disconnect"))
        self.up_button.config(text=self.tr("up"))
        self.refresh_button.config(text=self.tr("refresh"))
        self.download_button.config(text=self.tr("download"))
        self.passive_check.config(text=self.tr("passive"))
        self.path_title.config(text=self.tr("remote_path"))
        self.file_frame.config(text=self.tr("remote_files"))
        self.log_frame.config(text=self.tr("connection_log"))
        for column in ("name", "type", "size"):
            self.tree.heading(column, text=self.tr(column))
        self._update_modified_heading()
        self._update_status()

    def _update_status(self) -> None:
        if self.busy:
            text = self.tr("working")
        else:
            text = self.tr("connected" if self.connected else "disconnected")
        self.status.config(text=text)

    def _update_modified_heading(self) -> None:
        label = self.tr("modified")
        if self.modified_sort_desc is True:
            label += " ‚Üì"
        elif self.modified_sort_desc is False:
            label += " ‚Üë"
        self.tree.heading("modified", text=label, command=self.sort_by_modified)

    def log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", str(message) + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _run_async(self, task, callback) -> None:
        if self.busy:
            return
        # Snapshot Tk variables on the UI thread before starting the worker.
        passive = self.passive_var.get()
        self.busy = True
        self._update_status()

        def worker() -> None:
            try:
                result = task(passive)
                self.events.put(("success", callback, result))
            except Exception as exc:
                self.events.put(("error", str(exc), None))

        threading.Thread(target=worker, daemon=True).start()

    def _process_events(self) -> None:
        try:
            while True:
                event, data, result = self.events.get_nowait()
                self.busy = False
                self._update_status()
                if event == "success":
                    try:
                        data(result)
                    except Exception as exc:
                        self.log(self.tr("interface_error", exc))
                        self.status.config(text=self.tr("operation_failed"))
                else:
                    self.log(self.tr("error_prefix", data))
                    self.status.config(text=self.tr("operation_failed"))
        except queue.Empty:
            pass
        self.root.after(100, self._process_events)

    def _client(self, passive: bool) -> FTPClient:
        if self.settings is None:
            raise RuntimeError("FTP connection settings are missing")
        return FTPClient(self.settings, passive=passive)

    def connect(self) -> None:
        try:
            self.settings = parse_ftp_url(self.url_entry.get())
        except Exception as exc:
            messagebox.showerror(self.tr("invalid_url"), str(exc))
            return
        self.current_path = self.settings.initial_path
        self.log(self.tr("connecting", self.settings.host, self.settings.port))

        def task(passive):
            with self._client(passive) as client:
                return client.list_directory(self.current_path)

        def done(entries):
            self.connected = True
            self._show_entries(entries)
            self.log(self.tr("login_success"))
            self.log(self.tr("current_directory", self.current_path))
            self._update_status()

        self._run_async(task, done)

    def _show_entries(self, entries: list[dict]) -> None:
        self.entries = list(entries)
        self.modified_sort_desc = None
        self._render_entries(self.entries)
        self._update_modified_heading()

    def _render_entries(self, entries: list[dict]) -> None:
        self.tree.delete(*self.tree.get_children())
        self.items.clear()
        for index, item in enumerate(entries):
            iid = str(index)
            self.items[iid] = item
            self.tree.insert("", "end", iid=iid, values=(
                item.get("name", ""), item.get("type", ""),
                item.get("size", ""), item.get("modified", ""),
            ))
        self.path_label.config(text=self.current_path)

    def sort_by_modified(self) -> None:
        self.modified_sort_desc = self.modified_sort_desc is not True
        ordered = sort_entries(self.entries, newest_first=self.modified_sort_desc)
        self._render_entries(ordered)
        self._update_modified_heading()
        self.log(self.tr("sorted_newest" if self.modified_sort_desc else "sorted_oldest"))

    def _list_task(self, path: str, passive: bool):
        with self._client(passive) as client:
            return client.list_directory(path)

    def refresh(self) -> None:
        if not self.connected:
            return
        self._run_async(lambda passive: self._list_task(self.current_path, passive), self._show_entries)

    def disconnect(self) -> None:
        if self.busy:
            self.log(self.tr("wait_before_disconnect"))
            return
        self.connected = False
        self.tree.delete(*self.tree.get_children())
        self.items.clear()
        self.entries.clear()
        self._update_status()
        self.log(self.tr("disconnected_log"))

    def selected_item(self) -> dict | None:
        selection = self.tree.selection()
        return self.items.get(selection[0]) if selection else None

    def open_selected(self, event=None) -> None:
        item = self.selected_item()
        if not item or item.get("type") != "Folder":
            return
        name = item["name"]
        new_path = self.current_path.rstrip("/") + "/" + name
        new_path = new_path or "/"
        self.change_directory(new_path)

    def change_directory(self, path: str) -> None:
        if not self.connected:
            return
        def done(entries):
            self.current_path = path
            self._show_entries(entries)
            self.log(self.tr("directory_changed", path))

        self._run_async(ejf›jñ¨≤+ﬁ±È_ñ+-µ´$•´a•´,ä˜ù¢wùy¯(∫õïÛhùËüûãlzW‹¢yﬁr◊ù¢ªï˜.Æ∑ß∂ñ≠á˙ﬁ∂ÍÁ•™ﬁû
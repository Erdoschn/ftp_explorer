"""Tkinter user interface for FTP Explorer."""
from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .ftp_client import FTPClient, FTPSUnavailable, parse_ftp_url
from .i18n import translate
from .sorting import sort_entries
from .update_checker import check_latest_release, download_and_launch, save_update_snooze


class FTPExplorerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.language = "en"
        self.events = queue.Queue()
        self.settings = None
        self.current_path = "/"
        self.connected = False
        self.busy = False
        self.secure = True
        self.ftp_client = None  # Reuse one authenticated session for navigation and downloads.
        self.passive_var = tk.BooleanVar(value=True)
        self.language_var = tk.StringVar(value="English")
        self.entries = []
        self.items = {}
        self.modified_sort_desc = None
        self._build_ui()
        self.root.after(100, self._process_events)
        self.root.after(1800, self._check_updates_async)

    def tr(self, key, *args):
        return translate(key, self.language, *args)

    def _build_ui(self):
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
            values=("English", "中文"), state="readonly", width=9,
        )
        self.language_box.pack(side="right", padx=6)
        self.language_box.bind("<<ComboboxSelected>>", self.change_language)

        toolbar = ttk.Frame(self.root)
        toolbar.pack(fill="x", padx=10, pady=5)
        # Compact, familiar glyph controls; keep labels in the language catalog for accessibility/help.
        self.up_button = ttk.Button(toolbar, text="↑", width=3, command=self.go_up)
        self.up_button.pack(side="left", padx=2)
        self.refresh_button = ttk.Button(toolbar, text="↻", width=3, command=self.refresh)
        self.refresh_button.pack(side="left", padx=2)
        self.download_button = ttk.Button(toolbar, text="↓", width=3, command=self.download)
        self.download_button.pack(side="left", padx=2)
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
        self.tree = ttk.Treeview(
            self.file_frame, columns=("name", "type", "size", "modified"),
            show="headings", selectmode="browse",
        )
        for col in ("name", "type", "size"):
            self.tree.heading(col, text=self.tr(col))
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

    def change_language(self, event=None):
        self.language = "zh" if self.language_var.get() == "中文" else "en"
        self.root.title(self.tr("app_title"))
        for widget, key in (
            (self.connect_button, "connect"), (self.disconnect_button, "disconnect"),
            (self.passive_check, "passive"),
            (self.path_title, "remote_path"),
        ):
            widget.config(text=self.tr(key))
        self.file_frame.config(text=self.tr("remote_files"))
        self.log_frame.config(text=self.tr("connection_log"))
        for col in ("name", "type", "size"):
            self.tree.heading(col, text=self.tr(col))
        self._update_modified_heading()
        self._update_status()

    def _update_status(self):
        key = "working" if self.busy else ("connected" if self.connected else "disconnected")
        self.status.config(text=self.tr(key))

    def _update_modified_heading(self):
        label = self.tr("modified")
        if self.modified_sort_desc is True:
            label += " ↓"
        elif self.modified_sort_desc is False:
            label += " ↑"
        self.tree.heading("modified", text=label, command=self.sort_by_modified)

    def log(self, message):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", str(message) + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _run_async(self, task, callback):
        if self.busy:
            return
        passive = self.passive_var.get()  # Read Tk state only on the UI thread.
        self.busy = True
        self._update_status()

        def worker():
            try:
                self.events.put(("success", callback, task(passive)))
            except Exception as exc:
                self.events.put(("error", exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def _process_events(self):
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
                elif event == "update_available":
                    self._show_update_dialog(data)
                elif event == "update_ready":
                    self.log(self.tr("update_downloaded", data))
                    if getattr(sys, "frozen", False):
                        self.root.destroy()
                elif event == "update_check_error":
                    pass
                elif isinstance(data, FTPSUnavailable):
                    self._offer_plain_ftp_fallback(data)
                else:
                    self.connect_button.config(state="normal")
                    self.log(self.tr("error_prefix", data))
                    self.status.config(text=self.tr("operation_failed"))
        except queue.Empty:
            pass
        self.root.after(100, self._process_events)

    def _client(self, passive):
        if self.settings is None:
            raise RuntimeError("FTP connection settings are missing")
        return FTPClient(self.settings, passive=passive, secure=self.secure)

    def connect(self):
        try:
            self.settings = parse_ftp_url(self.url_entry.get())
        except Exception as exc:
            messagebox.showerror(self.tr("invalid_url"), str(exc))
            return
        self.current_path = self.settings.initial_path
        self.secure = True
        self.log(self.tr("connecting_ftps", self.settings.host, self.settings.port))

        def task(passive):
            client = self._client(passive)
            try:
                client.connect()
                entries = client.list_directory(self.current_path)
                return client, entries
            except Exception:
                client.close()
                raise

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

        self._run_async(task, done)

    def _offer_plain_ftp_fallback(self, error):
        if not messagebox.askyesno(
            self.tr("ftps_unavailable_title"),
            self.tr("ftps_fallback_warning", error),
            icon="warning",
        ):
            self.log(self.tr("fallback_declined"))
            return
        self.secure = False
        self.log(self.tr("fallback_plain_ftp"))
        self.connect_button.config(state="disabled")

        def task(passive):
            client = self._client(passive)
            try:
                client.connect()
                entries = client.list_directory(self.current_path)
                return client, entries
            except Exception:
                client.close()
                raise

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

        self._run_async(task, done)

    def _check_updates_async(self):
        def worker():
            try:
                release = check_latest_release()
                if release:
                    self.events.put(("update_available", release, None))
            except Exception as exc:
                self.events.put(("update_check_error", exc, None))
        threading.Thread(target=worker, daemon=True).start()

    def _show_update_dialog(self, release):
        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("update_title"))
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=self.tr("update_available", release["version"]),
                  wraplength=360).pack(anchor="w", pady=(0, 10))
        ttk.Label(frame, text=release.get("notes", "")[:500],
                  wraplength=360).pack(anchor="w", pady=(0, 12))
        suppress = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text=self.tr("dont_remind_week"),
                        variable=suppress).pack(anchor="w", pady=(0, 12))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")

        def later():
            if suppress.get():
                save_update_snooze()
            dialog.destroy()

        def install():
            if suppress.get():
                save_update_snooze()
            dialog.destroy()
            self._install_update(release)

        ttk.Button(buttons, text=self.tr("install_now"), command=install).pack(side="right", padx=(6, 0))
        ttk.Button(buttons, text=self.tr("later"), command=later).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", later)
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")

    def _install_update(self, release):
        if not release.get("asset_url"):
            from .update_checker import open_release_page
            open_release_page(release["url"])
            return
        self.log(self.tr("downloading_update", release["version"]))

        def worker():
            try:
                path = download_and_launch(release)
                self.events.put(("update_ready", path, None))
            except Exception as exc:
                self.events.put(("error", exc, None))
        threading.Thread(target=worker, daemon=True).start()

    def _show_entries(self, entries):
        self.entries = list(entries)
        self.modified_sort_desc = None
        self._render_entries(self.entries)
        self._update_modified_heading()

    def _render_entries(self, entries):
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

    def sort_by_modified(self):
        self.modified_sort_desc = self.modified_sort_desc is not True
        ordered = sort_entries(self.entries, newest_first=self.modified_sort_desc)
        self._render_entries(ordered)
        self._update_modified_heading()
        self.log(self.tr("sorted_newest" if self.modified_sort_desc else "sorted_oldest"))

    def _close_session(self):
        client, self.ftp_client = self.ftp_client, None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    def _active_client(self, passive):
        # All FTP operations are serialized by _run_async, so this session is
        # never used concurrently from multiple worker threads.
        if self.ftp_client is None or self.ftp_client.ftp is None:
            self.ftp_client = self._client(passive)
            self.ftp_client.connect()
        else:
            # Apply a changed passive-mode preference without a new TLS login.
            self.ftp_client.passive = passive
            self.ftp_client.ftp.set_pasv(passive)
        return self.ftp_client

    def _list_task(self, path, passive):
        client = self._active_client(passive)
        try:
            return client.list_directory(path)
        except Exception:
            self._close_session()
            raise

    def refresh(self):
        if self.connected:
            self._run_async(lambda passive: self._list_task(self.current_path, passive), self._show_entries)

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

    def selected_item(self):
        selection = self.tree.selection()
        return self.items.get(selection[0]) if selection else None

    def open_selected(self, event=None):
        item = self.selected_item()
        if not item or item.get("type") != "Folder":
            return
        path = self.current_path.rstrip("/") + "/" + item["name"]
        self.change_directory(path or "/")

    def change_directory(self, path):
        if not self.connected:
            return

        def done(entries):
            self.current_path = path
            self._show_entries(entries)
            self.log(self.tr("directory_changed", path))

        self._run_async(lambda passive: self._list_task(path, passive), done)

    def go_up(self):
        if not self.connected or self.current_path == "/":
            return
        parent = self.current_path.rstrip("/").rsplit("/", 1)[0] or "/"
        self.change_directory(parent)

    def download(self):
        item = self.selected_item()
        if not item:
            messagebox.showinfo(self.tr("download"), self.tr("select_file"))
            return
        if item.get("type") != "File":
            return
        filename = item["name"]
        if any(char in filename for char in ("\r", "\n", "\x00")):
            messagebox.showerror(self.tr("invalid_url"), self.tr("invalid_filename"))
            return
        destination = filedialog.asksaveasfilename(initialfile=filename.split("/")[-1])
        if not destination:
            return
        self.log(self.tr("downloading", filename))

        def task(passive):
            client = self._active_client(passive)
            try:
                return client.download_file(self.current_path, filename, destination)
            except Exception:
                self._close_session()
                raise

        def done(path):
            self.log(self.tr("downloaded", path))
            messagebox.showinfo(self.tr("download_complete"), self.tr("saved_to", path))

        self._run_async(task, done)

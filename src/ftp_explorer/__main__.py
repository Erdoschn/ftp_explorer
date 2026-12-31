"""Run FTP Explorer with ``python -m ftp_explorer``."""

# 模块职责：应用入口：创建 Tk 根窗口、设置窗口图标、实例化主控制器并启动事件循环。

import sys
import tkinter as tk
from pathlib import Path

from .app import FTPExplorerApp


def main() -> None:
    root = tk.Tk()
    # Use the same custom brand mark as the packaged EXE and Windows taskbar.
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    icon_path = base / "assets" / "app_icon.ico"
    try:
        root.iconbitmap(default=str(icon_path))
    except tk.TclError:
        # Keep startup functional if a source checkout has not generated assets yet.
        pass
    FTPExplorerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

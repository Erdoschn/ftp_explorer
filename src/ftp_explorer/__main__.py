"""Run FTP Explorer with ``python -m ftp_explorer``."""

import tkinter as tk

from .app import FTPExplorerApp


def main() -> None:
    root = tk.Tk()
    FTPExplorerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

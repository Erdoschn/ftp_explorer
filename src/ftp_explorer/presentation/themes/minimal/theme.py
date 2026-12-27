"""Minimal visual theme pack. No FTP or application business rules live here."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class ThemePack:
    """Visual tokens and ttk styling for the Minimal theme."""

    palette = {
        "window": "#F6F7F9",
        "surface": "#FFFFFF",
        "surface_muted": "#F1F3F5",
        "text": "#20242A",
        "muted": "#737B86",
        "border": "#E3E7EC",
        "accent": "#2864DC",
        "accent_hover": "#1E55C4",
        "accent_pressed": "#1949A8",
        "success": "#23865B",
        "danger": "#B54747",
        "row_alt": "#F8FAFC",
        "selection": "#E8F0FF",
    }

    def apply(self, root) -> None:
        root.configure(background=self.palette["window"])
        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        p = self.palette
        style.configure(".", font=("Segoe UI", 10), foreground=p["text"])
        style.configure("TFrame", background=p["window"])
        style.configure("Card.TFrame", background=p["surface"])
        style.configure("CardOuter.TFrame", background=p["window"])
        style.configure("TLabel", background=p["window"], foreground=p["text"])
        style.configure("Card.TLabel", background=p["surface"], foreground=p["text"])
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 19), background=p["window"])
        style.configure("Subtitle.TLabel", font=("Segoe UI", 9), background=p["window"], foreground=p["muted"])
        style.configure("Section.TLabel", font=("Segoe UI Semibold", 11), background=p["surface"])
        style.configure("Muted.TLabel", background=p["surface"], foreground=p["muted"])
        style.configure("Path.TLabel", background=p["surface"], foreground=p["accent"], font=("Segoe UI", 10))
        style.configure("Status.TLabel", background=p["window"], foreground=p["muted"], font=("Segoe UI", 9))
        style.configure("TEntry", padding=(11, 9), fieldbackground=p["surface"], bordercolor=p["border"])
        style.map("TEntry", bordercolor=[("focus", p["accent"])])
        style.configure("TButton", padding=(12, 8), borderwidth=0, background=p["surface_muted"])
        style.map("TButton", background=[("active", "#E7EBF0"), ("disabled", p["surface_muted"])])
        style.configure("Accent.TButton", padding=(16, 9), background=p["accent"], foreground="#FFFFFF", font=("Segoe UI Semibold", 10))
        style.map("Accent.TButton", background=[("active", p["accent_hover"]), ("pressed", p["accent_pressed"])], foreground=[("disabled", "#DCE5F7")])
        style.configure("Quiet.TButton", padding=(10, 8), background=p["surface"], foreground=p["text"])
        style.map("Quiet.TButton", background=[("active", p["surface_muted"])])
        style.configure("Danger.TButton", padding=(10, 8), background=p["surface"], foreground=p["danger"])
        style.configure("TRadiobutton", background=p["surface"], padding=(4, 5))
        style.configure("TCheckbutton", background=p["surface"], padding=(4, 5))
        style.configure("Treeview", background=p["surface"], fieldbackground=p["surface"], foreground=p["text"], rowheight=36, borderwidth=0, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", background=p["surface"], foreground=p["muted"], font=("Segoe UI Semibold", 9), relief="flat", padding=(10, 11))
        style.map("Treeview", background=[("selected", p["selection"])], foreground=[("selected", p["text"])])
        style.map("Treeview.Heading", background=[("active", p["surface_muted"])])
        style.configure("Vertical.TScrollbar", background=p["surface_muted"], troughcolor=p["surface"], borderwidth=0, arrowsize=12)
        style.configure("Horizontal.TProgressbar", troughcolor=p["surface_muted"], background=p["accent"], bordercolor=p["surface_muted"], lightcolor=p["accent"], darkcolor=p["accent"])

    def create_card(self, parent, padding=10):
        """Create a subtly rounded surface and return (outer, content frame).

        Geometry and drawing belong to the theme pack, not the application layer.
        """
        outer = ttk.Frame(parent, style="CardOuter.TFrame")
        canvas = tk.Canvas(
            outer, highlightthickness=0, bd=0,
            background=self.palette["window"],
        )
        canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
        content = ttk.Frame(outer, style="Card.TFrame")
        if isinstance(padding, (tuple, list)):
            if len(padding) == 2:
                padx, pady = padding
            elif len(padding) == 4:
                padx, pady = (padding[0], padding[2]), (padding[1], padding[3])
            else:
                padx = pady = 10
        else:
            padx = pady = padding
        content.pack(fill="both", expand=True, padx=padx, pady=pady)

        def redraw(event):
            canvas.delete("card-shape")
            width, height = max(event.width, 1), max(event.height, 1)
            radius = min(12, width / 2, height / 2)
            points = [
                radius, 1, width - radius, 1,
                width - 1, radius, width - 1, height - radius,
                width - radius, height - 1, radius, height - 1,
                1, height - radius, 1, radius,
            ]
            canvas.create_polygon(
                points, smooth=True, splinesteps=24,
                fill=self.palette["surface"], outline=self.palette["border"],
                width=1, tags="card-shape",
            )
            canvas.tag_lower("card-shape")

        canvas.bind("<Configure>", redraw)
        return outer, content

    def configure_tree(self, tree) -> None:
        tree.tag_configure("even", background=self.palette["surface"])
        tree.tag_configure("odd", background=self.palette["row_alt"])

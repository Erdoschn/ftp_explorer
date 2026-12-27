"""Minimal visual theme pack. No FTP or application business rules live here."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class _CanvasScrollbar:
    """Slim, theme-owned scrollbar with a rectangular, softly rounded thumb."""

    def __init__(self, parent, command, palette):
        self.command = command
        self.palette = palette
        self.canvas = tk.Canvas(
            parent, width=12, highlightthickness=0, bd=0,
            background=palette["surface"], cursor="arrow",
        )
        self.first = 0.0
        self.last = 1.0
        self.drag_origin = None
        self.thumb_bounds = (0, 0)
        self.canvas.bind("<Configure>", self._draw)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Enter>", self._enter)
        self.canvas.bind("<Leave>", self._leave)
        self.hovered = False

    def pack(self, *args, **kwargs):
        self.canvas.pack(*args, **kwargs)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self._draw()

    def _draw(self, event=None):
        c = self.canvas
        c.delete("all")
        height = max(c.winfo_height(), 1)
        width = max(c.winfo_width(), 1)
        if self.last - self.first >= 0.999:
            self.thumb_bounds = (0, height)
            return
        thumb_h = max(26, int(height * (self.last - self.first)))
        top = int((height - thumb_h) * self.first / max(1e-9, 1 - (self.last - self.first)))
        top = max(1, min(height - thumb_h - 1, top))
        bottom = top + thumb_h
        self.thumb_bounds = (top, bottom)
        pad = 3 if self.hovered else 4
        color = self.palette["scroll_hover"] if self.hovered else self.palette["scroll_thumb"]
        self._rounded_rect(c, pad, top, width - pad, bottom, 3, color)

    @staticmethod
    def _rounded_rect(canvas, x1, y1, x2, y2, radius, fill):
        r = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
        points = [
            x1+r,y1, x2-r,y1, x2,y1+r, x2,y2-r,
            x2-r,y2, x1+r,y2, x1,y2-r, x1,y1+r,
        ]
        canvas.create_polygon(points, smooth=True, splinesteps=16, fill=fill, outline="")

    def _press(self, event):
        top, bottom = self.thumb_bounds
        if top <= event.y <= bottom and self.last - self.first < 0.999:
            self.drag_origin = (event.y, self.first)
        elif event.y < top:
            self.command("scroll", -1, "pages")
        else:
            self.command("scroll", 1, "pages")

    def _drag(self, event):
        if self.drag_origin is None:
            return
        origin_y, origin_first = self.drag_origin
        height = max(self.canvas.winfo_height(), 1)
        fraction = (event.y - origin_y) / height
        self.command("moveto", max(0.0, min(1.0, origin_first + fraction)))

    def _release(self, event):
        self.drag_origin = None

    def _enter(self, event):
        self.hovered = True
        self._draw()

    def _leave(self, event):
        self.hovered = False
        self._draw()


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
        "scroll_thumb": "#C9D0D9",
        "scroll_hover": "#9DA8B6",
    }

    def __init__(self):
        self._images = {}

    def _checkbox_image(self, fill, outline, checked=False):
        image = tk.PhotoImage(width=16, height=16)
        image.put(self.palette["surface"], to=(0, 0, 16, 16))
        for y in range(1, 15):
            for x in range(1, 15):
                # Rounded-square mask: a 3 px corner radius, never a circular control.
                outside = False
                if x < 4 and y < 4:
                    outside = (x - 4) ** 2 + (y - 4) ** 2 > 9
                elif x > 11 and y < 4:
                    outside = (x - 11) ** 2 + (y - 4) ** 2 > 9
                elif x < 4 and y > 11:
                    outside = (x - 4) ** 2 + (y - 11) ** 2 > 9
                elif x > 11 and y > 11:
                    outside = (x - 11) ** 2 + (y - 11) ** 2 > 9
                if outside:
                    image.put(self.palette["surface"], (x, y))
                elif x in (1, 14) or y in (1, 14):
                    image.put(outline, (x, y))
                else:
                    image.put(fill, (x, y))
        if checked:
            for x, y in ((4, 8), (5, 9), (6, 10), (7, 9), (8, 8), (9, 7), (10, 6), (11, 5)):
                image.put("#FFFFFF", (x, y))
        return image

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

        # Custom 16 px rounded-square indicator: checkbox styling stays inside the theme pack.
        self._images = {
            "unchecked": self._checkbox_image(p["surface"], p["border"]),
            "checked": self._checkbox_image(p["accent"], p["accent"], checked=True),
            "hover": self._checkbox_image(p["surface"], p["accent"]),
            "disabled": self._checkbox_image(p["surface_muted"], p["border"]),
        }
        style.element_create(
            "Minimal.Checkbutton.indicator", "image", self._images["unchecked"],
            ("selected", self._images["checked"]),
            ("active", self._images["hover"]),
            ("disabled", self._images["disabled"]),
        )
        style.layout("Minimal.TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("Minimal.Checkbutton.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "", "children": [
                    ("Checkbutton.label", {"sticky": "nswe"})
                ]}),
            ]}),
        ])
        style.configure("Minimal.TCheckbutton", background=p["surface"], padding=(4, 5), focuscolor=p["surface"])
        style.map("Minimal.TCheckbutton", background=[("active", p["surface"])])

        style.configure("Treeview", background=p["surface"], fieldbackground=p["surface"], foreground=p["text"], rowheight=36, borderwidth=0, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", background=p["surface"], foreground=p["muted"], font=("Segoe UI Semibold", 9), relief="flat", padding=(10, 11))
        style.map("Treeview", background=[("selected", p["selection"])], foreground=[("selected", p["text"])])
        style.map("Treeview.Heading", background=[("active", p["surface_muted"])])
        style.configure("Horizontal.TProgressbar", troughcolor=p["surface_muted"], background=p["accent"], bordercolor=p["surface_muted"], lightcolor=p["accent"], darkcolor=p["accent"])

    def create_card(self, parent, padding=10):
        """Create a subtly rounded surface and return (outer, content frame)."""
        outer = ttk.Frame(parent, style="CardOuter.TFrame")
        canvas = tk.Canvas(outer, highlightthickness=0, bd=0, background=self.palette["window"])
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
            radius = min(9, width / 2, height / 2)
            points = [
                radius, 1, width-radius, 1, width-1, radius,
                width-1, height-radius, width-radius, height-1,
                radius, height-1, 1, height-radius, 1, radius,
            ]
            canvas.create_polygon(points, smooth=True, splinesteps=20,
                                  fill=self.palette["surface"], outline=self.palette["border"],
                                  width=1, tags="card-shape")
            canvas.tag_lower("card-shape")

        canvas.bind("<Configure>", redraw)
        return outer, content

    def create_scrollbar(self, parent, orient, command):
        """Create a theme-owned scrollbar widget compatible with Treeview yscrollcommand."""
        if orient != "vertical":
            raise ValueError("Minimal theme currently provides a vertical scrollbar.")
        return _CanvasScrollbar(parent, command, self.palette)

    def configure_tree(self, tree) -> None:
        tree.tag_configure("even", background=self.palette["surface"])
        tree.tag_configure("odd", background=self.palette["row_alt"])

"""Minimal visual theme pack. No FTP or application business rules live here."""

# 模块职责：Minimal 主题实现：集中提供颜色令牌、控件样式、自绘按钮/滚动条及文件列表外观。
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


MAX_CORNER_RADIUS = 6.0


# 职责说明：内部辅助函数：封装 corner radius 相关处理，供本模块其他流程调用。
def _corner_radius(width, height):
    """Use one-eighth of the short side, capped to avoid pill-like corners."""
    return min(MAX_CORNER_RADIUS, max(0.0, min(width, height)) / 8)


# 职责说明：内部辅助函数：封装 resolve kaiti family 相关处理，供本模块其他流程调用。
def _resolve_kaiti_family(available_families):
    """Return the installed KaiTi family name, tolerating Windows font aliases.

    Tk reports font family names differently across Windows language settings.
    Prefer the actual installed KaiTi name instead of relying on a hard-coded
    spelling that may silently fall back to the default UI font.
    """
    installed = {str(name).casefold(): str(name) for name in available_families}
    for alias in ("KaiTi", "楷体", "KaiTi_GB2312"):
        match = installed.get(alias.casefold())
        if match:
            return match
    # Preserve a readable status label on systems where KaiTi is not installed.
    for fallback in ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"):
        match = installed.get(fallback.casefold())
        if match:
            return match
    return "KaiTi"


class _CanvasButton(tk.Canvas):
    """Flat custom button whose corner radius scales with its shortest side."""

    # 职责说明：初始化控制器状态、加载本地偏好并启动界面与定时事件处理。
    def __init__(self, parent, palette, text="", command=None, style="Quiet.TButton", width=None, background=None, icon_only=False, tooltip=None):
        import tkinter.font as tkfont

        self.palette = palette
        self.label = text
        self.command = command
        self.variant = "accent" if style == "Accent.TButton" else ("danger" if style == "Danger.TButton" else "quiet")
        self.icon_only = icon_only
        self.tooltip = tooltip
        self.disabled = False
        self.hovered = False
        self.pressed = False
        self.font = tkfont.Font(
            root=parent,
            family="Segoe UI Symbol" if icon_only else ("Segoe UI Semibold" if self.variant == "accent" else "Segoe UI"),
            size=18 if icon_only else 11,
        )
        natural = 40 if icon_only else self.font.measure(text) + 30
        if width and not icon_only:
            natural = max(natural, self.font.measure("M" * width) + 20)
        height = 40 if icon_only else 42
        super().__init__(parent, width=natural, height=height, highlightthickness=0,
                         bd=0, relief="flat", background=background or palette["window"],
                         cursor="hand2", takefocus=True)
        self.bind("<Configure>", self._draw)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Return>", self._invoke)
        self.bind("<space>", self._invoke)
        self._draw()

    # 职责说明：内部辅助函数：封装 configure 相关处理，供本模块其他流程调用。
    def configure(self, cnf=None, **kwargs):
        if "text" in kwargs:
            self.label = kwargs.pop("text")
            kwargs.setdefault("width", self.font.measure(self.label) + 28)
        if "state" in kwargs:
            self.disabled = kwargs.pop("state") == "disabled"
            kwargs.setdefault("cursor", "arrow" if self.disabled else "hand2")
        result = super().configure(cnf, **kwargs)
        # Canvas items do not repaint when only their text changes and the
        # requested widget width stays the same (for example, 41% -> 42%).
        self._draw()
        return result

    config = configure

    # 职责说明：内部辅助函数：封装 shape 相关处理，供本模块其他流程调用。
    def _shape(self, x1, y1, x2, y2, radius, fill, outline=""):
        r = min(_corner_radius(x2-x1, y2-y1), (x2-x1)/2, (y2-y1)/2)
        k = 0.55228475
        points = [x1+r, y1, x2-r, y1]
        curves = [
            ((x2-r,y1),(x2-r+k*r,y1),(x2,y1+r-k*r),(x2,y1+r)),
            ((x2,y2-r),(x2,y2-r+k*r),(x2-r+k*r,y2),(x2-r,y2)),
            ((x1+r,y2),(x1+r-k*r,y2),(x1,y2-r+k*r),(x1,y2-r)),
            ((x1,y1+r),(x1,y1+r-k*r),(x1+r-k*r,y1),(x1+r,y1)),
        ]
        for p0,p1,p2,p3 in curves:
            for step in range(1,6):
                t=step/5; u=1-t
                points.extend((u**3*p0[0]+3*u*u*t*p1[0]+3*u*t*t*p2[0]+t**3*p3[0],
                               u**3*p0[1]+3*u*u*t*p1[1]+3*u*t*t*p2[1]+t**3*p3[1]))
            if p3 == curves[0][3]: points.extend((x2,y2-r))
            elif p3 == curves[1][3]: points.extend((x1+r,y2))
            elif p3 == curves[2][3]: points.extend((x1,y1+r))
        self.create_polygon(points, smooth=False, fill=fill, outline=outline, width=1 if outline else 0)

    # 职责说明：内部辅助函数：封装 draw 相关处理，供本模块其他流程调用。
    def _draw(self, event=None):
        self.delete("all")
        w=max(self.winfo_width(), self.winfo_reqwidth())
        h=max(self.winfo_height(), self.winfo_reqheight())
        if self.disabled:
            fill=self.palette["surface_muted"]
            foreground=self.palette["muted"]
        elif self.icon_only:
            fill = self.palette["selection"] if self.pressed else (
                self.palette["surface_muted"] if self.hovered else self.palette["surface"]
            )
            foreground = self.palette["accent"] if self.hovered or self.pressed else self.palette["text"]
        elif self.variant == "accent":
            fill=self.palette["accent_pressed"] if self.pressed else (self.palette["accent_hover"] if self.hovered else self.palette["accent"])
            foreground="#FFFFFF"
        elif self.variant == "danger":
            fill="#EAC6BF" if self.pressed else ("#F1D7D1" if self.hovered else "#F8E8E5")
            foreground=self.palette["danger"]
        else:
            fill=self.palette["surface_muted"] if self.hovered or self.pressed else self.palette["surface"]
            foreground=self.palette["text"]
        # Draw the border on the same rounded path as the fill; a rectangular
        # outline would leave sharp corners around an otherwise rounded button.
        outline = self.palette["border"] if self.icon_only or self.variant in {"quiet", "danger"} else ""
        self._shape(1, 1, w - 1, h - 1, _corner_radius(w - 2, h - 2), fill, outline)
        self.create_text(w/2,h/2,text=self.label,font=self.font,fill=foreground)

    # 职责说明：内部辅助函数：封装 enter 相关处理，供本模块其他流程调用。
    def _enter(self, event):
        self.hovered=True; self._draw()

    # 职责说明：内部辅助函数：封装 leave 相关处理，供本模块其他流程调用。
    def _leave(self, event):
        self.hovered=False; self.pressed=False; self._draw()

    # 职责说明：内部辅助函数：封装 press 相关处理，供本模块其他流程调用。
    def _press(self, event):
        if not self.disabled:
            self.pressed=True; self._draw()

    # 职责说明：内部辅助函数：封装 release 相关处理，供本模块其他流程调用。
    def _release(self, event):
        invoke = self.pressed and not self.disabled and 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
        self.pressed=False; self._draw()
        if invoke and self.command:
            self.command()

    # 职责说明：内部辅助函数：封装 invoke 相关处理，供本模块其他流程调用。
    def _invoke(self, event=None):
        if not self.disabled and self.command:
            self.command()


class _CanvasScrollbar:
    """Slim, theme-owned scrollbar with a rectangular, softly rounded thumb."""

    # 职责说明：初始化控制器状态、加载本地偏好并启动界面与定时事件处理。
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

    # 职责说明：内部辅助函数：封装 pack 相关处理，供本模块其他流程调用。
    def pack(self, *args, **kwargs):
        self.canvas.pack(*args, **kwargs)

    # 职责说明：内部辅助函数：封装 set 相关处理，供本模块其他流程调用。
    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self._draw()

    # 职责说明：内部辅助函数：封装 draw 相关处理，供本模块其他流程调用。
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
        self._rounded_rect(c, pad, top, width - pad, bottom, 2, color)

    @staticmethod
    def _rounded_rect(canvas, x1, y1, x2, y2, radius, fill):
        # Scale corner curvature to the rectangle's shortest side (1/8),
        # so the radius remains visually consistent across component sizes.
        r = _corner_radius(x2 - x1, y2 - y1)
        # Sample cubic corner curves, retaining perfectly straight side segments.
        k = 0.55228475
        points = [x1+r, y1, x2-r, y1]
        corners = [
            ((x2-r, y1), (x2-r+k*r, y1), (x2, y1+r-k*r), (x2, y1+r)),
            ((x2, y2-r), (x2, y2-r+k*r), (x2-r+k*r, y2), (x2-r, y2)),
            ((x1+r, y2), (x1+r-k*r, y2), (x1, y2-r+k*r), (x1, y2-r)),
            ((x1, y1+r), (x1, y1+r-k*r), (x1+r-k*r, y1), (x1+r, y1)),
        ]
        for p0, p1, p2, p3 in corners:
            for step in range(1, 6):
                t = step / 5
                u = 1 - t
                x = u**3*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t**3*p3[0]
                y = u**3*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t**3*p3[1]
                points.extend((x, y))
            if p3 != corners[-1][3]:
                if p3 == corners[0][3]:
                    points.extend((x2, y2-r))
                elif p3 == corners[1][3]:
                    points.extend((x1+r, y2))
                elif p3 == corners[2][3]:
                    points.extend((x1, y1+r))
        canvas.create_polygon(points, smooth=False, fill=fill, outline="")

    # 职责说明：内部辅助函数：封装 press 相关处理，供本模块其他流程调用。
    def _press(self, event):
        top, bottom = self.thumb_bounds
        if top <= event.y <= bottom and self.last - self.first < 0.999:
            self.drag_origin = (event.y, self.first)
        elif event.y < top:
            self.command("scroll", -1, "pages")
        else:
            self.command("scroll", 1, "pages")

    # 职责说明：内部辅助函数：封装 drag 相关处理，供本模块其他流程调用。
    def _drag(self, event):
        if self.drag_origin is None:
            return
        origin_y, origin_first = self.drag_origin
        height = max(self.canvas.winfo_height(), 1)
        fraction = (event.y - origin_y) / height
        self.command("moveto", max(0.0, min(1.0, origin_first + fraction)))

    # 职责说明：内部辅助函数：封装 release 相关处理，供本模块其他流程调用。
    def _release(self, event):
        self.drag_origin = None

    # 职责说明：内部辅助函数：封装 enter 相关处理，供本模块其他流程调用。
    def _enter(self, event):
        self.hovered = True
        self._draw()

    # 职责说明：内部辅助函数：封装 leave 相关处理，供本模块其他流程调用。
    def _leave(self, event):
        self.hovered = False
        self._draw()


class ThemePack:
    """Visual tokens and ttk styling for the Minimal theme."""

    palette = {
        "window": "#F4EDE3",
        "surface": "#FFFCF7",
        "surface_muted": "#EFE6DA",
        "text": "#29251F",
        "muted": "#777067",
        "border": "#DED2C3",
        "accent": "#2864DC",
        "accent_hover": "#1E55C4",
        "accent_pressed": "#1949A8",
        "success": "#23865B",
        "warning": "#F0B429",
        "danger": "#B54747",
        "row_alt": "#FAF5EE",
        "selection": "#F3E5D4",
        "scroll_thumb": "#D1C4B5",
        "scroll_hover": "#B4A493",
    }

    # 职责说明：初始化控制器状态、加载本地偏好并启动界面与定时事件处理。
    def __init__(self):
        self._images = {}

    # 职责说明：内部辅助函数：封装 checkbox image 相关处理，供本模块其他流程调用。
    def _checkbox_image(self, fill, outline, checked=False):
        # Transparent 18 px rounded rectangle: straight horizontal/vertical edges,
        # with only a restrained 3 px cubic-style corner radius.
        width = height = 18
        radius = _corner_radius(width, height)
        image = tk.PhotoImage(width=width, height=height)
        for y in range(height):
            for x in range(width):
                dx = max(radius - x - 0.5, 0, x + 0.5 - (width - radius))
                dy = max(radius - y - 0.5, 0, y + 0.5 - (height - radius))
                outside = dx * dx + dy * dy > radius * radius
                if outside:
                    image.transparency_set(x, y, True)
                    continue
                edge = (
                    x < 1 or x >= width - 1 or y < 1 or y >= height - 1
                )
                image.put(outline if edge else fill, (x, y))
        if checked:
            # Crisp, centered checkmark; no bevel, shadow, or raised edge.
            for x, y in ((4, 9), (5, 10), (6, 11), (7, 10),
                         (8, 9), (9, 8), (10, 7), (11, 6), (12, 5)):
                image.put("#FFFFFF", (x, y))
        return image

    # 职责说明：把主题色、字体、控件布局和状态映射应用到 Tk 根窗口。
    def apply(self, root) -> None:
        root.configure(background=self.palette["window"])
        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        p = self.palette
        style.configure(".", font=("Segoe UI", 11), foreground=p["text"])
        style.configure("TFrame", background=p["window"])
        style.configure("Card.TFrame", background=p["surface"])
        style.configure("CardOuter.TFrame", background=p["window"])
        style.configure("TLabel", background=p["window"], foreground=p["text"])
        style.configure("Card.TLabel", background=p["surface"], foreground=p["text"])
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 21), background=p["window"])
        style.configure("Subtitle.TLabel", font=("Segoe UI", 10), background=p["window"], foreground=p["muted"])
        style.configure("Section.TLabel", font=("Segoe UI Semibold", 12), background=p["surface"])
        style.configure("Muted.TLabel", background=p["surface"], foreground=p["muted"])
        style.configure("Path.TLabel", background=p["surface"], foreground=p["accent"], font=("Segoe UI", 10))
        # Resolve the installed KaiTi family name because Tk may report its
        # English or localized name depending on the Windows display language.
        # The larger bold status typeface keeps connection state easy to scan.
        import tkinter.font as tkfont
        status_family = _resolve_kaiti_family(tkfont.families(root))
        style.configure(
            "Status.TLabel",
            # Match the white card surface behind the status indicator.
            background=p["surface"],
            foreground=p["muted"],
            font=(status_family, 12, "bold"),
        )
        style.configure("TEntry", padding=(11, 9), fieldbackground=p["surface"], bordercolor=p["border"])
        style.configure("Minimal.TCombobox", padding=(9, 7), fieldbackground=p["surface"],
                        background=p["surface_muted"], bordercolor=p["border"], arrowcolor=p["muted"])
        style.map("Minimal.TCombobox", fieldbackground=[("readonly", p["surface"])],
                  bordercolor=[("focus", p["accent"])], background=[("active", p["surface_muted"])])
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

        # Update dialogs sit directly on the warm window surface, not a white card.
        update_checkbox_images = {
            "unchecked": self._checkbox_image(p["window"], p["border"]),
            "checked": self._checkbox_image(p["accent"], p["accent"], checked=True),
            "hover": self._checkbox_image(p["window"], p["accent"]),
            "disabled": self._checkbox_image(p["surface_muted"], p["border"]),
        }
        self._images.update({f"update_{key}": image for key, image in update_checkbox_images.items()})
        style.element_create(
            "Update.Checkbutton.indicator", "image", self._images["update_unchecked"],
            ("selected", self._images["update_checked"]),
            ("active", self._images["update_hover"]),
            ("disabled", self._images["update_disabled"]),
        )
        style.layout("Update.TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("Update.Checkbutton.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "", "children": [
                    ("Checkbutton.label", {"sticky": "nswe"})
                ]}),
            ]}),
        ])
        style.configure("Update.TCheckbutton", background=p["window"], padding=(4, 5),
                        focuscolor=p["window"])
        style.map("Update.TCheckbutton", background=[("active", p["window"])])

        style.configure("Treeview", background=p["surface"], fieldbackground=p["surface"], foreground=p["text"], rowheight=40, borderwidth=0, font=("Segoe UI", 11))
        style.configure("Treeview.Heading", background=p["surface"], foreground=p["muted"], font=("Segoe UI Semibold", 10), relief="flat", padding=(10, 12))
        style.map("Treeview", background=[("selected", p["selection"])], foreground=[("selected", p["text"])])
        style.map("Treeview.Heading", background=[("active", p["surface_muted"])])
        style.configure("Horizontal.TProgressbar", troughcolor=p["surface_muted"], background=p["accent"], bordercolor=p["surface_muted"], lightcolor=p["accent"], darkcolor=p["accent"])

    # 职责说明：创建统一外观的卡片容器。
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

        # 职责说明：内部辅助函数：封装 redraw 相关处理，供本模块其他流程调用。
        def redraw(event):
            canvas.delete("card-shape")
            width, height = max(event.width, 1), max(event.height, 1)
            radius = _corner_radius(width, height)
            # The sides remain straight; only the four corners use cubic curves.
            k = 0.55228475
            points = [radius, 1, width-radius, 1]
            corners = [
                ((width-radius, 1), (width-radius+k*radius, 1), (width-1, radius-k*radius), (width-1, radius)),
                ((width-1, height-radius), (width-1, height-radius+k*radius), (width-radius+k*radius, height-1), (width-radius, height-1)),
                ((radius, height-1), (radius-k*radius, height-1), (1, height-radius+k*radius), (1, height-radius)),
                ((1, radius), (1, radius-k*radius), (radius-k*radius, 1), (radius, 1)),
            ]
            for p0, p1, p2, p3 in corners:
                for step in range(1, 6):
                    t = step / 5
                    u = 1 - t
                    x = u**3*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t**3*p3[0]
                    y = u**3*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t**3*p3[1]
                    points.extend((x, y))
                if p3 == corners[0][3]:
                    points.extend((width-1, height-radius))
                elif p3 == corners[1][3]:
                    points.extend((radius, height-1))
                elif p3 == corners[2][3]:
                    points.extend((1, radius))
            canvas.create_polygon(points, smooth=False,
                                  fill=self.palette["surface"], outline=self.palette["border"],
                                  width=1, tags="card-shape")
            canvas.tag_lower("card-shape")

        canvas.bind("<Configure>", redraw)
        return outer, content

    # 职责说明：创建主题按钮，并按样式选择自绘或 ttk 控件。
    def create_button(self, parent, text="", command=None, style="Quiet.TButton", width=None):
        """Create a proportional-radius button matching its parent surface."""
        parent_style = parent.cget("style") if isinstance(parent, ttk.Widget) else "TFrame"
        background = ttk.Style(parent).lookup(parent_style or "TFrame", "background")
        return _CanvasButton(parent, self.palette, text=text, command=command,
                             style=style, width=width, background=background or self.palette["window"])

    # 职责说明：创建工具栏图标按钮。
    def create_icon_button(self, parent, glyph, command=None, tooltip=None):
        """Create a compact Windows-style toolbar button with a centered line glyph."""
        parent_style = parent.cget("style") if isinstance(parent, ttk.Widget) else "TFrame"
        background = ttk.Style(parent).lookup(parent_style or "TFrame", "background")
        return _CanvasButton(
            parent, self.palette, text=glyph, command=command,
            width=None, background=background or self.palette["window"],
            icon_only=True, tooltip=tooltip,
        )

    # 职责说明：创建主题滚动条并连接目标控件。
    def create_scrollbar(self, parent, orient, command):
        """Create a theme-owned scrollbar widget compatible with Treeview yscrollcommand."""
        if orient != "vertical":
            raise ValueError("Minimal theme currently provides a vertical scrollbar.")
        return _CanvasScrollbar(parent, command, self.palette)

    # 职责说明：设置文件列表的行高、选中态和交替行外观。
    def configure_tree(self, tree) -> None:
        tree.tag_configure("even", background=self.palette["surface"])
        tree.tag_configure("odd", background=self.palette["row_alt"])

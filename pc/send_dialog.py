from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
import winreg
from pathlib import Path
from tkinter import messagebox
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import config

LIGHT = {
    "bg": "#F3F5F8",
    "card": "#FFFFFF",
    "text": "#1F2329",
    "muted": "#6B7280",
    "border": "#E5E7EB",
    "accent": "#12B8A6",
    "accent_hover": "#0FA396",
    "accent_active": "#0C8E84",
    "green": "#22C55E",
    "danger": "#EF4444",
    "thumb": "#EEF2F7",
    "faint": "#9CA3AF",
    "doc": "#FFFFFF",
    "doc_edge": "#D7DCE3",
    "doc_fold": "#E8EDF3",
}
DARK = {
    "bg": "#0F1115",
    "card": "#171A21",
    "text": "#E8EBF2",
    "muted": "#8B93A5",
    "border": "#2A2F3A",
    "accent": "#14B8A6",
    "accent_hover": "#0FA396",
    "accent_active": "#0C8E84",
    "green": "#2BD4A4",
    "danger": "#FF6B6B",
    "thumb": "#1D212A",
    "faint": "#6B7280",
    "doc": "#1D212A",
    "doc_edge": "#2A2F3A",
    "doc_fold": "#242A35",
}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}

SCALE = 1.0


def px(value: int | float) -> int:
    return int(round(value * SCALE))


def enable_dpi_awareness() -> None:
    """Make Tk render at the monitor's real DPI instead of being bitmap-scaled."""
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def system_is_dark() -> bool:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except (OSError, ValueError, TypeError):
        return False


def api_base(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def fetch_state(port: int) -> dict:
    with urlopen(api_base(port) + "/api/state", timeout=3) as response:
        return json.load(response)


def ensure_server() -> tuple[int | None, dict | None]:
    port = config.load().port
    for attempt in range(10):
        try:
            return port, fetch_state(port)
        except Exception:
            if attempt == 0:
                run_vbs = Path(__file__).resolve().with_name("run.vbs")
                if run_vbs.exists():
                    subprocess.Popen(["wscript.exe", str(run_vbs)])
            time.sleep(1)
    return None, None


def format_size(size: int | float) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


class RoundedButton(tk.Canvas):
    """A small canvas-drawn pill button with hover and pressed states."""

    def __init__(
        self,
        parent,
        text: str,
        command,
        *,
        bg: str,
        fill: str,
        hover: str,
        active: str,
        fg: str = "#FFFFFF",
        font=("Microsoft YaHei UI", 9, "bold"),
        width: int = 72,
        height: int = 32,
        radius: int = 9,
    ):
        super().__init__(
            parent, width=px(width), height=px(height), bg=bg,
            highlightthickness=0, cursor="hand2",
        )
        self._text = text
        self._command = command
        self._fill = fill
        self._hover = hover
        self._active = active
        self._fg = fg
        self._font = font
        self._radius = px(radius)
        self._inside = False
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._draw(self._fill)

    def _round_rect(self, x1, y1, x2, y2, radius, **kwargs):
        points = [
            x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
            x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
            x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
        ]
        return self.create_polygon(points, smooth=True, **kwargs)

    def _draw(self, color: str) -> None:
        self.delete("all")
        width = int(self["width"])
        height = int(self["height"])
        self._round_rect(
            1, 1, width - 1, height - 1, self._radius,
            fill=color, outline=color,
        )
        self.create_text(
            width / 2, height / 2, text=self._text,
            fill=self._fg, font=self._font,
        )

    def _on_enter(self, _event) -> None:
        self._inside = True
        self._draw(self._hover)

    def _on_leave(self, _event) -> None:
        self._inside = False
        self._draw(self._fill)

    def _on_press(self, _event) -> None:
        self._draw(self._active)

    def _on_release(self, _event) -> None:
        inside = self._inside
        self._draw(self._hover if inside else self._fill)
        if inside and self._command:
            self._command()


class SendDialog:
    def __init__(self, root: tk.Tk, port: int, state: dict, paths: list[Path]):
        global SCALE
        self.root = root
        self.port = port
        self.paths = paths
        self.devices: list[dict] = []
        self.device_key: tuple | None = None
        self.status_labels: dict[str, tk.Label] = {}
        self.busy: set[str] = set()
        self.polling = False
        self.thumb_ref = None
        self.dark = system_is_dark()
        self.c = DARK if self.dark else LIGHT

        dpi = root.winfo_fpixels("1i")
        root.tk.call("tk", "scaling", dpi / 72.0)
        SCALE = max(1.0, dpi / 96.0)

        root.overrideredirect(True)
        root.configure(bg=self.c["bg"])
        root.attributes("-topmost", True)
        root.geometry(f"{px(620)}x{px(640)}")
        self._build()
        self._apply_state(state)
        self._center()
        self._apply_window_region()
        self._poll()
        self._watch_theme()

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        c = self.c
        header = tk.Frame(self.root, bg=c["card"], height=px(62))
        header.pack(fill="x")
        header.pack_propagate(False)
        title = tk.Label(
            header, text="通过LanLink发送", bg=c["card"], fg=c["text"],
            font=("Microsoft YaHei UI", 14, "bold"),
        )
        title.pack(side="left", padx=px(20))
        close = tk.Label(
            header, text="✕", bg=c["card"], fg=c["muted"],
            font=("Segoe UI", 14), cursor="hand2",
        )
        close.pack(side="right", padx=px(18))
        close.bind("<Button-1>", lambda _event: self.root.destroy())
        close.bind("<Enter>", lambda _event: close.configure(fg=c["danger"]))
        close.bind("<Leave>", lambda _event: close.configure(fg=c["muted"]))
        for widget in (header, title):
            widget.bind("<Button-1>", self._start_move)
            widget.bind("<B1-Motion>", self._move)

        tk.Frame(self.root, bg=c["border"], height=max(1, px(1))).pack(fill="x")

        card = tk.Frame(
            self.root, bg=c["card"],
            highlightthickness=1, highlightbackground=c["border"],
        )
        card.pack(fill="x", padx=px(18), pady=(px(14), px(6)))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=px(16), pady=px(14))

        thumb = tk.Canvas(
            inner, width=px(116), height=px(116), bg=c["thumb"],
            highlightthickness=0,
        )
        thumb.pack(side="left")
        self._draw_thumb(thumb)

        texts = tk.Frame(inner, bg=c["card"])
        texts.pack(side="left", fill="both", expand=True, padx=(px(16), 0))
        if len(self.paths) == 1:
            name_text = self.paths[0].name
        else:
            name_text = f"{len(self.paths)} 个文件"
        tk.Label(
            texts, text=name_text, bg=c["card"], fg=c["text"],
            font=("Microsoft YaHei UI", 12, "bold"),
            anchor="w", justify="left", wraplength=px(390),
        ).pack(fill="x", pady=(px(18), 0))
        total = 0
        for path in self.paths:
            try:
                total += path.stat().st_size
            except OSError:
                pass
        detail = format_size(total)
        if len(self.paths) > 1:
            detail += " · " + "、".join(path.name for path in self.paths[:2])
            if len(self.paths) > 2:
                detail += " 等"
        tk.Label(
            texts, text=detail, bg=c["card"], fg=c["muted"],
            font=("Microsoft YaHei UI", 9),
            anchor="w", justify="left", wraplength=px(390),
        ).pack(fill="x", pady=(px(6), 0))
        tk.Label(
            texts, text="文件只在本机局域网传输", bg=c["card"], fg=c["faint"],
            font=("Microsoft YaHei UI", 8), anchor="w",
        ).pack(fill="x", pady=(px(14), 0))

        dev_head = tk.Frame(self.root, bg=c["bg"])
        dev_head.pack(fill="x", padx=px(20), pady=(px(8), px(4)))
        tk.Label(
            dev_head, text="选择设备", bg=c["bg"], fg=c["muted"],
            font=("Microsoft YaHei UI", 9),
        ).pack(side="left")
        self.all_button = RoundedButton(
            dev_head, text="发送到全部",
            command=lambda: self._send("all", "全部设备"),
            bg=c["bg"], fill=c["accent"], hover=c["accent_hover"],
            active=c["accent_active"], width=88, height=28, radius=14,
        )

        self.device_container = tk.Frame(self.root, bg=c["bg"])
        self.device_container.pack(
            fill="both", expand=True, padx=px(18), pady=(0, px(8))
        )

        footer = tk.Frame(self.root, bg=c["card"], height=px(44))
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        self.footer = tk.Label(
            footer, text="窗口不会自动关闭，可重复发送",
            bg=c["card"], fg=c["muted"],
            font=("Microsoft YaHei UI", 9), anchor="w",
        )
        self.footer.pack(side="left", padx=px(18))

    def _draw_thumb(self, canvas: tk.Canvas) -> None:
        c = self.c
        first = self.paths[0]
        if first.suffix.lower() in IMAGE_EXT:
            try:
                from PIL import Image, ImageTk

                image = Image.open(first)
                image.thumbnail((px(108), px(108)), Image.LANCZOS)
                self.thumb_ref = ImageTk.PhotoImage(image)
                canvas.create_image(px(58), px(58), image=self.thumb_ref)
                return
            except Exception:
                pass
        canvas.create_rectangle(
            px(30), px(16), px(86), px(102),
            fill=c["doc"], outline=c["doc_edge"],
        )
        canvas.create_polygon(
            px(68), px(16), px(86), px(34), px(68), px(34),
            fill=c["doc_fold"], outline=c["doc_edge"],
        )
        canvas.create_text(
            px(58), px(68), text=(first.suffix[1:].upper() or "FILE")[:5],
            fill=c["muted"], font=("Segoe UI", 10, "bold"),
        )

    def _apply_state(self, state: dict) -> None:
        if not self.root.winfo_exists():
            return
        devices = state.get("devices") or []
        self.devices = devices
        key = tuple(
            (device.get("id"), device.get("name"), device.get("platform"))
            for device in devices
        )
        if key != self.device_key:
            self.device_key = key
            self._render_devices(devices)
        if len(devices) > 1:
            self.all_button.pack(side="right")
        else:
            self.all_button.pack_forget()

    def _render_devices(self, devices: list[dict]) -> None:
        c = self.c
        for child in self.device_container.winfo_children():
            child.destroy()
        self.status_labels.clear()
        if not devices:
            hint = tk.Frame(
                self.device_container, bg=c["card"],
                highlightthickness=1, highlightbackground=c["border"],
            )
            hint.pack(fill="x")
            tk.Label(
                hint, text="没有已连接的手机/平板", bg=c["card"], fg=c["text"],
                font=("Microsoft YaHei UI", 11, "bold"),
            ).pack(pady=(px(16), px(2)))
            tk.Label(
                hint, text="在手机上打开 LanLink 连接后，这里会自动出现",
                bg=c["card"], fg=c["muted"], font=("Microsoft YaHei UI", 9),
            ).pack(pady=(0, px(6)))
            link = tk.Label(
                hint, text="打开电脑面板", bg=c["card"], fg=c["accent"],
                font=("Microsoft YaHei UI", 9), cursor="hand2",
            )
            link.pack(pady=(0, px(14)))
            link.bind(
                "<Button-1>",
                lambda _event: webbrowser.open(f"http://127.0.0.1:{self.port}/"),
            )
            return
        for device in devices:
            self._device_row(device)

    def _device_row(self, device: dict) -> None:
        c = self.c
        dev_id = str(device.get("id") or "")
        name = str(device.get("name") or "设备")
        is_tablet = "平板" in name or "pad" in name.lower()
        row = tk.Frame(
            self.device_container, bg=c["card"],
            highlightthickness=1, highlightbackground=c["border"], cursor="hand2",
        )
        row.pack(fill="x", pady=px(5))
        inner = tk.Frame(row, bg=c["card"], cursor="hand2")
        inner.pack(fill="x", padx=px(14), pady=px(9))

        icon = tk.Canvas(
            inner, width=px(48), height=px(48), bg=c["card"],
            highlightthickness=0, cursor="hand2",
        )
        icon.pack(side="left")
        color = c["accent"] if is_tablet else c["green"]
        icon.create_oval(px(2), px(2), px(46), px(46), fill=color, outline="")
        if is_tablet:
            icon.create_rectangle(
                px(14), px(16), px(34), px(32), outline="white", width=px(2)
            )
        else:
            icon.create_rectangle(
                px(18), px(11), px(30), px(37), outline="white", width=px(2)
            )
            icon.create_line(
                px(23), px(32), px(25), px(32), fill="white", width=px(2)
            )

        texts = tk.Frame(inner, bg=c["card"], cursor="hand2")
        texts.pack(side="left", fill="x", expand=True, padx=(px(12), px(8)))
        tk.Label(
            texts, text=name, bg=c["card"], fg=c["text"],
            font=("Microsoft YaHei UI", 11, "bold"), anchor="w",
        ).pack(fill="x")
        status = tk.Label(
            texts, text="点击发送", bg=c["card"], fg=c["muted"],
            font=("Microsoft YaHei UI", 9), anchor="w",
        )
        status.pack(fill="x", pady=(px(3), 0))
        self.status_labels[dev_id] = status

        send = RoundedButton(
            inner, text="发送",
            command=lambda did=dev_id, dn=name: self._send(did, dn),
            bg=c["card"], fill=c["accent"], hover=c["accent_hover"],
            active=c["accent_active"], width=64, height=30, radius=9,
        )
        send.pack(side="right")

        for widget in (row, inner, icon, texts, status):
            widget.bind(
                "<Button-1>",
                lambda _event, did=dev_id, dn=name: self._send(did, dn),
            )

    # --------------------------------------------------------------- actions
    def _send(self, device_id: str, name: str) -> None:
        if device_id in self.busy:
            return
        self.busy.add(device_id)
        status = self.status_labels.get(device_id)
        if status:
            status.configure(text="发送中…", fg=self.c["muted"])
        self.footer.configure(text=f"正在发送到 {name}…", fg=self.c["muted"])

        def worker() -> None:
            body = json.dumps({
                "paths": [str(path) for path in self.paths],
                "device_id": device_id,
            }).encode("utf-8")
            request = Request(
                api_base(self.port) + "/api/send-paths",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urlopen(request, timeout=20) as response:
                    result = json.load(response)
                count = result.get("count", 0)
                self.root.after(
                    0, lambda: self._done(device_id, True, f"已发送 {count} 个文件")
                )
            except HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")
                self.root.after(
                    0, lambda: self._done(device_id, False, detail[:80])
                )
            except URLError as exc:
                self.root.after(
                    0, lambda: self._done(device_id, False, str(exc.reason))
                )

        threading.Thread(target=worker, daemon=True).start()

    def _done(self, device_id: str, ok: bool, message: str) -> None:
        self.busy.discard(device_id)
        status = self.status_labels.get(device_id)
        if status:
            status.configure(
                text=message, fg=self.c["green"] if ok else self.c["danger"]
            )
            self.root.after(2500, lambda: self._reset_status(device_id))
        self.footer.configure(
            text=message if ok else f"发送失败：{message}",
            fg=self.c["green"] if ok else self.c["danger"],
        )

    def _reset_status(self, device_id: str) -> None:
        status = self.status_labels.get(device_id)
        if status:
            status.configure(text="点击发送", fg=self.c["muted"])

    # ------------------------------------------------------------------ misc
    def _watch_theme(self) -> None:
        if not self.root.winfo_exists():
            return
        dark = system_is_dark()
        if dark != self.dark and not self.busy:
            self.dark = dark
            self._rebuild()
        self.root.after(2000, self._watch_theme)

    def _rebuild(self) -> None:
        if not self.root.winfo_exists():
            return
        geometry = self.root.geometry()
        for child in self.root.winfo_children():
            child.destroy()
        self.c = DARK if self.dark else LIGHT
        self.root.configure(bg=self.c["bg"])
        self.status_labels = {}
        self.device_key = None
        self._build()
        self._apply_state({"devices": self.devices})
        self.root.geometry(geometry)
        self._apply_window_region()

    def _poll(self) -> None:
        if not self.root.winfo_exists():
            return
        if not self.polling:
            self.polling = True
            threading.Thread(target=self._fetch, daemon=True).start()
        self.root.after(3000, self._poll)

    def _fetch(self) -> None:
        try:
            state = fetch_state(self.port)
        except Exception:
            state = None
        self.polling = False
        if state is not None and self.root.winfo_exists():
            self.root.after(0, lambda: self._apply_state(state))

    def _start_move(self, event: tk.Event) -> None:
        self._drag_x = event.x_root - self.root.winfo_x()
        self._drag_y = event.y_root - self.root.winfo_y()

    def _move(self, event: tk.Event) -> None:
        x = event.x_root - getattr(self, "_drag_x", 0)
        y = event.y_root - getattr(self, "_drag_y", 0)
        self.root.geometry(f"+{x}+{y}")

    def _center(self) -> None:
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() - width) // 2
        y = (self.root.winfo_screenheight() - height) // 2 - px(20)
        self.root.geometry(f"{width}x{height}+{x}+{max(y, px(20))}")

    def _apply_window_region(self) -> None:
        """Clip the borderless window to rounded corners."""
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            width = self.root.winfo_width()
            height = self.root.winfo_height()
            radius = px(18) * 2
            region = ctypes.windll.gdi32.CreateRoundRectRgn(
                0, 0, width + 1, height + 1, radius, radius
            )
            ctypes.windll.user32.SetWindowRgn(hwnd, region, True)
        except Exception:
            pass


def main() -> None:
    enable_dpi_awareness()
    paths = [Path(arg) for arg in sys.argv[1:] if Path(arg).is_file()]
    if not paths:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("LanLink", "没有可发送的文件。")
        return
    port, state = ensure_server()
    if port is None or state is None:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "LanLink",
            "LanLink 没有运行，自动启动也失败了。\n请先双击 pc\\run.vbs。",
        )
        return
    root = tk.Tk()
    SendDialog(root, port, state, paths)
    root.mainloop()


if __name__ == "__main__":
    main()
from __future__ import annotations

import logging
import os
import webbrowser

import pystray
from PIL import Image, ImageDraw

import config
from clipboard import set_text
from server import AppState, pairing_uri

log = logging.getLogger("lanlink.tray")


def make_icon() -> Image.Image:
    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 4, 60, 60), radius=14, fill=(20, 23, 30, 255))
    draw.rounded_rectangle((13, 13, 37, 37), radius=8, fill=(76, 141, 255, 255))
    draw.rounded_rectangle((27, 27, 51, 51), radius=8, fill=(43, 212, 164, 255))
    return image


def run_tray(state: AppState, on_exit) -> None:
    def open_panel(icon, item):
        webbrowser.open(f"http://127.0.0.1:{state.cfg.port}/")

    def copy_pairing(icon, item):
        uri = pairing_uri(state)
        if not uri:
            icon.notify("没有可用的局域网地址", "LanLink")
            return
        if state.watcher:
            state.watcher.apply_remote(uri)
        else:
            set_text(uri)
        icon.notify("配对链接已复制", "LanLink")

    def toggle_pause(icon, item):
        state.cfg.paused = not state.cfg.paused
        config.save(state.cfg)
        icon.update_menu()
        icon.notify("已暂停同步" if state.cfg.paused else "已恢复同步", "LanLink")

    def open_inbox(icon, item):
        folder = state.cfg.receive_dir
        os.makedirs(folder, exist_ok=True)
        os.startfile(folder)  # noqa: S606

    def quit_app(icon, item):
        on_exit()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("打开面板", open_panel, default=True),
        pystray.MenuItem("复制配对链接", copy_pairing),
        pystray.MenuItem(
            lambda item: "恢复同步" if state.cfg.paused else "暂停同步",
            toggle_pause,
        ),
        pystray.MenuItem("打开收件箱", open_inbox),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", quit_app),
    )

    icon = pystray.Icon(
        "LanLink",
        make_icon(),
        f"LanLink · 端口 {state.cfg.port}",
        menu,
    )
    icon.run()
from __future__ import annotations

import os

import config


def main() -> None:
    try:
        folder = config.load().receive_dir
        os.makedirs(folder, exist_ok=True)
        os.startfile(folder)  # noqa: S606 - explicit toast action
    except Exception:
        pass


if __name__ == "__main__":
    main()
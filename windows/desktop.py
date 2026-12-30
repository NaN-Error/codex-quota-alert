"""Entry point for the Windows build. Keep packaged checks independent of user data."""

import sys

from codex_quota_alert import Window, main


def self_test():
    from PySide6.QtCore import Qt
    from interface import SettingsWindow, configure_app, qr_pixmap
    from services import protect

    app = configure_app()
    sample = Window("primary", 50, 300, None)
    window = SettingsWindow(lambda: [sample], {})
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    app.processEvents()
    try:
        if window.grab().isNull() or qr_pixmap("example", "sample").isNull():
            return 1
        if protect(protect(b"example"), decrypt=True) != b"example":
            return 1
        return 0
    finally:
        window.close()


if __name__ == "__main__":
    sys.exit(self_test() if sys.argv[1:] == ["--self-test"] else main())

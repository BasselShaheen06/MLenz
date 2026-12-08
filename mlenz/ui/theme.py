"""Design tokens and light/dark palette selection for MLenz.

The colours are not defined here. They live in ``tokens.json`` next to this
module, because the web version of the viewer reads the same file at build
time. One palette, two front ends.

The canvas background is black in both themes. Medical images are read on
black — that is clinical convention, not a style choice.
"""

from __future__ import annotations

import json
from importlib.resources import files

from PySide6.QtCore import QSettings
from PySide6.QtGui import QPalette

_TOKENS: dict = json.loads(
    files("mlenz.ui").joinpath("tokens.json").read_text(encoding="utf-8")
)

#: Colour keys available to every stylesheet. Both modes have the same keys.
DARK: dict[str, str] = _TOKENS["dark"]
LIGHT: dict[str, str] = _TOKENS["light"]

#: Corner radii, in pixels.
RADIUS: dict[str, int] = _TOKENS["radius"]

#: Font sizes, in points.
FONT: dict[str, int] = _TOKENS["font"]


class ThemeManager:
    """Manages light/dark palette selection with QSettings persistence.

    One instance is shared by every module (``theme`` below). Resolving the
    starting mode is deferred to the first ``palette()`` call, because a
    module imported before ``QApplication`` exists cannot read the system
    palette.
    """

    def __init__(self) -> None:
        self.current: str | None = None

    def palette(self) -> dict[str, str]:
        self._sync()
        return DARK if self.current != "light" else LIGHT

    def toggle(self) -> None:
        self._sync()
        self.current = "dark" if self.current == "light" else "light"
        QSettings("MLenz", "MLenz").setValue("theme", self.current)

    def set_mode(self, mode: str) -> None:
        """Switch explicitly, e.g. resuming the mode last used."""
        if mode not in ("light", "dark"):
            raise ValueError(f"unknown theme mode: {mode!r}")
        self.current = mode
        QSettings("MLenz", "MLenz").setValue("theme", mode)

    def is_dark(self) -> bool:
        self._sync()
        return self.current != "light"

    def _sync(self) -> None:
        saved = QSettings("MLenz", "MLenz").value("theme", None)
        if saved in ("light", "dark"):
            self.current = saved
            return
        if self.current is not None:
            return

        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            self.current = "dark"
            return
        bg = app.palette().color(QPalette.Window)
        lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
        self.current = "dark" if lum < 128 else "light"


#: The one theme instance. Import this, do not construct another one.
theme = ThemeManager()

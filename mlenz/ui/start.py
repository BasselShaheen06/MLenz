"""The first thing a user sees: an empty viewer that invites a study in.

The splash this replaces was a five-second rainbow gradient that dismissed
itself. It told the user nothing and then took the choice away. This screen
stays until something is opened, and every control on it does the same thing
the arrow in the toolbar does.

The background is a ghosted montage of phantom slices, drawn rather than
loaded: the app ships no patient data, and a decorative image should not
become a dependency. The montage fades out under the centre column so the
type stays readable.
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from mlenz import __version__
from mlenz.ui.styles import (
    apply_ghost_button,
    apply_primary_button,
    apply_secondary_button,
    ghost_button,
    primary_button,
    secondary_button,
    tiny_label,
)
from mlenz.ui.theme import FONT, RADIUS, theme

SUPPORTED = "DICOM series  ·  NIfTI  ·  NRRD  ·  MetaImage"


class DropZone(QFrame):
    """A large, honest target: click it or drop a file on the window."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(150)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignCenter)

        self._title = QLabel("Drop a study here")
        self._title.setObjectName("dropTitle")
        self._title.setAlignment(Qt.AlignCenter)

        self._hint = QLabel("or click to browse")
        self._hint.setObjectName("dropHint")
        self._hint.setAlignment(Qt.AlignCenter)

        self._formats = QLabel(SUPPORTED)
        self._formats.setObjectName("dropFormats")
        self._formats.setAlignment(Qt.AlignCenter)

        lay.addWidget(self._title)
        lay.addWidget(self._hint)
        lay.addSpacing(6)
        lay.addWidget(self._formats)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class _RecentRow(QFrame):
    """One recent study: name on top, folder underneath, whole row clickable."""

    clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("recentRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(46)

        self._path: Path | None = None
        self._name = QLabel()
        self._name.setObjectName("recentName")
        self._where = QLabel()
        self._where.setObjectName("recentWhere")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 5, 10, 5)
        lay.setSpacing(1)
        lay.addWidget(self._name)
        lay.addWidget(self._where)

    def set_path(self, path: Path) -> None:
        self._path = path
        # Ask the widget for its resolved metrics. Building QFontMetrics from
        # a stylesheet font (which is sized in pixels) makes Qt complain about
        # a point size of -1 on some platforms.
        metrics = self._name.fontMetrics()
        self._name.setText(metrics.elidedText(path.name, Qt.ElideMiddle, 470))
        self._where.setText(
            metrics.elidedText(str(path.parent), Qt.ElideMiddle, 470)
        )
        self.setToolTip(str(path))

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._path is not None:
            self.clicked.emit(str(self._path))
        super().mouseReleaseEvent(event)

    def apply_theme(self, T: dict) -> None:
        self.setStyleSheet(f"""
            QFrame#recentRow {{
                background:transparent;
                border:1px solid transparent;
                border-radius:{RADIUS['md']}px;
            }}
            QFrame#recentRow:hover {{
                background:{T['wash']};
                border-color:{T['border']};
            }}
        """)
        self._name.setStyleSheet(
            f"color:{T['text']}; font-size:{FONT['body']}px; "
            "font-weight:500; background:transparent;"
        )
        self._where.setStyleSheet(
            f"color:{T['text_ter']}; font-size:{FONT['small']}px; "
            "background:transparent;"
        )


class StartScreen(QWidget):
    """Empty state, with painting behind it."""

    open_file = Signal()
    open_folder = Signal()
    try_sample = Signal()
    recent_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._recent_rows: list[_RecentRow] = []
        self._build()
        self.apply_theme()

    # -- construction -------------------------------------------------------

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(48, 36, 48, 22)
        outer.setSpacing(0)
        outer.addStretch(1)

        holder = QHBoxLayout()
        holder.addStretch(1)

        self._column = QWidget(self)
        self._column.setFixedWidth(460)
        col = QVBoxLayout(self._column)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        self._wordmark = QLabel("MLenz")
        self._wordmark.setObjectName("wordmark")
        self._tagline = QLabel("Open a study to begin.")
        self._tagline.setObjectName("tagline")
        col.addWidget(self._wordmark)
        col.addWidget(self._tagline)
        col.addSpacing(26)

        self._drop = DropZone(self._column)
        self._drop.clicked.connect(self.open_file.emit)
        col.addWidget(self._drop)
        col.addSpacing(16)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self._open_btn = primary_button("Open file", theme.palette(), "lg")
        self._folder_btn = secondary_button("Open folder", theme.palette(), "lg")
        self._sample_btn = ghost_button("Try the sample CT", theme.palette(), "lg")
        self._open_btn.clicked.connect(self.open_file.emit)
        self._folder_btn.clicked.connect(self.open_folder.emit)
        self._sample_btn.clicked.connect(self.try_sample.emit)
        buttons.addWidget(self._open_btn)
        buttons.addWidget(self._folder_btn)
        buttons.addSpacing(10)
        buttons.addWidget(self._sample_btn)
        buttons.addStretch(1)
        col.addLayout(buttons)

        col.addSpacing(24)
        self._recent_label = tiny_label("RECENT", theme.palette())
        col.addWidget(self._recent_label)
        col.addSpacing(4)
        for _ in range(3):
            row = _RecentRow(self._column)
            row.clicked.connect(self.recent_selected.emit)
            row.setVisible(False)
            col.addWidget(row)
            self._recent_rows.append(row)

        holder.addWidget(self._column)
        holder.addStretch(1)
        outer.addLayout(holder)
        outer.addStretch(1)

        footer = QHBoxLayout()
        self._footer = tiny_label(
            f"MLenz {__version__}  ·  MIT  ·  nothing leaves this machine",
            theme.palette(),
        )
        footer.addWidget(self._footer)
        footer.addStretch(1)
        self._hint = tiny_label(
            "Files can be dropped anywhere in this window", theme.palette()
        )
        footer.addWidget(self._hint)
        outer.addLayout(footer)

    # -- state --------------------------------------------------------------

    def set_recent(self, paths: list[Path]) -> None:
        shown = paths[: len(self._recent_rows)]
        for row in self._recent_rows:
            row.setVisible(False)
        for row, path in zip(self._recent_rows, shown):
            row.set_path(path)
            row.setVisible(True)
        self._recent_label.setVisible(bool(shown))

    # -- theme --------------------------------------------------------------

    def apply_theme(self) -> None:
        T = theme.palette()
        self._wordmark.setStyleSheet(
            f"color:{T['text']}; font-size:{FONT['hero'] - 8}px; "
            "font-weight:800; background:transparent; letter-spacing:-1px;"
        )
        self._tagline.setStyleSheet(
            f"color:{T['text_sec']}; font-size:{FONT['title'] + 1}px; "
            "background:transparent;"
        )
        self._drop.setStyleSheet(self._drop_style(T))
        self._recent_label.setStyleSheet(
            f"color:{T['text_ter']}; font-size:{FONT['micro']}px; "
            "font-weight:700; letter-spacing:1px; background:transparent;"
        )
        for row in self._recent_rows:
            row.apply_theme(T)
        self._footer.setStyleSheet(
            f"color:{T['text_ter']}; font-size:{FONT['micro']}px; "
            "background:transparent;"
        )
        self._hint.setStyleSheet(
            f"color:{T['text_ter']}; font-size:{FONT['micro']}px; "
            "background:transparent;"
        )
        apply_primary_button(self._open_btn, T)
        apply_secondary_button(self._folder_btn, T)
        apply_ghost_button(self._sample_btn, T)
        self.update()

    def _drop_style(self, T: dict) -> str:
        return f"""
            QFrame#dropZone {{
                background:transparent;
                border:1px dashed {T['border_med']};
                border-radius:{RADIUS['lg']}px;
            }}
            QFrame#dropZone:hover {{
                border-color:{T['accent']};
                background:{T['accent_wash']};
            }}
            QLabel#dropTitle {{
                color:{T['text']}; font-size:{FONT['title'] + 2}px;
                font-weight:600; background:transparent; border:none;
            }}
            QLabel#dropHint {{
                color:{T['text_sec']}; font-size:{FONT['body']}px;
                background:transparent; border:none;
            }}
            QLabel#dropFormats {{
                color:{T['text_ter']}; font-size:{FONT['small']}px;
                background:transparent; border:none;
            }}
        """

    # -- painting -----------------------------------------------------------

    def paintEvent(self, event) -> None:
        T = theme.palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(T["bg"]))
        self._paint_montage(painter, T)
        self._paint_fade(painter, T)
        self._paint_waves(painter, T)
        painter.end()

    def _paint_montage(self, painter: QPainter, T: dict) -> None:
        ghost = QColor(T["text"])
        ghost.setAlpha(58 if theme.is_dark() else 44)

        tile, gap = 148, 12
        cols = self.width() // (tile + gap) + 2
        rows = self.height() // (tile + gap) + 2

        painter.save()
        painter.setBrush(Qt.NoBrush)
        for r in range(rows):
            for c in range(cols):
                x = c * (tile + gap) - 40
                y = r * (tile + gap) - 40
                self._ghost_slice(painter, x, y, tile, r, c, ghost)
        painter.restore()

    def _ghost_slice(
        self,
        painter: QPainter,
        x: float,
        y: float,
        size: float,
        row: int,
        col: int,
        colour: QColor,
    ) -> None:
        """One fake axial slice: skull rim, brain, ventricles, a lesion."""
        frame = QPen(colour, 1.0)
        painter.setPen(frame)
        painter.drawRoundedRect(x, y, size, size, 6, 6)

        # Varying the ellipse per tile makes the wall read as a stack of
        # slices rather than a repeated wallpaper pattern.
        k = 0.62 + 0.30 * math.sin((row * 5 + col * 3) % 11 / 11.0 * math.pi)
        cx, cy = x + size / 2.0, y + size / 2.0
        a, b = size * 0.30 * k, size * 0.38 * k

        painter.setPen(QPen(colour, 1.4))
        painter.drawEllipse(QPointF(cx, cy), a * 1.10, b * 1.08)
        painter.drawEllipse(QPointF(cx, cy), a, b)

        painter.setPen(QPen(colour, 1.0))
        painter.drawEllipse(
            QPointF(cx - a * 0.24, cy - b * 0.10), a * 0.15, b * 0.11
        )
        painter.drawEllipse(
            QPointF(cx + a * 0.24, cy - b * 0.10), a * 0.15, b * 0.11
        )
        if (row + col) % 3 == 0:
            painter.drawEllipse(
                QPointF(cx + a * 0.32, cy + b * 0.28), a * 0.09, a * 0.09
            )

    def _paint_fade(self, painter: QPainter, T: dict) -> None:
        """Keep the centre column quiet so the type never fights the wall."""
        centre = QPointF(self.width() * 0.5, self.height() * 0.47)
        radius = max(self.width(), self.height()) * 0.62
        gradient = QRadialGradient(centre, radius)

        def stop(at: float, alpha: int) -> None:
            colour = QColor(T["bg"])
            colour.setAlpha(alpha)
            gradient.setColorAt(at, colour)

        stop(0.00, 255)
        stop(0.48, 255)
        stop(0.72, 214)
        stop(1.00, 40)
        painter.fillRect(self.rect(), gradient)

    def _paint_waves(self, painter: QPainter, T: dict) -> None:
        colour = QColor(T["accent"])
        colour.setAlpha(52 if theme.is_dark() else 34)
        pen = QPen(colour, 1.0)
        painter.setPen(pen)

        base = self.height() - 185
        for amplitude, offset, phase in (
            (16.0, 0.0, 0.0),
            (10.0, 28.0, 1.4),
            (22.0, 62.0, 2.9),
        ):
            path = QPainterPath()
            path.moveTo(0.0, base + offset)
            step = 6
            for px in range(step, self.width() + step, step):
                py = base + offset + amplitude * math.sin(
                    px / 220.0 + phase
                )
                path.lineTo(float(px), py)
            painter.drawPath(path)

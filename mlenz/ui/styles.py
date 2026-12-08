"""Widget styles built from the design tokens.

Every stylesheet in the application is produced here, from the same palette
dictionary, so a widget cannot be styled at build time and forgotten when the
theme changes. The rule is: a widget is created with one of the factories
below, and ``apply_*`` is what a theme switch calls.

Four button variants carry the semantics of the product:

* **primary** — the one action that moves the user forward (open a file)
* **secondary** — every other action
* **ghost** — navigation and mode switches (tour, theme, icon buttons)
* **danger** — destructive, red outline only until pressed

Checked state is always visible: a toggle that looks identical on and off is
a bug, not a style choice.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QPushButton,
    QSlider,
)

from mlenz.ui.theme import FONT, RADIUS

# Button heights, in pixels.
_HEIGHT = {"sm": 24, "md": 32, "lg": 40}


# ---------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------


def _button(text: str, T: dict, height: int) -> QPushButton:
    button = QPushButton(text)
    button.setFixedHeight(height)
    button.setCursor(Qt.PointingHandCursor)
    return button


def primary_button(text: str, T: dict, height: str = "md") -> QPushButton:
    """Filled button for the main action on a screen."""
    button = _button(text, T, _HEIGHT[height])
    apply_primary_button(button, T)
    return button


def apply_primary_button(button: QPushButton, T: dict) -> None:
    button.setStyleSheet(f"""
        QPushButton {{
            background:{T['accent']}; color:{T['on_accent']};
            border:1px solid {T['accent']};
            border-radius:{RADIUS['md']}px;
            font-size:{FONT['body']}px; font-weight:600;
            padding:0 14px;
        }}
        QPushButton:hover  {{
            background:{T['accent_h']}; border-color:{T['accent_h']};
        }}
        QPushButton:pressed {{
            background:{T['accent_p']}; border-color:{T['accent_p']};
        }}
        QPushButton:focus  {{ border:2px solid {T['focus']}; }}
        QPushButton:disabled {{
            background:{T['border']}; border-color:{T['border']};
            color:{T['text_ter']};
        }}
    """)


def secondary_button(text: str, T: dict, height: str = "md") -> QPushButton:
    """Outlined button for everything that is not the primary action."""
    button = _button(text, T, _HEIGHT[height])
    apply_secondary_button(button, T)
    return button


def apply_secondary_button(button: QPushButton, T: dict) -> None:
    button.setStyleSheet(f"""
        QPushButton {{
            background:transparent; color:{T['text']};
            border:1px solid {T['border_med']};
            border-radius:{RADIUS['md']}px;
            font-size:{FONT['body']}px; font-weight:500;
            padding:0 12px;
        }}
        QPushButton:hover {{
            border-color:{T['accent']}; color:{T['accent']};
            background:{T['accent_wash']};
        }}
        QPushButton:pressed {{ background:{T['wash']}; }}
        QPushButton:checked {{
            background:{T['accent_l']}; color:{T['accent']};
            border-color:{T['accent']};
        }}
        QPushButton:checked:hover {{ background:{T['accent_wash']}; }}
        QPushButton:focus  {{ border:2px solid {T['focus']}; }}
        QPushButton:disabled {{
            color:{T['text_ter']}; border-color:{T['border']};
            background:transparent;
        }}
    """)


def ghost_button(text: str, T: dict, height: str = "md") -> QPushButton:
    """Borderless button for modes and navigation."""
    button = _button(text, T, _HEIGHT[height])
    apply_ghost_button(button, T)
    return button


def apply_ghost_button(button: QPushButton, T: dict) -> None:
    button.setStyleSheet(f"""
        QPushButton {{
            background:transparent; color:{T['text_sec']};
            border:1px solid transparent;
            border-radius:{RADIUS['sm']}px;
            font-size:{FONT['body']}px; font-weight:500;
            padding:0 10px;
        }}
        QPushButton:hover {{ background:{T['wash']}; color:{T['text']}; }}
        QPushButton:pressed {{ background:{T['ghost']}; }}
        QPushButton:checked {{
            background:{T['accent_l']}; color:{T['accent']};
            border-color:{T['accent_wash']};
        }}
        QPushButton:focus {{ border:1px solid {T['focus']}; }}
        QPushButton:disabled {{ color:{T['text_ter']}; }}
    """)


def danger_button(text: str, T: dict, height: str = "md") -> QPushButton:
    """Destructive action: red outline until it is actually pressed."""
    button = _button(text, T, _HEIGHT[height])
    apply_danger_button(button, T)
    return button


def apply_danger_button(button: QPushButton, T: dict) -> None:
    button.setStyleSheet(f"""
        QPushButton {{
            background:transparent; color:{T['danger']};
            border:1px solid {T['danger']};
            border-radius:{RADIUS['md']}px;
            font-size:{FONT['body']}px; font-weight:600;
            padding:0 12px;
        }}
        QPushButton:hover {{ background:{T['danger_wash']}; }}
        QPushButton:pressed {{
            background:{T['danger']}; color:{T['on_danger']};
        }}
        QPushButton:focus {{ border:2px solid {T['focus']}; }}
        QPushButton:disabled {{
            color:{T['text_ter']}; border-color:{T['border']};
            background:transparent;
        }}
    """)


def small_button(text: str, T: dict) -> QPushButton:
    """Compact button used inside a viewport control strip."""
    button = _button(text, T, _HEIGHT["sm"])
    button.setStyleSheet(small_button_style(T))
    return button


def small_button_style(T: dict) -> str:
    """Compact button for a viewport strip.

    It keeps a hairline border at rest. A borderless text button is quieter,
    but a first-time user cannot tell it from a label — and these buttons are
    the only way to annotate, clear, or save a view.
    """
    return f"""
        QPushButton {{
            background:transparent; color:{T['text_sec']};
            border:1px solid {T['border']};
            border-radius:{RADIUS['sm']}px;
            font-size:{FONT['small']}px; font-weight:500;
            padding:1px 7px;
        }}
        QPushButton:hover {{
            color:{T['accent']}; background:{T['accent_wash']};
            border-color:{T['accent']};
        }}
        QPushButton:pressed {{ background:{T['ghost']}; }}
        QPushButton:checked {{
            background:{T['accent_l']}; color:{T['accent']};
            border-color:{T['accent']};
        }}
        QPushButton:focus {{ border:1px solid {T['focus']}; }}
        QPushButton:disabled {{
            color:{T['text_ter']}; border-color:{T['border']};
        }}
    """


def apply_small_button(button: QPushButton, T: dict) -> None:
    button.setStyleSheet(small_button_style(T))


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


def combo(items: list[str], T: dict, font_size: int = 0) -> QComboBox:
    box = QComboBox()
    box.addItems(items)
    box.setCursor(Qt.PointingHandCursor)
    box.setFixedHeight(_HEIGHT["md"] if font_size == 0 else _HEIGHT["sm"])
    apply_combo(box, T, font_size)
    return box


def apply_combo(box: QComboBox, T: dict, font_size: int = 0) -> None:
    box.setStyleSheet(combo_style(T, font_size))


def combo_style(T: dict, font_size: int = 0) -> str:
    size = font_size or FONT["body"]
    height = _HEIGHT["md"] if font_size == 0 else _HEIGHT["sm"]
    return f"""
        QComboBox {{
            background:{T['surface']}; color:{T['text']};
            border:1px solid {T['border_med']};
            border-radius:{RADIUS['sm']}px;
            padding:0 8px; font-size:{size}px;
            min-height:{height - 2}px;
        }}
        QComboBox:hover {{ border-color:{T['accent']}; }}
        QComboBox:focus {{ border-color:{T['accent']}; }}
        QComboBox:disabled {{ color:{T['text_ter']}; border-color:{T['border']}; }}
        QComboBox QAbstractItemView {{
            background:{T['surface']}; color:{T['text']};
            border:1px solid {T['border_med']};
            selection-background-color:{T['accent_l']};
            selection-color:{T['accent']};
            outline:none;
        }}
    """


def apply_checkbox(box: QCheckBox, T: dict) -> None:
    box.setCursor(Qt.PointingHandCursor)
    box.setStyleSheet(f"""
        QCheckBox {{
            color:{T['text']}; font-size:{FONT['body']}px; spacing:6px;
        }}
        QCheckBox::indicator {{
            width:15px; height:15px;
            border:1px solid {T['border_med']};
            border-radius:{RADIUS['sm'] - 1}px;
            background:{T['surface']};
        }}
        QCheckBox::indicator:hover {{ border-color:{T['accent']}; }}
        QCheckBox::indicator:checked {{
            background:{T['accent']}; border-color:{T['accent']};
        }}
        QCheckBox::indicator:checked:hover {{
            background:{T['accent_h']}; border-color:{T['accent_h']};
        }}
        QCheckBox:disabled {{ color:{T['text_ter']}; }}
    """)


def slider_style(T: dict) -> str:
    return f"""
        QSlider::groove:horizontal {{
            height:4px; background:{T['border_med']}; border-radius:2px;
        }}
        /* A window/level slider is not a progress bar: filling the track
           left-to-right implies completion, so no sub-page is styled at all
           and the groove stays uniform. */
        QSlider::handle:horizontal {{
            width:12px; height:12px; margin:-4px 0;
            background:{T['accent']};
            border:none;
            border-radius:6px;
        }}
        QSlider::handle:horizontal:hover {{ background:{T['accent_h']}; }}
        QSlider::handle:horizontal:pressed {{ background:{T['accent_p']}; }}
        /* The state must come last. ``QSlider:disabled::groove`` parses but
           makes Qt paint the groove over the whole widget instead of the
           4 px band. */
        QSlider::groove:horizontal:disabled {{ background:{T['border']}; }}
        QSlider::handle:horizontal:disabled {{ background:{T['border_med']}; }}
    """


def mini_slider(low: int, high: int, value: int, T: dict) -> QSlider:
    slider = QSlider(Qt.Horizontal)
    slider.setRange(low, high)
    slider.setValue(value)
    slider.setFixedHeight(16)
    slider.setCursor(Qt.PointingHandCursor)
    slider.setStyleSheet(slider_style(T))
    return slider


# ---------------------------------------------------------------------------
# Text and separators
# ---------------------------------------------------------------------------


def tiny_label(text: str, T: dict) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"color:{T['text_ter']}; font-size:{FONT['micro']}px; "
        "background:transparent;"
    )
    return label


def bar_label(text: str, T: dict, accent: bool = False) -> QLabel:
    """Title of a viewport or panel: small, spaced, quiet."""
    label = QLabel(text.upper())
    colour = T["accent"] if accent else T["text_sec"]
    label.setStyleSheet(
        f"color:{colour}; font-size:{FONT['small']}px; font-weight:700; "
        "letter-spacing:0.6px; background:transparent;"
    )
    return label


def vertical_separator(T: dict) -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.VLine)
    line.setFixedWidth(1)
    line.setStyleSheet(f"background:{T['border']}; border:none;")
    return line

"""Tests for the design tokens.

The tokens file is shared with the web build, so these tests guard the file
itself as much as the loader: both modes must expose the same keys, the
canvas must stay black, and the old teal palette must not creep back in.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings

from mlenz.ui.theme import DARK, FONT, LIGHT, RADIUS, theme

REQUIRED = (
    "bg",
    "surface",
    "panel",
    "card_bg",
    "border",
    "border_med",
    "text",
    "text_sec",
    "text_ter",
    "accent",
    "accent_h",
    "accent_l",
    "on_accent",
    "danger",
    "highlight",
    "annot",
    "crosshair",
    "canvas_bg",
)


def test_both_modes_expose_the_same_keys():
    assert DARK.keys() == LIGHT.keys()


def test_required_colours_are_present():
    for palette in (DARK, LIGHT):
        for key in REQUIRED:
            assert key in palette, key


def test_canvas_is_black_in_both_modes():
    assert DARK["canvas_bg"] == "#000000"
    assert LIGHT["canvas_bg"] == "#000000"


def test_theme_switch_returns_the_expected_palette():
    # set_mode persists to QSettings, which is real user state: put it back.
    settings = QSettings("MLenz", "MLenz")
    saved = settings.value("theme", None)
    original = theme.current
    try:
        theme.set_mode("light")
        assert theme.palette() is LIGHT
        assert not theme.is_dark()

        theme.set_mode("dark")
        assert theme.palette() is DARK
        assert theme.is_dark()
    finally:
        theme.current = original
        if saved is None:
            settings.remove("theme")
        else:
            settings.setValue("theme", saved)


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError):
        theme.set_mode("solarized")


def test_old_teal_palette_did_not_come_back():
    retired = {"#D8EBEA", "#00695C", "#4DB6AC", "#0A1515"}
    used = set(DARK.values()) | set(LIGHT.values())
    assert not (retired & used)


def test_radii_and_type_are_positive():
    assert all(value > 0 for value in RADIUS.values())
    assert all(value > 0 for value in FONT.values())

"""Der Silbenzähler - daran hängt, ob „höchstens drei Silben" stimmt."""

from __future__ import annotations

import pytest
from wortlaut.text import silben


@pytest.mark.parametrize(
    ("wort", "zahl"),
    [
        ("Hund", 1),
        ("Tee", 1),
        ("vielleicht", 2),
        ("Garten", 2),
        ("neue", 2),
        ("Kartoffel", 3),
        ("Theater", 3),
        ("Radio", 3),
        ("Familie", 3),
        ("Museum", 3),
        ("Ferien", 3),
        ("beenden", 3),  # be-enden, nicht „Beete"
        ("Beete", 2),
        ("Quelle", 2),  # `qu` ist ein Konsonant
        ("Autounfall", 4),
        ("Straßenbahnhaltestelle", 7),
        ("E-Mail", 2),
        ("EKG", 3),  # wird buchstabiert
    ],
)
def test_deutsch(wort: str, zahl: int) -> None:
    assert silben.zaehle(wort, "de") == zahl


@pytest.mark.parametrize(
    ("wort", "zahl"),
    [("make", 1), ("table", 2), ("walked", 1), ("wanted", 2), ("potato", 3), ("garden", 2)],
)
def test_englisch(wort: str, zahl: int) -> None:
    assert silben.zaehle(wort, "en") == zahl

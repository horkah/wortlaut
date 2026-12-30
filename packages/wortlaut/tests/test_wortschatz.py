"""Geläufigkeit und Wiederfinden von Wörtern."""

from __future__ import annotations

import pytest
from wortlaut.text import wortschatz

EINFACH = wortschatz.STUFEN["einfach"].schwelle


@pytest.mark.parametrize("wort", ["Garten", "kochst", "Tomaten", "Regenschirm", "Äpfel", "Straße"])
def test_einfach_laesst_alltagswoerter_zu(wort: str) -> None:
    assert wortschatz.ist_gelaeufig(wort, EINFACH, "de")


@pytest.mark.parametrize("wort", ["Paradigma", "flanieren", "Obrigkeit", "opulent"])
def test_einfach_schliesst_seltenes_aus(wort: str) -> None:
    assert not wortschatz.ist_gelaeufig(wort, EINFACH, "de")


@pytest.mark.parametrize("wort", ["Banane", "Löffeln", "Gabel", "Kirschkuchen", "riechst"])
def test_leichte_woerter_gelten_auch_in_der_engsten_stufe(wort: str) -> None:
    # Selten geschrieben, trotzdem leicht (`alltagswoerter.txt`).
    assert wortschatz.ist_gelaeufig(wort, wortschatz.STUFEN["sehr_einfach"].schwelle, "de")


def test_die_stufen_werden_enger() -> None:
    schwellen = [stufe.schwelle for stufe in wortschatz.STUFEN.values()]
    assert schwellen == sorted(schwellen)
    assert wortschatz.ist_gelaeufig("Xylophonquark", schwellen[0], "de")


@pytest.mark.parametrize(
    ("gesucht", "wort", "ja"),
    [
        ("Apfel", "Äpfel", True),
        ("kaufen", "kaufst", True),
        ("Haus", "Häusern", True),
        ("gehen", "gehört", False),
        ("Ei", "Eis", False),
        ("Ei", "Eier", True),
        ("Maus", "Mausefalle", False),
    ],
)
def test_passt_auch_gebeugt(gesucht: str, wort: str, ja: bool) -> None:
    assert wortschatz.passt(gesucht, wort, "de") is ja


def test_findet_mehrere_woerter_und_getrennte_verben() -> None:
    satz = wortschatz.woerter("Guten Tag, wir kaufen heute ein.")
    assert wortschatz.kommt_vor("Guten Tag", satz, "de") == {0, 1}
    assert wortschatz.kommt_vor("einkaufen", satz, "de") == {3, 5}
    assert not wortschatz.kommt_vor("einkaufen", wortschatz.woerter("Wir kaufen ein Brot."), "de")

"""Texte nach Vorgabe - mit einem Modell aus Pappe.

Geprüft wird, was das Programm dem Sprachmodell abnimmt: zuteilen, nachzählen,
beanstandete Sätze zurückgeben und nur Besseres übernehmen.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator

import pytest
from wortlaut.text import uebungstext
from wortlaut.text.llm import Auftrag
from wortlaut.text.uebungstext import Fertig, Nachbessern, Vorgaben

AUFTRAG = Auftrag(thema="Garten", altersspanne="Erwachsene", umfang=80)


SCHLUSS = "Haus Baum Tag Ball Stein Weg Tür Bett Tisch Schuh Buch Licht Bild Stuhl Hand Kind Bus".split()


class Modell:
    """Antwortet auf den Entwurf und aufs Nachbessern je mit einer Funktion."""

    def __init__(
        self,
        entwurf: Callable[[int, str], str],
        besser: Callable[[int, str], str] | None = None,
    ) -> None:
        self.entwurf = entwurf
        self.besser = besser
        self.fragen: list[str] = []
        self.geschrieben = 0

    def __call__(self, anweisung: str, nutzer: str, max_token: int) -> Iterator[str]:
        self.fragen.append(nutzer)
        if "Schreibe jeden neu" in nutzer:
            assert self.besser is not None, "Nachbessern war nicht erwartet"
            soll = {}
            for nummer, zeile in re.findall(r"^(\d+)\. (.+)$", nutzer, re.M):
                wort = re.search(r"enthält „(.+?)“", zeile)
                soll[int(nummer)] = wort[1] if wort else ""
            schreibe = self.besser
        else:
            von, bis = map(int, re.search(r"Sätze (\d+) bis (\d+)", nutzer).groups())
            soll = {n: "" for n in range(von, bis + 1)}
            soll |= {int(n): w for n, w in re.findall(r"^(\d+)\. (.+)$", nutzer, re.M)}
            schreibe = self.entwurf
        for n, wort in soll.items():
            # Ein Schlusswort reihum, sonst gälten gleiche Sätze als Wiederholung.
            self.geschrieben += 1
            schluss = SCHLUSS[self.geschrieben % len(SCHLUSS)]
            yield f"{n}. {schreibe(n, wort).rstrip('.')}, {schluss}.\n"


def fertig(modell: Modell, vorgaben: Vorgaben) -> Fertig:
    *_, letzter = uebungstext.schreibe(AUFTRAG, vorgaben, modell)
    assert isinstance(letzter, Fertig)
    return letzter


def test_uebungswoerter_gehen_reihum_an_die_saetze() -> None:
    assert uebungstext.teile_zu(("a", "b", "c"), 7) == [
        ("a",), ("b",), ("c",), ("a",), ("b",), ("c",), ("a",),
    ]  # fmt: skip
    # Mehr Wörter als Sätze: mehrere je Satz, damit jedes drankommt.
    assert uebungstext.teile_zu(("a", "b", "c", "d"), 2) == [("a", "b"), ("c", "d")]


def test_jeder_satz_bekommt_sein_wort() -> None:
    woerter = ("Apfel", "Leiter", "Blume")
    bericht = fertig(
        Modell(lambda n, wort: f"Wir sehen heute {wort} im Garten."), Vorgaben(uebungswoerter=woerter)
    ).bericht
    assert bericht.saetze_mit_uebungswort == bericht.saetze
    assert max(bericht.uebungswoerter.values()) - min(bericht.uebungswoerter.values()) <= 1


def test_fehlendes_wort_wird_nachgefordert() -> None:
    modell = Modell(
        lambda n, wort: "Die Sonne scheint warm.", lambda n, wort: f"Dort liegt {wort} im Gras."
    )
    bericht = fertig(modell, Vorgaben(uebungswoerter=("Apfel", "Leiter"))).bericht
    assert bericht.saetze_mit_uebungswort == bericht.saetze


def test_zu_lange_und_seltene_woerter_gehen_zurueck() -> None:
    modell = Modell(
        lambda n, _: "Die Gartenbewässerungsanlage ist opulent." if n == 2 else "Der Hund schläft.",
        lambda n, _: "Das Wasser läuft.",
    )
    ergebnis = fertig(modell, Vorgaben(wortschatz="einfach", silben_max=3))
    assert ergebnis.bericht.silben_max <= 3
    assert ergebnis.bericht.selten == ergebnis.bericht.zu_lang == []
    # Nur der beanstandete Satz geht zurück, mit Grund.
    nachfrage = modell.fragen[-1]
    assert "Gartenbewässerungsanlage" in nachfrage and "opulent" in nachfrage
    assert "Der Hund schläft" not in nachfrage


def test_schlechteres_wird_nicht_uebernommen_und_bleibt_im_bericht() -> None:
    modell = Modell(
        lambda n, _: "Die Bewässerungsanlage läuft.",
        lambda n, _: "Die Gartenbewässerungsanlage und die Bewässerungsanlage laufen.",
    )
    ergebnis = fertig(modell, Vorgaben(silben_max=4))
    assert "Garten" not in ergebnis.text
    assert ergebnis.bericht.zu_lang == ["Bewässerungsanlage"]


def test_uebungswort_darf_laenger_sein_als_erlaubt() -> None:
    ergebnis = fertig(
        Modell(lambda n, wort: f"Wir gehen zur {wort}."),
        Vorgaben(uebungswoerter=("Straßenbahnhaltestelle",), silben_max=2),
    )
    assert ergebnis.bericht.zu_lang == []


@pytest.mark.parametrize(
    ("entwurf", "besser", "ziel"),
    [
        ("Wunderbare Kartoffeln verkaufen.", "Garten Blume Wasser.", 2),
        ("Der Hund geht.", "Garten Blume Wasser.", 2),
    ],
)
def test_median_wird_angesteuert(entwurf: str, besser: str, ziel: int) -> None:
    ergebnis = fertig(
        Modell(lambda n, _: entwurf, lambda n, _: besser), Vorgaben(silben_median=ziel)
    )
    assert ergebnis.bericht.silben_median == ziel


def test_scheitert_das_nachbessern_gilt_der_entwurf() -> None:
    def bricht_ab(n: int, _: str) -> str:
        raise ValueError("weg")

    staende = list(
        uebungstext.schreibe(
            AUFTRAG,
            Vorgaben(silben_max=2),
            Modell(lambda n, _: "Die Kartoffel ist rund.", bricht_ab),
        )
    )
    assert any(isinstance(stand, Nachbessern) for stand in staende)
    assert "Kartoffel" in staende[-1].text


def test_unnummerierte_und_falsch_gezaehlte_antworten() -> None:
    assert uebungstext._zeilen("Der Hund bellt.\n\n**Die Katze** schläft", [9, 10]) == {
        9: "Der Hund bellt.",
        10: "Die Katze schläft.",
    }
    assert uebungstext._zeilen("1. Der Hund bellt.\n2) „Die Katze schläft.“", [9, 10]) == {
        9: "Der Hund bellt.",
        10: "Die Katze schläft.",
    }


def test_unmoegliche_vorgaben() -> None:
    with pytest.raises(ValueError, match="Median"):
        Vorgaben(silben_median=3, silben_max=2)
    with pytest.raises(ValueError, match="Wortschatz"):
        Vorgaben(wortschatz="gibtsnicht")
    assert Vorgaben().leer


def test_ein_anderes_uebungswort_im_satz_genuegt() -> None:
    # Vertauscht, aber gleich verteilt: kein Grund umzuschreiben.
    tausch = {"Apfel": "Leiter", "Leiter": "Apfel"}
    modell = Modell(lambda n, wort: f"Dort steht {tausch[wort]} im Gras.")
    bericht = fertig(modell, Vorgaben(uebungswoerter=("Apfel", "Leiter"))).bericht
    assert bericht.saetze_mit_uebungswort == bericht.saetze


def test_ein_wort_verdraengt_die_anderen_nicht() -> None:
    modell = Modell(
        lambda n, _: "Der Apfel ist rot.", lambda n, wort: f"Dort steht {wort} im Gras."
    )
    bericht = fertig(modell, Vorgaben(uebungswoerter=("Apfel", "Leiter", "Blume"))).bericht
    mal = bericht.uebungswoerter.values()
    assert max(mal) - min(mal) <= 2


def test_bricht_nach_dem_letzten_verlangten_satz_ab() -> None:
    gelesen = []

    def schwatzhaft(anweisung: str, nutzer: str, max_token: int) -> Iterator[str]:
        for n in range(1, 100):
            gelesen.append(n)
            yield f"{n}. Der Hund schläft.\n"

    fertig(schwatzhaft, Vorgaben(silben_max=3))
    assert max(gelesen) < 20


def test_wiederholte_saetze_gehen_zurueck() -> None:
    def eintoenig(anweisung: str, nutzer: str, max_token: int) -> Iterator[str]:
        neu = "Schreibe jeden neu" in nutzer
        for n in range(1, 9):
            satz = f"Hier steht ein {SCHLUSS[n]}" if neu else "Der Hund schläft"
            yield f"{n}. {satz}.\n"

    ergebnis = fertig(eintoenig, Vorgaben(silben_max=3))
    assert ergebnis.text.count("Der Hund schläft") < 4

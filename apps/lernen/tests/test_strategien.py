"""Die Auswertung der Trainingsgeschichte: wer vorn liegt und was als Nächstes kommt."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import pytest
from sqlalchemy.orm import Session
from wortlaut import corpus, db, laeufe, registry

from apps.lernen.backend.services import auftraege, register, strategien
from apps.lernen.backend.services.strategien import Beleg, Modell, Strategie, merkmale, minus

SMALL, MEDIUM, LARGE = (f"openai/whisper-{name}" for name in ("small", "medium", "large-v3"))


def strategie(grundmodell: str = SMALL, methode: str = "lora", **achsen: str) -> Strategie:
    return Strategie.aus({"basismodell": grundmodell, "methode": methode, **achsen})


def beleg(
    nummer: int,
    was: Strategie,
    faktor: float,
    *,
    aufnahmen: range = range(200),
    abgestuerzt: int = 0,
) -> Beleg:
    """Ein Lauf, der `faktor` mal so viele Fehler macht wie das Maß der Aufnahmen."""
    wuerfel = random.Random(nummer)
    return Beleg(
        job_id=f"job_{nummer:03d}",
        strategie=was,
        beendet="",
        dauer_s=3600.0,
        aufnahmen=len(aufnahmen),
        rauschkopie=False,
        wer={
            f"rec_{i}": (0.1 + 0.3 * random.Random(i).random())
            * faktor
            * wuerfel.uniform(0.7, 1.3)
            for i in aufnahmen
        },
        abgestuerzt=abgestuerzt,
    )


def abstand(modell: Modell, links: Strategie, rechts: Strategie) -> strategien.Schaetzung:
    return modell.schaetze(minus(merkmale(links), merkmale(rechts)))


class TestModell:
    def test_findet_den_unterschied_zweier_strategien(self) -> None:
        encoder = strategie(lora_ziele="encoder")
        modell = Modell(
            [
                beleg(1, strategie(), 1.0),
                beleg(2, strategie(), 1.0),
                beleg(3, encoder, 0.8),
                beleg(4, encoder, 0.8),
            ]
        )
        gemessen = abstand(modell, encoder, strategie())
        assert gemessen.wert == pytest.approx(math.log(0.8), abs=0.06)
        assert gemessen.oben < 0

    def test_dieselbe_option_darf_je_sprecher_anders_wirken(self) -> None:
        for faktor in (0.85, 1.18):
            encoder = strategie(lora_ziele="encoder")
            modell = Modell([beleg(1, strategie(), 1.0), beleg(2, encoder, faktor)])
            assert (abstand(modell, encoder, strategie()).wert < 0) == (faktor < 1)

    def test_ein_einzelner_lauf_ueberzeugt_weniger_als_zwei(self) -> None:
        rang = strategie(lora_rang="64")
        einer = Modell([beleg(1, strategie(), 1.0), beleg(2, rang, 0.85)])
        zwei = Modell([beleg(1, strategie(), 1.0), beleg(2, rang, 0.85), beleg(3, rang, 0.85)])
        assert abstand(zwei, rang, strategie()).fehler < abstand(einer, rang, strategie()).fehler
        # Der eine zählt nicht voll: Der Schätzwert bleibt hinter dem gemessenen zurück.
        gemessen = einer._gegen_bezug(einer.belege[1])[0] - einer._gegen_bezug(einer.belege[0])[0]
        assert gemessen < abstand(einer, rang, strategie()).wert < 0

    def test_eine_option_sagt_etwas_ueber_nie_gerechnete_strategien(self) -> None:
        modell = Modell(
            [beleg(1, strategie(), 1.0), beleg(2, strategie(lora_ziele="encoder"), 0.8)]
        )
        nie = strategie(MEDIUM, lora_ziele="encoder")
        assert abstand(modell, nie, strategie(MEDIUM)).wert < -0.05

    def test_ein_absturz_kostet(self) -> None:
        rang = strategie(lora_rang="8")
        ohne = Modell([beleg(1, strategie(), 1.0), beleg(2, rang, 1.0)])
        mit = Modell([beleg(1, strategie(), 1.0), beleg(2, rang, 1.0, abgestuerzt=2)])
        assert abstand(mit, rang, strategie()).wert > abstand(ohne, rang, strategie()).wert

    def test_ohne_gemeinsame_aufnahmen_kein_vergleich(self) -> None:
        fern = beleg(3, strategie(lora_rang="8"), 0.5, aufnahmen=range(500, 540))
        modell = Modell([beleg(1, strategie(), 1.0), beleg(2, strategie(), 1.0), fern])
        assert modell.ohne_vergleich == [fern]

    def test_weniger_aufnahmen_gehen_nicht_allein_zulasten_der_option(self) -> None:
        """Derselbe Rückstand wiegt leichter, wenn der Lauf weniger zu lernen hatte."""
        rang = strategie(lora_rang="64")
        gleich = Modell([beleg(1, strategie(), 1.0), beleg(2, rang, 1.2)])
        wenig = Modell([beleg(1, strategie(), 1.0), beleg(2, rang, 1.2, aufnahmen=range(60))])
        assert (
            0
            < abstand(wenig, rang, strategie()).wert
            < abstand(gleich, rang, strategie()).wert
        )

    def test_ohne_lauf_gilt_das_vorwissen(self) -> None:
        modell = Modell([])
        assert abstand(modell, strategie(MEDIUM), strategie()).wert == pytest.approx(-0.12)
        assert modell.wer(strategie()) is None

    def test_fehlerfreie_laeufe_stuerzen_nicht_ab(self) -> None:
        modell = Modell([beleg(1, strategie(), 0.0), beleg(2, strategie(), 0.0)])
        assert math.isfinite(modell.schaetze(merkmale(strategie())).wert)


# ── Mit Korpus, Register und Laufverzeichnissen ─────────────────────────────


@pytest.fixture
def sitzung(datenverzeichnis: Path, sprecher: str, quelle: str, sprich):
    sprich(12)
    with Session(db.verbinde(corpus.datenbank_pfad(datenverzeichnis, sprecher))) as korpus:
        yield korpus


@pytest.fixture
def rechne(datenverzeichnis: Path, sprecher: str, sitzung: Session):
    """Einen Lauf bestellen und nachstellen, was der Trainer hinterlässt."""

    def einer(was: Strategie, wer: float, *, ausgelassen=(), fehler: str = "") -> str:
        lauf = auftraege.bestelle(
            datenverzeichnis, sitzung, strategien.bestellung(was, sprecher, "de")
        )
        for nummer, zeile in enumerate(laeufe.manifestzeilen(lauf.verzeichnis)):
            laeufe.haenge_an(
                lauf.verzeichnis / laeufe.BEWERTUNG,
                {
                    "recording_id": zeile["recording_id"],
                    "faltung": zeile["faltung"],
                    "wer": wer * (1 + 0.02 * (nummer % 3)),
                },
            )
        ende = {"begonnen": "2026-12-01T10:00:00+00:00", "beendet": "2026-12-01T12:00:00+00:00"}
        if fehler:
            zustand = {"status": laeufe.GESCHEITERT, "fehler": fehler, **ende}
        else:
            version = f"20261201T1200-{lauf.job_id[-6:]}"
            registry.schreibe_stand(
                datenverzeichnis,
                {
                    "id": f"{sprecher}/{version}",
                    "sprecher_id": sprecher,
                    "job_id": lauf.job_id,
                    "endmodell": {"ausgelassen": [{"faltung": f} for f in ausgelassen]},
                    "status": "fertig",
                },
            )
            zustand = {"status": laeufe.FERTIG, "version": version, **ende}
        laeufe.schreibe_json(lauf.verzeichnis / laeufe.ZUSTAND, zustand)
        return lauf.job_id

    return einer


class TestBefund:
    def test_ohne_laeufe_steht_die_vorgabe_vorn(
        self, datenverzeichnis, sprecher: str, sitzung: Session
    ) -> None:
        befund = strategien.befund(datenverzeichnis, sitzung, sprecher)
        assert befund.laeufe == 0
        assert befund.raenge[0].strategie == strategie()
        assert befund.raenge[0].wer is None
        neue = befund.raenge[1:]
        assert len(neue) == strategien.NEUE_HOECHSTENS
        assert all(rang.laeufe == 0 and not rang.gesperrt for rang in neue)
        # Das größere Grundmodell ist der einzige belegte Hebel.
        assert neue[0].strategie == strategie(LARGE)
        # Ohne Korrekturen und ohne unbestätigte Diktate änderten diese Achsen nichts.
        assert all(rang.strategie.wahl["korrekturgewicht"] == "0.5" for rang in neue)
        assert all(rang.strategie.wahl["selbsttraining"] == "aus" for rang in neue)

    def test_gerechnete_vor_neuen_vor_deutlich_schlechteren(
        self, datenverzeichnis, sprecher: str, sitzung: Session, rechne
    ) -> None:
        beste, zweite, schlecht = (
            strategie(MEDIUM),
            strategie(MEDIUM, kontext="vokabular"),
            strategie(MEDIUM, lora_ziele="decoder"),
        )
        rechne(schlecht, 0.6)
        rechne(zweite, 0.21)
        rechne(beste, 0.20)
        rechne(beste, 0.20)
        befund = strategien.befund(datenverzeichnis, sitzung, sprecher)
        reihe = [rang.strategie for rang in befund.raenge]
        assert reihe[:2] == [beste, zweite]
        assert befund.raenge[0].laeufe == 2
        assert befund.raenge[0].abstand.wert == 0
        assert befund.raenge[0].dauer_s == 7200
        assert befund.raenge[2].laeufe == 0
        letzte = befund.raenge[reihe.index(schlecht)]
        assert letzte.deutlich_schlechter
        assert reihe.index(schlecht) > max(
            stelle
            for stelle, rang in enumerate(befund.raenge)
            if not rang.laeufe and not rang.deutlich_schlechter
        )

    def test_geloeschte_laeufe_zaehlen_weiter(
        self, datenverzeichnis, sprecher: str, sitzung: Session, rechne
    ) -> None:
        job_id = rechne(strategie(MEDIUM), 0.2)
        vorher = strategien.befund(datenverzeichnis, sitzung, sprecher)
        auftraege.loesche(datenverzeichnis, sprecher, job_id)
        nachher = strategien.befund(datenverzeichnis, sitzung, sprecher)
        assert vorher.laeufe == nachher.laeufe == 1
        assert vorher.raenge == nachher.raenge

    def test_im_register_und_im_verzeichnis_ist_ein_lauf(
        self, datenverzeichnis, sprecher: str, sitzung: Session, rechne
    ) -> None:
        register.trage_ein(datenverzeichnis, rechne(strategie(), 0.2))
        assert strategien.befund(datenverzeichnis, sitzung, sprecher).laeufe == 1

    def test_abgestuerzte_faltungen_zaehlen_nicht_in_die_wer(
        self, datenverzeichnis, sprecher: str, sitzung: Session, rechne
    ) -> None:
        rechne(strategie(), 0.2, ausgelassen=(0, 3))
        (eintrag,) = strategien.belege(datenverzeichnis, sprecher)
        assert eintrag.abgestuerzt == 2
        gesamt = len(
            list(laeufe.manifestzeilen(laeufe.lauf_verzeichnis(datenverzeichnis, eintrag.job_id)))
        )
        assert 0 < len(eintrag.wer) < gesamt

    def test_nur_absturz_als_scheitern_ist_ein_befund(
        self, datenverzeichnis, sprecher: str, sitzung: Session, rechne
    ) -> None:
        rechne(strategie(), 0.2)
        dahin = strategie(lora_ziele="decoder")
        rechne(dahin, 1.5, fehler=f"{laeufe.KEINE_FALTUNG} - jede ist ausgelassen.")
        rechne(strategie(lora_rang="8"), 0.1, fehler="CUDA out of memory")
        befund = strategien.befund(datenverzeichnis, sitzung, sprecher)
        assert befund.laeufe == 2
        rang = next(r for r in befund.raenge if r.strategie == dahin)
        assert rang.abstuerze == laeufe.FALTUNGEN
        assert rang.abstand.wert > 0.2

    def test_was_nicht_mehr_geht_steht_am_ende_und_ist_nie_die_beste(
        self, datenverzeichnis, sprecher: str, sitzung: Session, rechne, monkeypatch
    ) -> None:
        rechne(strategie(), 0.3)
        rechne(strategie(MEDIUM), 0.1)
        from apps.lernen.backend.config import einstellungen

        monkeypatch.setenv("WORTLAUT_LERNEN_GRUNDMODELLE", SMALL)
        einstellungen.cache_clear()
        befund = strategien.befund(datenverzeichnis, sitzung, sprecher)
        assert befund.raenge[0].strategie == strategie()
        assert befund.raenge[-1].strategie == strategie(MEDIUM)
        assert "Grundmodell" in befund.raenge[-1].gesperrt
        assert befund.raenge[-1].abstand.wert < 0

    def test_laeufe_mit_rauschkopie_zaehlen_fuer_ihre_optionen(
        self, datenverzeichnis, sprecher: str, sitzung: Session, rechne
    ) -> None:
        job_id = rechne(strategie(), 0.2)
        pfad = laeufe.lauf_verzeichnis(datenverzeichnis, job_id) / laeufe.AUFTRAG
        auftrag = json.loads(pfad.read_text(encoding="utf-8"))
        laeufe.schreibe_json(pfad, {**auftrag, "daten": laeufe.MIT_RAUSCHKOPIE})
        befund = strategien.befund(datenverzeichnis, sitzung, sprecher)
        assert befund.raenge[0].strategie == strategie()
        assert befund.raenge[0].laeufe == 1

    def test_wirkungen_nur_wo_verglichen_wurde(
        self, datenverzeichnis, sprecher: str, sitzung: Session, rechne
    ) -> None:
        rechne(strategie(), 0.3)
        rechne(strategie(MEDIUM), 0.2)
        befund = strategien.befund(datenverzeichnis, sitzung, sprecher)
        je_option = {(w.feld, w.wert): w for w in befund.wirkungen}
        medium = je_option["grundmodell", MEDIUM]
        assert medium.laeufe == 1 and medium.abstand is not None and medium.abstand.wert < 0
        assert je_option["grundmodell", SMALL].vorgabe
        assert je_option["lora_rang", "64"].abstand is None


def test_eine_lange_geschichte_ist_schnell_genug() -> None:
    import time

    beginn = time.monotonic()
    modell = Modell(
        [
            beleg(i, strategie(lora_rang=("32", "8", "64")[i % 3]), 1.0, aufnahmen=range(300))
            for i in range(60)
        ]
    )
    modell.schaetze(merkmale(strategie()))
    assert time.monotonic() - beginn < 5



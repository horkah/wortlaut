"""Mehrere Trainings nacheinander beauftragen: die beste Strategie und die nächstbesten.

    make batch SPEAKER=spr_… [FOLGE=5] [BESTE_MAL=2] [FOLGE_MAL=1] [GESAMT=1] [ZEIGEN=1]
                           [GRUNDMODELLE="medium large-v3"] [GLEICH_OFT=1]
    uv run python scripts/batch.py <sprecher_id> [--folge 5] [--beste-mal 2] [--folge-mal 1]
                                    [--gesamtwissen] [--zeigen]
                                    [--grundmodelle medium large-v3] [--gleich-oft]
    docker compose exec wortlaut python scripts/batch.py …          # im Betrieb

Welche Strategien das sind, sagt die Auswertung der Trainingsgeschichte dieses
Sprechers (`services/strategien.py`) - dieselbe wie in der Oberfläche. Mit
`--gesamtwissen` zählen die Läufe aller Sprecher statt nur seiner eigenen.
`--grundmodelle` lässt die übrigen aus dem Batch, mit `--gleich-oft` verteilen
sich die Folgestrategien gleichmäßig auf die Grundmodelle.
`--zeigen` beauftragt nichts. Gerechnet wird im Läufer, einer nach dem anderen.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

# Ausführbar ohne Installation: Repository-Wurzel in den Suchpfad legen.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.orm import Session
from wortlaut import corpus, db, laeufe

from apps.hoeren.backend.db.models import Sprecher
from apps.lernen.backend.config import einstellungen
from apps.lernen.backend.services import auftraege, strategien
from scripts.trainieren import grundmodell_aus


def _prozent(wert: float) -> str:
    return f"{math.expm1(wert) * 100:+.0f} %"


def zeile(rang: strategien.Rang) -> str:
    if rang.gesperrt:
        herkunft = f"nicht bestellbar: {rang.gesperrt}"
    elif rang.laeufe:
        herkunft = f"{rang.laeufe}× gerechnet"
    else:
        herkunft = "noch nie gerechnet"
    abstand = (
        f"{_prozent(rang.abstand.wert)} [{_prozent(rang.abstand.unten)}; "
        f"{_prozent(rang.abstand.oben)}]"
        if rang.abstand.fehler
        else "die beste"
    )
    wer = f"WER {rang.wer:.3f} ".replace(".", ",") if rang.wer is not None else ""
    return f"{rang.strategie.code:<24} {wer}{abstand:<28} {herkunft}"


def main() -> int:
    argumente = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    argumente.add_argument("sprecher_id")
    argumente.add_argument("--folge", type=int, default=strategien.FOLGE_ANZAHL)
    argumente.add_argument("--beste-mal", type=int, default=strategien.BESTE_MAL)
    argumente.add_argument("--folge-mal", type=int, default=strategien.FOLGE_MAL)
    argumente.add_argument(
        "--gesamtwissen", action="store_true", help="nach allen Läufen statt nur nach seinen"
    )
    argumente.add_argument(
        "--grundmodelle", nargs="+", default=[], help="nur diese, etwa medium large-v3; leer: alle"
    )
    argumente.add_argument(
        "--gleich-oft", action="store_true", help="jedes Grundmodell gleich oft in der Folge"
    )
    argumente.add_argument("--zeigen", action="store_true", help="nur zeigen, nichts beauftragen")
    wahl = argumente.parse_args()
    if not 0 <= wahl.folge <= strategien.FOLGE_HOECHSTENS:
        raise SystemExit(f"--folge: 0 bis {strategien.FOLGE_HOECHSTENS}.")
    if wahl.beste_mal > strategien.WIEDERHOLUNGEN_HOECHSTENS:
        raise SystemExit(f"--beste-mal: höchstens {strategien.WIEDERHOLUNGEN_HOECHSTENS}.")

    datenverzeichnis = einstellungen().data_dir
    pfad = corpus.datenbank_pfad(datenverzeichnis, wahl.sprecher_id)
    if not pfad.is_file():
        raise SystemExit(f"Kein Korpus für {wahl.sprecher_id} unter {datenverzeichnis}.")

    with Session(db.verbinde(pfad)) as korpus:
        sprecher = korpus.get(Sprecher, wahl.sprecher_id)
        if sprecher is None:
            raise SystemExit(f"Kein Sprecher {wahl.sprecher_id} in {pfad}.")
        try:
            befund = strategien.befund(
                datenverzeichnis,
                korpus,
                wahl.sprecher_id,
                gesamtwissen=wahl.gesamtwissen,
                grundmodelle=[grundmodell_aus(name) for name in wahl.grundmodelle],
                gleich_oft=wahl.gleich_oft,
            )
        except auftraege.Abgelehnt as ursache:
            raise SystemExit(f"Abgelehnt: {ursache}") from ursache
        woran = (
            "" if befund.aufnahmen is None else f", verglichen auf {befund.aufnahmen} Aufnahmen"
        )
        print(f"{befund.laeufe} Läufe ausgewertet{woran}.\n")
        for rang in befund.raenge:
            print(f"  {zeile(rang)}")

        beste, *uebrige = [rang.strategie for rang in befund.raenge if not rang.gesperrt]
        try:
            reihe = strategien.reihenfolge(
                beste, uebrige[: min(wahl.folge, befund.folge_hoechstens)], wahl.beste_mal, wahl.folge_mal
            )
        except ValueError as ursache:
            raise SystemExit(str(ursache)) from ursache
        print(f"\nReihenfolge ({len(reihe)}): " + " → ".join(s.code for s in reihe))
        if wahl.zeigen:
            return 0
        try:
            bestellt = auftraege.bestelle_reihe(
                datenverzeichnis,
                korpus,
                [strategien.bestellung(s, wahl.sprecher_id, sprecher.sprache) for s in reihe],
            )
        except auftraege.Abgelehnt as ursache:
            raise SystemExit(f"Abgelehnt: {ursache}") from ursache

    print("\nBeauftragt:")
    for lauf in bestellt:
        print(f"  {lauf.job_id}  {laeufe.titel(lauf.auftrag)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Welche Strategie diesem Menschen bisher am meisten gebracht hat - und was als Nächstes lohnt.

Eine **Strategie** ist alles, was sich bestellen lässt: Grundmodell, Methode und
jede Achse. Welche gut ist, hängt am Menschen; deshalb zählen hier von sich aus
nur die Läufe dieses einen Sprechers. Gelesen wird das Register
(`services/register.py`), denn es kennt auch gelöschte Läufe; was dort fehlt,
kommt aus dem Laufverzeichnis.

**Das Gesamtwissen** nimmt die Läufe aller Sprecher zusammen. Jeder Lauf wird
weiter nur mit Läufen derselben Stimme verglichen; gemeinsam ist erst, was
daraus über die Optionen folgt. Wie verschieden eine Option von Stimme zu Stimme
wirkt, geht in den Bereich ein. Heraus kommen Codes, Anzahlen und Abstände -
nie, von wem sie stammen, auch nicht, von wie vielen. Gespeichert wird nichts:
Ist ein Sprecher gelöscht, fehlt er beim nächsten Aufruf.

**Das Maß ist ein Verhältnis.** Jeder Lauf wird mit einem Bezugslauf
verglichen, auf den Aufnahmen, die beide gemessen haben:
`ln(WER des Laufs / WER des Bezugs)`. Eine schwere Aufnahme trifft beide und
fällt heraus; −0,10 heißt ein Zehntel weniger Fehler.

**Gerechnet wird ein lineares Modell mit Vorwissen** (Bayes'sche lineare
Regression). Der Wert eines Laufs ist die Summe der Wirkungen seiner Optionen,
dazu ein eigener Anteil seiner Strategie, die Datenmenge und Zufall. Das
leistet, was ein Blick auf die nackten WER nicht leistet:

* Ein einzelner Glückstreffer zählt weniger als zwei Läufe mit demselben
  Ergebnis.
* Jeder Lauf sagt etwas über jede seiner Optionen, auch für Strategien, die nie
  gerechnet wurden.
* Ein alter Lauf auf weniger Aufnahmen sieht schlechter aus; das trägt die
  Datenmenge und nicht seine Optionen.

Das Vorwissen stammt aus `docs/wirkungsbericht.md` und gibt nur die
Größenordnung vor; was ein Sprecher an Läufen hat, überstimmt es.

Bewusst nicht dabei: Wechselwirkungen zwischen Optionen (dafür ist der eigene
Anteil der Strategie da) und das Alter eines Laufs außer über die Datenmenge.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import cached_property
from pathlib import Path
from statistics import fmean, median
from typing import Any

from sqlalchemy.orm import Session
from wortlaut import laeufe, registry

from apps.lernen.backend.config import einstellungen
from apps.lernen.backend.services import aufteilung, auftraege, kernauswahl, register

GRUNDMODELL = "grundmodell"
METHODE = "methode"

# ── Das Vorwissen ───────────────────────────────────────────────────────────
#
# Alles auf der logarithmischen Skala: 0,03 sind rund drei Prozent Fehler.

# Wie weit die Wirkung einer Option vermutlich von ihrem Mittel abliegt. Groß,
# wo der Wirkungsbericht große oder je Sprecher verschiedene Wirkungen fand,
# klein, wo alles im Rauschen blieb.
SPIELRAUM = {GRUNDMODELL: 0.08, METHODE: 0.10, "lora_ziele": 0.08}
SPIELRAUM_SONST = 0.03
# Was eine Strategie über die Summe ihrer Optionen hinaus taugt.
SPIELRAUM_EIGEN = 0.03
# Je e-Faches an Aufnahmen. Ohne Richtung: Ob mehr Aufnahmen helfen, sagen die Läufe.
SPIELRAUM_DATEN = 0.15
# Wie weit eine Option bei einer Stimme von ihrer Wirkung über alle abweicht, als
# Anteil ihres Spielraums. Nur im Gesamtwissen: „Nur Encoder" half dem einen
# Sprecher des Wirkungsberichts und schadete dem anderen.
ABWEICHUNG_ANTEIL = 0.7
# Das Niveau einer Stimme - weit genug, um nichts vorzugeben.
SPIELRAUM_NIVEAU = 1.0

# Nur was dort bei beiden Sprechern oder mit großem Abstand belegt ist: ein
# Achtel weniger Fehler je Stufe des Grundmodells, ein Viertel mehr mit LoRA nur
# im Decoder.
STUFEN = ("tiny", "base", "small", "medium", "large")
JE_STUFE = -0.12
NUR_DECODER = 0.23

# Zwei gleiche Läufe liegen 2,2 % auseinander (Wirkungsbericht, Abschnitt 3);
# ein einzelner trägt davon 1/√2.
ZUFALL = 0.022 / math.sqrt(2)

# Womit eine abgestürzte Faltung zu Buche schlägt. Ihre Aufnahmen zählen nicht
# mit - das Endmodell lässt sie auch aus -, aber umsonst ist ein Absturz nicht.
# Eine Setzung, keine Messung: so viel, wie zwei Läufe gerade noch unterscheidet.
JE_ABSTURZ = 0.05

# Ab hier ist eine Strategie deutlich schlechter als die beste: Auch das günstige
# Ende ihres Bereichs liegt noch fünf Prozent darüber.
DEUTLICH = 0.05
# 95 %.
Z = 1.96

# So viele Aufnahmen müssen ein Lauf und der Bezug gemeinsam haben, als Anteil
# des Bezugs, mindestens aber eine je Faltung.
GEMEINSAM = 0.1
# Gegen den Logarithmus von null.
KLEINSTE_WER = 0.005

# Wie viele nie gerechnete Strategien höchstens vorgeschlagen werden.
NEUE_HOECHSTENS = 10


# ── Der Batch ───────────────────────────────────────────────────────────────
#
# Die Folgestrategien, umrahmt von der besten: Zwei Läufe derselben Strategie am
# Anfang und am Ende zeigen nebenbei, wie weit der Zufall allein trägt.
BESTE_MAL = 2
FOLGE_MAL = 1
FOLGE_ANZAHL = 5
WIEDERHOLUNGEN_HOECHSTENS = 10
FOLGE_HOECHSTENS = 10


def reihenfolge[T](beste: T, folge: list[T], beste_mal: int, folge_mal: int) -> list[T]:
    """Was ein Batch nacheinander rechnet.

    Jede Wiederholung der Folgestrategien ist eine Runde, und jede Runde
    beginnt mit der besten. Was von deren Wiederholungen übrig ist, steht am
    Ende. Seltener als die Folgestrategien kann die beste deshalb nicht dran
    sein.
    """
    if not (1 <= folge_mal <= beste_mal):
        raise ValueError(
            "Die beste Strategie muss mindestens so oft drankommen wie die Folgestrategien."
        )
    return [*(folge_mal * [beste, *folge]), *((beste_mal - folge_mal) * [beste])]


# ── Strategien und Läufe ────────────────────────────────────────────────────


@dataclass(frozen=True)
class Strategie:
    """Grundmodell, Methode und jede Achse in der Reihenfolge von `laeufe.ACHSEN`."""

    grundmodell: str
    methode: str
    achsen: tuple[str, ...]

    @classmethod
    def aus(cls, auftrag: dict[str, Any]) -> Strategie:
        methode = str(auftrag.get("methode") or "")
        return cls(
            grundmodell=str(auftrag.get("basismodell") or ""),
            methode=methode,
            achsen=tuple(
                # Ohne LoRA haben Ziele und Rang nichts zu sagen.
                achse.vorgabe
                if achse.feld.startswith("lora_") and methode != laeufe.LORA
                else achse.wert(auftrag)
                for achse in laeufe.ACHSEN
            ),
        )

    @property
    def wahl(self) -> dict[str, str]:
        return {
            achse.feld: wert for achse, wert in zip(laeufe.ACHSEN, self.achsen, strict=True)
        }

    @property
    def code(self) -> str:
        return laeufe.optionscode(
            {"basismodell": self.grundmodell, "methode": self.methode, **self.wahl}
        )

    def mit(self, feld: str, wert: str) -> Strategie:
        """Dieselbe Strategie mit einer anderen Option."""
        if feld == GRUNDMODELL:
            return replace(self, grundmodell=wert)
        return Strategie.aus(
            {"basismodell": self.grundmodell, "methode": self.methode, **self.wahl, feld: wert}
        )

    def optionen(self) -> dict[str, str]:
        """Feld → Wert, ohne die Achsen, die bei dieser Methode nichts bedeuten."""
        return {
            GRUNDMODELL: self.grundmodell,
            METHODE: self.methode,
            **{
                feld: wert
                for feld, wert in self.wahl.items()
                if self.methode == laeufe.LORA or not feld.startswith("lora_")
            },
        }


@dataclass
class Beleg:
    """Ein gerechneter Lauf, so weit es ihn hier braucht."""

    job_id: str
    strategie: Strategie
    beendet: str
    dauer_s: float | None
    aufnahmen: int
    rauschkopie: bool
    # Aufnahme → WER, aus der Faltung, die sie nicht kannte; ohne abgestürzte.
    wer: dict[str, float] = field(default_factory=dict)
    abgestuerzt: int = 0
    # Welche Läufe von derselben Stimme sind - eine laufende Nummer, keine Kennung.
    stimme: int = 0


def _dauer(von: Any, bis: Any) -> float | None:
    try:
        return (
            datetime.fromisoformat(str(bis)) - datetime.fromisoformat(str(von))
        ).total_seconds()
    except (TypeError, ValueError):
        return None


def _beleg(
    job_id: str,
    auftrag: dict[str, Any],
    zustand: dict[str, Any],
    stand: dict[str, Any],
    messungen: list[tuple[str, int | None, float]],
) -> Beleg | None:
    """`None`, wenn der Lauf über seine Strategie nichts aussagt."""
    status = str(zustand.get("status") or "")
    alle_dahin = status == laeufe.GESCHEITERT and laeufe.KEINE_FALTUNG in str(
        zustand.get("fehler") or ""
    )
    if status != laeufe.FERTIG and not alle_dahin:
        return None
    befund = stand.get("endmodell") or {}
    dahin = (
        set(range(laeufe.FALTUNGEN))
        if alle_dahin
        else {int(eintrag["faltung"]) for eintrag in befund.get("ausgelassen") or []}
    )
    wer = {
        aufnahme: wert for aufnahme, faltung, wert in messungen if aufnahme and faltung not in dahin
    }
    if not wer and not alle_dahin:
        return None
    return Beleg(
        job_id=job_id,
        strategie=Strategie.aus(auftrag),
        beendet=str(zustand.get("beendet") or auftrag.get("erstellt") or ""),
        dauer_s=_dauer(zustand.get("begonnen"), zustand.get("beendet")),
        aufnahmen=int(auftrag.get("aufnahmen") or len(wer)),
        rauschkopie=laeufe.mit_rauschkopie(auftrag),
        wer=wer,
        abgestuerzt=len(dahin),
    )


def belege(
    datenverzeichnis: Path,
    sprecher_id: str,
    stimme: int = 0,
    vorhandene: list[laeufe.Lauf] | None = None,
) -> list[Beleg]:
    """Alle aussagekräftigen Läufe dieses Sprechers, älteste zuerst.

    `vorhandene` sind seine Laufverzeichnisse, wenn der Aufrufer sie schon hat.
    """
    if vorhandene is None:
        vorhandene = laeufe.alle_laeufe(datenverzeichnis, sprecher_id)
    gefunden: dict[str, Beleg | None] = {}
    if register.pfad(datenverzeichnis, sprecher_id).is_file():
        with register.oeffne(datenverzeichnis, sprecher_id) as buch:
            messungen: dict[str, list[tuple[str, int | None, float]]] = {}
            for job_id, aufnahme, faltung, wer in buch.execute(
                "SELECT job_id, recording_id, faltung, wer FROM messungen"
                " WHERE herkunft = ? AND wer IS NOT NULL",
                (register.FALTUNG,),
            ):
                messungen.setdefault(job_id, []).append((aufnahme, faltung, float(wer)))
            for job_id, auftrag, zustand, stand in buch.execute(
                "SELECT job_id, auftrag, zustand, stand FROM laeufe"
            ):
                zustand = json.loads(zustand or "{}")
                # Eingetragen, bevor er zu Ende war: dann gilt sein Verzeichnis.
                if zustand.get("status") in (laeufe.FERTIG, laeufe.GESCHEITERT):
                    gefunden[job_id] = _beleg(
                        job_id,
                        json.loads(auftrag),
                        zustand,
                        json.loads(stand or "{}"),
                        messungen.get(job_id, []),
                    )
    for lauf in vorhandene:
        if lauf.job_id not in gefunden:
            gefunden[lauf.job_id] = _beleg(
                lauf.job_id,
                lauf.auftrag,
                lauf.zustand,
                registry.stand_zu_lauf(datenverzeichnis, sprecher_id, lauf.job_id) or {},
                [
                    (str(zeile.get("recording_id") or ""), zeile.get("faltung"), float(zeile["wer"]))
                    for zeile in laeufe.bewertungszeilen(lauf.verzeichnis)
                    if zeile.get("wer") is not None
                ],
            )
    return sorted(
        (replace(b, stimme=stimme) for b in gefunden.values() if b is not None),
        key=lambda b: b.job_id,
    )


def alle_belege(datenverzeichnis: Path) -> list[Beleg]:
    """Die aussagekräftigen Läufe aller Sprecher, jede Stimme mit ihrer Nummer."""
    je_sprecher: dict[str, list[laeufe.Lauf]] = {
        sprecher_id: [] for sprecher_id in register.sprecher(datenverzeichnis)
    }
    for lauf in laeufe.alle_laeufe(datenverzeichnis):
        if lauf.sprecher_id:
            je_sprecher.setdefault(lauf.sprecher_id, []).append(lauf)
    return [
        beleg
        for stimme, (sprecher_id, vorhandene) in enumerate(sorted(je_sprecher.items()))
        for beleg in belege(datenverzeichnis, sprecher_id, stimme, vorhandene)
    ]


# ── Das Modell ──────────────────────────────────────────────────────────────

# Merkmal → Anteil. Eine gesuchte Größe - der Wert einer Strategie, der Abstand
# zweier - ist immer eine Summe von Merkmalen.
Merkmale = dict[str, float]

NIVEAU = "niveau"
DATEN = "daten"
RAUSCHKOPIE = "rauschkopie"
EIGEN = "eigen"
# `abweichung=<stimme>/<merkmal>`: was dieses Merkmal bei einer Stimme anders ist.
ABWEICHUNG = "abweichung"


def _spielraum(merkmal: str) -> float:
    feld, _, wert = merkmal.partition("=")
    if feld == ABWEICHUNG:
        return ABWEICHUNG_ANTEIL * _spielraum(wert.partition("/")[2])
    fest = {
        NIVEAU: SPIELRAUM_NIVEAU,
        DATEN: SPIELRAUM_DATEN,
        EIGEN: SPIELRAUM_EIGEN,
        **SPIELRAUM,
    }
    return fest.get(feld, SPIELRAUM_SONST)


def _vermutet(merkmal: str) -> float:
    """Die Wirkung, bevor ein Lauf etwas gesagt hat."""
    feld, _, wert = merkmal.partition("=")
    if feld == GRUNDMODELL:
        stamm = laeufe.kurzname(wert).partition("-")[0].partition(".")[0]
        return JE_STUFE * STUFEN.index(stamm) if stamm in STUFEN else 0.0
    return NUR_DECODER if merkmal == f"lora_ziele={laeufe.ZIELE_DECODER}" else 0.0


def merkmale(strategie: Strategie) -> Merkmale:
    return {
        **{f"{feld}={wert}": 1.0 for feld, wert in strategie.optionen().items()},
        f"{EIGEN}={strategie.code}": 1.0,
    }


def minus(links: Merkmale, rechts: Merkmale) -> Merkmale:
    ergebnis = {name: links.get(name, 0.0) - rechts.get(name, 0.0) for name in {*links, *rechts}}
    return {name: wert for name, wert in ergebnis.items() if wert}


def _gemeinsam(links: Merkmale, rechts: Merkmale) -> float:
    """Die Kovarianz zweier Größen nach dem Vorwissen."""
    return sum(
        anteil * rechts[name] * _spielraum(name) ** 2
        for name, anteil in links.items()
        if name in rechts
    )


def _mittel(merkmal: Merkmale) -> float:
    return sum(anteil * _vermutet(name) for name, anteil in merkmal.items())


def _cholesky(matrix: list[list[float]]) -> list[list[float]]:
    faktor: list[list[float]] = []
    for i, zeile in enumerate(matrix):
        neu: list[float] = []
        for j in range(i + 1):
            rest = zeile[j] - sum(
                a * b for a, b in zip(neu, faktor[j] if j < i else neu, strict=False)
            )
            neu.append(math.sqrt(rest) if i == j else rest / faktor[j][j])
        faktor.append(neu)
    return faktor


def _vorwaerts(faktor: list[list[float]], rechts: list[float]) -> list[float]:
    loesung: list[float] = []
    for zeile, wert in zip(faktor, rechts, strict=True):
        loesung.append(
            (wert - sum(a * b for a, b in zip(zeile, loesung, strict=False))) / zeile[-1]
        )
    return loesung


@dataclass(frozen=True)
class Schaetzung:
    """Ein Wert auf der logarithmischen Skala und wie sicher er ist."""

    wert: float
    fehler: float

    @property
    def unten(self) -> float:
        return self.wert - Z * self.fehler

    @property
    def oben(self) -> float:
        return self.wert + Z * self.fehler


class Modell:
    """Aus den Läufen gelernt; beantwortet jede Frage, die sich als Merkmale stellen lässt."""

    def __init__(self, alle: list[Beleg]) -> None:
        je_stimme: dict[int, list[Beleg]] = {}
        for beleg in alle:
            je_stimme.setdefault(beleg.stimme, []).append(beleg)
        # Je Stimme ein eigener Bezug: Verglichen wird nur, was dieselben Aufnahmen hörte.
        self.bezuege = {
            stimme: bezug
            for stimme, gruppe in je_stimme.items()
            if (bezug := self._waehle_bezug(gruppe)) is not None
        }
        self.belege: list[Beleg] = []
        self.ohne_vergleich: list[Beleg] = []
        werte: list[float] = []
        einfluss: list[dict[str, float]] = []
        for beleg in alle:
            gemessen = self._gegen_bezug(beleg)
            if gemessen is None:
                self.ohne_vergleich.append(beleg)
                continue
            self.belege.append(beleg)
            werte.append(gemessen[0] + JE_ABSTURZ * beleg.abgestuerzt)
            einfluss.append(gemessen[1])

        self._merkmale = [self._merkmale_von(beleg) for beleg in self.belege]
        matrix = [
            [
                _gemeinsam(self._merkmale[i], self._merkmale[j])
                # Was die Wahl der Aufnahmen ausmacht: Zwei Läufe, die an
                # denselben Aufnahmen scheitern, irren gemeinsam.
                + (
                    _skalar(einfluss[i], einfluss[j])
                    if self.belege[i].stimme == self.belege[j].stimme
                    else 0.0
                )
                + (ZUFALL**2 if i == j else 0.0)
                for j in range(i + 1)
            ]
            for i in range(len(self.belege))
        ]
        self._faktor = _cholesky(matrix)
        self._rest = _vorwaerts(
            self._faktor,
            [wert - _mittel(m) for wert, m in zip(werte, self._merkmale, strict=True)],
        )

    @staticmethod
    def _waehle_bezug(alle: list[Beleg]) -> Beleg | None:
        """Der Lauf, der mit allen zusammen die meisten Aufnahmen teilt; bei gleich vielen der jüngste."""
        messend = [beleg for beleg in alle if beleg.wer]
        return max(
            messend,
            key=lambda beleg: (
                sum(len(beleg.wer.keys() & anderer.wer.keys()) for anderer in messend),
                beleg.job_id,
            ),
            default=None,
        )

    def _gegen_bezug(self, beleg: Beleg) -> tuple[float, dict[str, float]] | None:
        """Das logarithmische Verhältnis zum Bezug und der Einfluss jeder Aufnahme darauf.

        Der Einfluss ist die lineare Näherung (Delta-Methode): Seine Skalarprodukte
        sind die Varianzen und Kovarianzen, die das Ziehen der Aufnahmen erzeugt.
        """
        bezug = self.bezuege.get(beleg.stimme)
        if bezug is None:
            return None
        if not beleg.wer:
            # Jede Faltung abgestürzt: Dafür steht der Aufschlag.
            return 0.0, {}
        gemeinsam = beleg.wer.keys() & bezug.wer.keys()
        if len(gemeinsam) < max(laeufe.FALTUNGEN, GEMEINSAM * len(bezug.wer)):
            return None
        hier = fmean(beleg.wer[kennung] for kennung in gemeinsam)
        dort = fmean(bezug.wer[kennung] for kennung in gemeinsam)
        nenner_hier, nenner_dort = max(hier, KLEINSTE_WER), max(dort, KLEINSTE_WER)
        return math.log(nenner_hier / nenner_dort), {
            kennung: (
                (beleg.wer[kennung] - hier) / nenner_hier
                - (bezug.wer[kennung] - dort) / nenner_dort
            )
            / len(gemeinsam)
            for kennung in gemeinsam
        }

    def _merkmale_von(self, beleg: Beleg) -> Merkmale:
        gemeinsam = merkmale(beleg.strategie)
        if beleg.rauschkopie:
            gemeinsam[RAUSCHKOPIE] = 1.0
        aufnahmen = self.bezuege[beleg.stimme].aufnahmen
        eigene = {f"{NIVEAU}={beleg.stimme}": 1.0}
        # Bei einer einzigen Stimme gibt es nichts, wovon sie abwiche.
        if len(self.bezuege) > 1:
            eigene |= {f"{ABWEICHUNG}={beleg.stimme}/{name}": 1.0 for name in gemeinsam}
        return {
            **gemeinsam,
            **eigene,
            DATEN: math.log(max(beleg.aufnahmen, 1) / max(aufnahmen, 1)),
        }

    def schaetze(self, gesucht: Merkmale) -> Schaetzung:
        """Mittel und Fehler dieser Größe, nach Vorwissen und allen Läufen."""
        verwandt = _vorwaerts(
            self._faktor, [_gemeinsam(gesucht, merkmal) for merkmal in self._merkmale]
        )
        varianz = _gemeinsam(gesucht, gesucht) - sum(wert * wert for wert in verwandt)
        return Schaetzung(
            wert=_mittel(gesucht)
            + sum(a * b for a, b in zip(verwandt, self._rest, strict=True)),
            fehler=math.sqrt(max(varianz, 0.0)),
        )

    def wer(self, strategie: Strategie, stimme: int = 0) -> float | None:
        """Die erwartete WER dieser Stimme, auf den Aufnahmen ihres Bezugs."""
        bezug = self.bezuege.get(stimme)
        if bezug is None:
            return None
        gesucht = {**merkmale(strategie), f"{NIVEAU}={stimme}": 1.0}
        return fmean(bezug.wer.values()) * math.exp(self.schaetze(gesucht).wert)


def _skalar(links: dict[str, float], rechts: dict[str, float]) -> float:
    if len(links) > len(rechts):
        links, rechts = rechts, links
    return sum(wert * rechts[name] for name, wert in links.items() if name in rechts)


# ── Der Befund ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Rang:
    """Eine Strategie in der Reihenfolge, in der sie für einen Batch drankäme."""

    strategie: Strategie
    laeufe: int
    # Wie viele Faltungen in ihren Läufen abstürzten.
    abstuerze: int
    # Gegen die beste; bei der besten selbst null.
    abstand: Schaetzung
    # `None` ohne Lauf und im Gesamtwissen: Eine WER gehört immer zu einer Stimme.
    wer: float | None
    # Median ihrer Läufe, umgerechnet auf die heutigen Aufnahmen dieses
    # Sprechers; `None` ohne Lauf mit Zeiten.
    dauer_s: float | None
    # Warum sie sich nicht bestellen lässt - leer, wenn doch.
    gesperrt: str = ""

    @property
    def deutlich_schlechter(self) -> bool:
        return self.abstand.unten > DEUTLICH


@dataclass(frozen=True)
class Wirkung:
    """Was eine Option gegenüber ihrer Vorgabe ausmacht."""

    feld: str
    wert: str
    # Auf wie vielen Läufen sie gewählt war.
    laeufe: int
    vorgabe: bool
    # `None`, solange kein Lauf mit ihr einem ohne sie gegenübersteht.
    abstand: Schaetzung | None


@dataclass(frozen=True)
class Befund:
    # Die beste zuerst, dann die übrigen in der Reihenfolge, in der sie in
    # einem Batch folgen; am Ende, was sich nicht bestellen lässt.
    raenge: list[Rang]
    # Wie viele davon ein Batch höchstens als Folge nimmt. Sollen die
    # Grundmodelle gleich oft drankommen, endet sie, wo einem der Stoff ausgeht.
    folge_hoechstens: int
    wirkungen: list[Wirkung]
    # Wie viele Läufe eingingen und wie viele keinen Vergleich zuließen.
    laeufe: int
    ohne_vergleich: int
    # Auf wie vielen Aufnahmen verglichen wurde; `None` im Gesamtwissen.
    aufnahmen: int | None
    gesamtwissen: bool = False


def _vorgabe() -> Strategie:
    return Strategie.aus(
        {"basismodell": einstellungen().lernen_basismodell, "methode": laeufe.LORA}
    )


class _Sperre:
    """Ob sich eine Strategie heute bestellen ließe - dieselbe Prüfung wie beim Bestellen."""

    def __init__(self, datenverzeichnis: Path, korpus: Session, sprecher_id: str) -> None:
        self._ort = (datenverzeichnis, korpus, sprecher_id)

    @cached_property
    def proben(self) -> list[aufteilung.Probe]:
        return aufteilung.proben(self._ort[1])

    @cached_property
    def _kern(self) -> str:
        try:
            kernauswahl.waehle(*self._ort, self.proben)
        except kernauswahl.KeinKern as ursache:
            return str(ursache)
        return ""

    def __call__(self, strategie: Strategie) -> str:
        try:
            auftraege.pruefe_wahl(bestellung(strategie, self._ort[2], ""))
        except auftraege.Abgelehnt as ursache:
            return str(ursache)
        return self._kern if strategie.wahl["auswahl"] == laeufe.AUSWAHL_KERN else ""

    @cached_property
    def wirkungslos(self) -> set[str]:
        """Die Achsen, an denen dieser Korpus nichts ändert: kein Text, den sie träfe."""
        datenverzeichnis, korpus, sprecher_id = self._ort
        felder = set()
        if not any(auftraege.quelle_von(korpus, probe) == "korrektur" for probe in self.proben):
            felder.add("korrekturgewicht")
        if not auftraege.unbeschriftete_diktate(datenverzeichnis, sprecher_id):
            felder.add("selbsttraining")
        return felder


def bestellung(strategie: Strategie, sprecher_id: str, sprache: str) -> auftraege.Bestellung:
    return auftraege.Bestellung(
        sprecher_id=sprecher_id,
        sprache=sprache,
        methode=strategie.methode,
        grundmodell=strategie.grundmodell,
        achsen=strategie.wahl,
    )


def _optionen(grundmodelle: list[str]) -> dict[str, tuple[str, ...]]:
    """Feld → alle Werte, die Vorgabe zuerst."""
    return {
        GRUNDMODELL: tuple(grundmodelle),
        METHODE: (laeufe.LORA, laeufe.VOLL),
        **{achse.feld: achse.werte for achse in laeufe.ACHSEN},
    }


class _Reihung:
    """Ordnet die Strategien eines Modells, alle oder nur die einiger Grundmodelle."""

    def __init__(self, modell: Modell, sperre: _Sperre) -> None:
        self.modell = modell
        self.sperre = sperre
        self.je_strategie: dict[Strategie, list[Beleg]] = {}
        for beleg in modell.belege:
            self.je_strategie.setdefault(beleg.strategie, []).append(beleg)
        self.gesperrt = {strategie: sperre(strategie) for strategie in self.je_strategie}
        self.gerechnet = sorted(self.je_strategie, key=self.wert)
        self.bestellbar = [s for s in self.gerechnet if not self.gesperrt[s]]

    def wert(self, strategie: Strategie) -> tuple[float, str]:
        return self.modell.schaetze(merkmale(strategie)).wert, strategie.code

    def abstand(self, strategie: Strategie, beste: Strategie) -> Schaetzung:
        return self.modell.schaetze(minus(merkmale(strategie), merkmale(beste)))

    def beste(self, grundmodelle: list[str]) -> Strategie:
        """Die beste gerechnete auf diesen Grundmodellen.

        Ist auf keinem gerechnet, die Optionen der besten überhaupt - wo sie
        nicht gehen oder es keine gibt, die Vorgabe.
        """
        for strategie in self.bestellbar:
            if strategie.grundmodell in grundmodelle:
                return strategie
        if not self.bestellbar:
            return _vorgabe().mit(GRUNDMODELL, grundmodelle[0])
        uebertragen = [self.bestellbar[0].mit(GRUNDMODELL, g) for g in grundmodelle]
        return min(
            (s for s in uebertragen if not self.sperre(s)),
            key=self.wert,
            default=_vorgabe().mit(GRUNDMODELL, grundmodelle[0]),
        )

    def folge(self, beste: Strategie, grundmodelle: list[str]) -> list[Strategie]:
        """Was auf die beste folgt: erst Bewährtes, dann Neues, dann, was schon deutlich verloren hat."""
        bewaehrt = [s for s in self.bestellbar if s != beste and s.grundmodell in grundmodelle]
        # Stabil sortiert: In beiden Hälften bleibt Bewährtes vor Neuem.
        return sorted(
            [*bewaehrt, *self._neue(beste, grundmodelle)],
            key=lambda s: self.abstand(s, beste).unten > DEUTLICH,
        )

    def gleich_oft(self, grundmodelle: list[str]) -> tuple[Strategie, list[Strategie]]:
        """Die beste und eine Folge, in der jedes Grundmodell gleich oft vorkommt.

        Jedes Grundmodell hat seine eigene Reihenfolge, gemessen an seiner
        eigenen besten, und sie kommen reihum dran. Wo immer man die Folge
        abschneidet, unterscheiden sich die Anzahlen deshalb um höchstens eins.
        Das Grundmodell der besten macht den Schluss jeder Runde: Es ist mit ihr
        schon vertreten.
        """
        je_grundmodell = {g: self.beste([g]) for g in grundmodelle}
        erste = [s for s in je_grundmodell.values() if not self.sperre(s)]
        if not erste:
            return self.beste(grundmodelle), []
        if self.bestellbar:
            erste.sort(key=lambda s: (s not in self.je_strategie, self.wert(s)))
        beste, *andere = erste
        runden = zip(
            *([s, *self.folge(s, [s.grundmodell])] for s in andere),
            self.folge(beste, [beste.grundmodell]),
            strict=False,
        )
        return beste, [strategie for runde in runden for strategie in runde]

    def _neue(self, beste: Strategie, grundmodelle: list[str]) -> list[Strategie]:
        """Nie gerechnete Strategien, die sich von der besten in einer Option unterscheiden.

        Reihum je Achse eine, damit ein Batch nicht viermal dieselbe Frage stellt.
        Zuerst, was nach dem günstigen Ende seines Bereichs am weitesten führen
        könnte: Bei gleicher Erwartung lohnt der Lauf, über den man am wenigsten weiß.
        """
        je_achse: dict[str, list[tuple[float, str, Strategie]]] = {}
        ohne = self.sperre.wirkungslos
        for feld, werte in _optionen(grundmodelle).items():
            if feld in ohne:
                continue
            for wert in werte:
                neu = beste.mit(feld, wert)
                if neu == beste or neu in self.je_strategie or self.sperre(neu):
                    continue
                je_achse.setdefault(feld, []).append(
                    (self.abstand(neu, beste).unten, neu.code, neu)
                )
        for liste in je_achse.values():
            liste.sort(key=lambda eintrag: eintrag[:2])
        runden = [
            (runde, *eintrag)
            for liste in je_achse.values()
            for runde, eintrag in enumerate(liste)
        ]
        return [neu for *_, neu in sorted(runden, key=lambda e: e[:3])][:NEUE_HOECHSTENS]


def _gewaehlte(grundmodelle: Iterable[str]) -> list[str]:
    """Die gewählten Grundmodelle in der Reihenfolge der Konfiguration; ohne Wahl alle."""
    vorhanden = einstellungen().grundmodelle()
    gewaehlt = set(grundmodelle)
    if fremd := gewaehlt - set(vorhanden):
        raise auftraege.Abgelehnt(
            400,
            f"Unbekanntes Grundmodell: {', '.join(sorted(fremd))}. Zur Wahl: {', '.join(vorhanden)}.",
        )
    return [g for g in vorhanden if g in gewaehlt] or vorhanden


def befund(
    datenverzeichnis: Path,
    korpus: Session,
    sprecher_id: str,
    gesamtwissen: bool = False,
    grundmodelle: Iterable[str] = (),
    gleich_oft: bool = False,
) -> Befund:
    """Die Auswertung für diesen Sprecher, aus seinen Läufen oder aus allen.

    Ohne Läufe steht vorn, womit „lernen" von selbst anfinge, und dahinter,
    was sich um eine Option davon unterscheidet. Was sich bestellen lässt,
    richtet sich immer nach diesem Sprecher.

    `grundmodelle` schränkt die Rangfolge ein, nicht das Wissen dahinter: Auch
    Läufe mit den übrigen sagen etwas über die Optionen. Mit `gleich_oft`
    wechseln sich die Grundmodelle in der Folge ab.
    """
    gewaehlt = _gewaehlte(grundmodelle)
    modell = Modell(
        alle_belege(datenverzeichnis) if gesamtwissen else belege(datenverzeichnis, sprecher_id)
    )
    sperre = _Sperre(datenverzeichnis, korpus, sprecher_id)
    reihung = _Reihung(modell, sperre)
    if gleich_oft:
        beste, folge = reihung.gleich_oft(gewaehlt)
    else:
        beste = reihung.beste(gewaehlt)
        folge = reihung.folge(beste, gewaehlt)
    # Nicht mehr im Batch, aber gerechnet; am Ende, was sich nicht bestellen lässt.
    # Ohne Einschränkung auch, was auf einem Grundmodell lief, das es nicht mehr gibt.
    weitere = sorted(
        (
            s
            for s in reihung.gerechnet
            if s != beste
            and s not in folge
            and (s.grundmodell in gewaehlt or not grundmodelle)
        ),
        key=lambda s: bool(reihung.gesperrt[s]),
    )

    def rang(strategie: Strategie) -> Rang:
        eigene = reihung.je_strategie.get(strategie, [])
        zeiten = [
            b.dauer_s * len(sperre.proben) / b.aufnahmen
            for b in eigene
            if b.dauer_s and b.aufnahmen and sperre.proben
        ]
        return Rang(
            strategie=strategie,
            laeufe=len(eigene),
            abstuerze=sum(b.abgestuerzt for b in eigene),
            abstand=reihung.abstand(strategie, beste),
            wer=None if gesamtwissen else modell.wer(strategie),
            dauer_s=median(zeiten) if zeiten else None,
            gesperrt=reihung.gesperrt.get(strategie, ""),
        )

    return Befund(
        raenge=[rang(s) for s in (beste, *folge, *weitere)],
        folge_hoechstens=min(FOLGE_HOECHSTENS, len(folge)),
        wirkungen=_wirkungen(modell),
        laeufe=len(modell.belege),
        ohne_vergleich=len(modell.ohne_vergleich),
        aufnahmen=None
        if gesamtwissen
        else sum(len(bezug.wer) for bezug in modell.bezuege.values()),
        gesamtwissen=gesamtwissen,
    )


def _wirkungen(modell: Modell) -> list[Wirkung]:
    """Jede Option gegen die Vorgabe ihrer Achse."""
    gewaehlt = [beleg.strategie.optionen() for beleg in modell.belege]
    ergebnis = []
    for feld, werte in _optionen(einstellungen().grundmodelle()).items():
        vorgabe = werte[0]
        je_wert = [optionen[feld] for optionen in gewaehlt if feld in optionen]
        for wert in werte:
            anzahl = je_wert.count(wert)
            verglichen = wert != vorgabe and 0 < anzahl < len(je_wert)
            ergebnis.append(
                Wirkung(
                    feld=feld,
                    wert=wert,
                    laeufe=anzahl,
                    vorgabe=wert == vorgabe,
                    abstand=modell.schaetze({f"{feld}={wert}": 1.0, f"{feld}={vorgabe}": -1.0})
                    if verglichen
                    else None,
                )
            )
    return ergebnis

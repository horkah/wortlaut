"""Die Auswertung der Trainingsgeschichte und der Batch, der auf ihr aufbaut.

* `GET  /lernen/api/strategien`  die Rangfolge und die Wirkung jeder Option;
                                 `?gesamtwissen=true` aus den Läufen aller
                                 Sprecher - mit Trainerschlüssel,
                                 `?grundmodelle=…` (auch mehrfach) nur auf
                                 diesen, `?gleich_oft=true` reihum.
* `POST /lernen/api/batch`       mehrere Läufe nacheinander - mit Trainerschlüssel.

Der Batch nennt seine Strategien selbst, statt sie hier noch einmal wählen zu
lassen: Gerechnet wird, was beim Bestellen dastand, auch wenn inzwischen ein
Lauf fertig wurde und die Rangfolge verschob.
"""

from __future__ import annotations

import math
from typing import Annotated, Self

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from wortlaut import schluessel

from ..config import einstellungen
from ..deps import Korpus, Sprache, SprecherId
from ..services import auftraege, strategien
from .laeufe import Achsenfelder, Bestellung, LaufAntwort, als_antwort, pruefe_trainerschluessel

router = APIRouter(prefix="/lernen/api", tags=["Strategien"])


class AbstandAntwort(BaseModel):
    """Ein relativer Abstand der WER samt 95-%-Bereich: `-0.1` heißt ein Zehntel weniger Fehler."""

    wert: float
    unten: float
    oben: float

    @classmethod
    def aus(cls, schaetzung: strategien.Schaetzung) -> Self:
        return cls(
            **{
                feld: round(math.expm1(getattr(schaetzung, feld)), 4)
                for feld in ("wert", "unten", "oben")
            }
        )


class StrategieAntwort(Achsenfelder):
    """Eine Strategie, so benannt, wie sie sich bestellen lässt (`Bestellung`)."""

    code: str
    methode: str
    grundmodell: str
    # Wie oft gerechnet; null bei einem Vorschlag.
    laeufe: int
    abstuerze: int
    # Gegen die beste.
    abstand: AbstandAntwort
    deutlich_schlechter: bool
    # Die erwartete WER auf den verglichenen Aufnahmen; `null` ohne Lauf und im Gesamtwissen.
    wer: float | None
    dauer_s: float | None
    # Warum sie sich nicht bestellen lässt; leer, wenn doch.
    gesperrt: str


class WirkungAntwort(BaseModel):
    feld: str
    wert: str
    laeufe: int
    vorgabe: bool
    # `null`, solange kein Lauf mit ihr einem ohne sie gegenübersteht.
    abstand: AbstandAntwort | None


class BatchVorgabe(BaseModel):
    """Womit das Formular beginnt und wie weit es reicht."""

    beste_mal: int = strategien.BESTE_MAL
    folge_mal: int = strategien.FOLGE_MAL
    folge_anzahl: int = strategien.FOLGE_ANZAHL
    wiederholungen_hoechstens: int = strategien.WIEDERHOLUNGEN_HOECHSTENS
    folge_hoechstens: int


class BefundAntwort(BaseModel):
    # Die beste zuerst, dann die übrigen in der Reihenfolge eines Batches.
    strategien: list[StrategieAntwort]
    wirkungen: list[WirkungAntwort]
    laeufe: int
    ohne_vergleich: int
    # `null` im Gesamtwissen.
    aufnahmen: int | None
    gesamtwissen: bool
    vorgabe: BatchVorgabe


def _gesamtwissen(
    gesamtwissen: bool = False,
    vorgelegt: Annotated[str | None, Header(alias=schluessel.TRAINER.kopf)] = None,
) -> bool:
    """Ob alle Läufe zählen sollen. Das sieht nur, wer den Trainerschlüssel hat."""
    if gesamtwissen:
        pruefe_trainerschluessel(vorgelegt)
    return gesamtwissen


@router.get("/strategien", response_model=BefundAntwort)
def befund(
    korpus: Korpus,
    sprecher: SprecherId,
    gesamtwissen: Annotated[bool, Depends(_gesamtwissen)],
    grundmodelle: Annotated[list[str] | None, Query()] = None,
    gleich_oft: bool = False,
) -> BefundAntwort:
    """Was die Läufe dieses Sprechers über die Optionen sagen - oder die aller.

    Aus dem Gesamtwissen gehen nur Codes, Anzahlen und Abstände hinaus, kein
    Hinweis darauf, von wem sie stammen.
    """
    try:
        ergebnis = strategien.befund(
            einstellungen().data_dir,
            korpus,
            sprecher,
            gesamtwissen=gesamtwissen,
            grundmodelle=grundmodelle or (),
            gleich_oft=gleich_oft,
        )
    except auftraege.Abgelehnt as ursache:
        raise HTTPException(status_code=ursache.status, detail=str(ursache)) from ursache
    return BefundAntwort(
        strategien=[
            StrategieAntwort(
                code=rang.strategie.code,
                methode=rang.strategie.methode,
                grundmodell=rang.strategie.grundmodell,
                **rang.strategie.wahl,
                laeufe=rang.laeufe,
                abstuerze=rang.abstuerze,
                abstand=AbstandAntwort.aus(rang.abstand),
                deutlich_schlechter=rang.deutlich_schlechter,
                wer=None if rang.wer is None else round(rang.wer, 4),
                dauer_s=rang.dauer_s,
                gesperrt=rang.gesperrt,
            )
            for rang in ergebnis.raenge
        ],
        wirkungen=[
            WirkungAntwort(
                feld=wirkung.feld,
                wert=wirkung.wert,
                laeufe=wirkung.laeufe,
                vorgabe=wirkung.vorgabe,
                abstand=AbstandAntwort.aus(wirkung.abstand) if wirkung.abstand else None,
            )
            for wirkung in ergebnis.wirkungen
        ],
        laeufe=ergebnis.laeufe,
        ohne_vergleich=ergebnis.ohne_vergleich,
        aufnahmen=ergebnis.aufnahmen,
        gesamtwissen=ergebnis.gesamtwissen,
        vorgabe=BatchVorgabe(folge_hoechstens=ergebnis.folge_hoechstens),
    )


class BatchBestellung(BaseModel):
    beste: Bestellung
    folge: list[Bestellung] = Field(default=[], max_length=strategien.FOLGE_HOECHSTENS)
    beste_mal: int = Field(
        default=strategien.BESTE_MAL, ge=1, le=strategien.WIEDERHOLUNGEN_HOECHSTENS
    )
    folge_mal: int = Field(
        default=strategien.FOLGE_MAL, ge=1, le=strategien.WIEDERHOLUNGEN_HOECHSTENS
    )

    @model_validator(mode="after")
    def _beste_mindestens_so_oft(self) -> Self:
        strategien.reihenfolge(None, [], self.beste_mal, self.folge_mal)
        return self


@router.post(
    "/batch",
    response_model=list[LaufAntwort],
    status_code=201,
    dependencies=[Depends(pruefe_trainerschluessel)],
)
def beauftrage(
    batch: BatchBestellung, korpus: Korpus, sprecher: SprecherId, sprache: Sprache
) -> list[LaufAntwort]:
    """Alle Läufe eines Batches beauftragen - oder keinen, wenn einer nicht geht."""
    reihe = strategien.reihenfolge(batch.beste, batch.folge, batch.beste_mal, batch.folge_mal)
    try:
        bestellt = auftraege.bestelle_reihe(
            einstellungen().data_dir,
            korpus,
            [bestellung.fuer(sprecher, sprache) for bestellung in reihe],
        )
    except auftraege.Abgelehnt as ursache:
        raise HTTPException(status_code=ursache.status, detail=str(ursache)) from ursache
    return [als_antwort(lauf) for lauf in bestellt]

"""Textquellen: LLM-Thema, hochgeladener Text, fotografierte Vorlage.

Alle Wege enden gleich: Text → `chunker.schneide()` → Vorlagen hinten an der
Warteschlange. Herkunft und Parameter stehen in `text_sources.parameter`.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from wortlaut import ids
from wortlaut.text import chunker, ki_lesen, llm, ocr, ollama, uebungstext, upload

from ..config import einstellungen
from ..db.models import GUELTIG, Aufnahme, jetzt, Textquelle, Vorlage
from ..deps import Datenbank, Sprache, SprecherId
from ..services.prompt_queue import naechste_position
from ..services.uebersicht import quellen_mit_einheiten

router = APIRouter(prefix="/api/sources", tags=["Textquellen"])

# Hochgeladene Texte sind Textdateien, keine Mediensammlungen.
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class LLMAuftrag(BaseModel):
    thema: str = Field(min_length=1, max_length=500)
    altersspanne: str = Field(default="Erwachsene", max_length=100)
    umfang: int = Field(default=300, ge=50, le=3000)  # ungefähre Wortzahl
    # Vorgaben an die Wörter (`wortlaut/text/uebungstext.py`); so verlangen sie nichts.
    wortschatz: Literal["frei", "alltag", "einfach", "sehr_einfach"] = "frei"
    uebungswoerter: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    ] = Field(default=[], max_length=100)
    silben_median: int | None = Field(default=None, ge=1, le=4)
    silben_max: int | None = Field(default=None, ge=1, le=10)


class QuellenAntwort(BaseModel):
    id: str
    art: str
    titel: str
    einheiten: int
    aktiv: bool
    erstellt: str


class AktivAenderung(BaseModel):
    aktiv: bool


class ErkannterText(BaseModel):
    """Was aus einer Datei herausgelesen wurde - noch nichts davon gespeichert."""

    text: str
    # `gelesen` (Textebene), `erkannt` (Tesseract) oder `ki` (ein Sprachmodell
    # hat das Bild abgeschrieben) - wie genau jemand hinsehen muss.
    herkunft: str
    seiten: int | None = None


class Modellzustand(BaseModel):
    """Ein lokales Modell: ob es geladen ist und was das Laden dauert."""

    modell: str
    geladen: bool
    ladezeit_s: int


class Erkennung(BaseModel):
    moeglich: bool
    formate: list[str]
    # Der Weg über ein Sprachmodell - `None`, wo es keines gibt.
    ki: Modellzustand | None = None


class EigenerText(BaseModel):
    """Text, den ein Mensch gesehen und so gewollt hat."""

    text: str = Field(min_length=1)
    titel: str = Field(default="", max_length=200)
    # Woher er kam - nur fürs Protokoll.
    herkunft: str = Field(default="eingefügt", max_length=40)


def _modellzustand(basis_url: str, modell: str) -> Modellzustand | None:
    stand = ollama.zustand(basis_url, modell)
    if stand is None:
        return None
    return Modellzustand(modell=stand.modell, geladen=stand.geladen, ladezeit_s=stand.ladezeit_s)


def _llm_zustand() -> Modellzustand | None:
    """Nur für ein lokales Modell hinter Ollama; ein Dienst lädt nichts sichtbar."""
    konfiguration = einstellungen()
    if konfiguration.llm_provider != "openai":
        return None
    return _modellzustand(konfiguration.llm_base_url, konfiguration.llm_model)


def _als_antwort(quelle: Textquelle, einheiten: int) -> QuellenAntwort:
    """Die eine Stelle, an der eine Quelle zur Antwort wird."""
    return QuellenAntwort(
        id=quelle.id,
        art=quelle.art,
        titel=quelle.titel,
        einheiten=einheiten,
        aktiv=quelle.aktiv,
        erstellt=quelle.erstellt,
    )


@router.get("/llm/zustand", response_model=Modellzustand | None)
def llm_zustand() -> Modellzustand | None:
    """Ob das Sprachmodell geladen ist und wie lange das Laden dauert -
    damit die Oberfläche vorher sagen kann, dass der erste Text länger braucht.

    Ohne Wächter: keine Auskunft über einen Menschen.
    """
    return _llm_zustand()


@router.post("/llm")
def aus_llm(
    sprecher: SprecherId, sprache: Sprache, auftrag: LLMAuftrag, db: Datenbank
) -> StreamingResponse:
    """Text erzeugen lassen und als Quelle anlegen - mit Zwischenständen.

    Ein lokales Modell lädt erst in die GPU und schreibt dann Wort für Wort;
    das dauert, und ohne Zeichen von sich sähe es aus wie ein Absturz. Die
    Antwort ist deshalb ein Strom von Server-Sent Events, je eines als
    `data: {…}`:

    * `{"stufe": "laden"}` - sofort; bis das erste Wort kommt. Bei einem
      Modell hinter Ollama dazu `geladen` und `ladezeit_s`.
    * `{"stufe": "schreiben", "woerter": n}` - mit jedem neuen Wort.
    * `{"stufe": "nachbessern", "runde": n, "runden": n, "offen": n}` - nur bei
      Vorgaben an die Wörter: so viele Sätze werden noch umgeschrieben.
    * `{"quelle": {…}, "bericht": {…}}` - zuletzt, die angelegte Quelle; bei
      Vorgaben dazu, was der Text davon einhält.
    * `{"fehler": "…"}` - statt der Quelle, wenn es unterwegs scheitert.

    Was schon vorher feststeht - keine Textquelle eingerichtet -, kommt als
    400 und nicht im Strom.
    """
    konfiguration = einstellungen()
    try:
        staende = _staende(auftrag, sprache)
    except ValueError as fehler:
        raise HTTPException(status_code=400, detail=str(fehler)) from fehler

    zustand = _llm_zustand()

    def ereignisse() -> Iterator[str]:
        laden: dict = {"stufe": "laden"}
        if zustand is not None:
            laden |= {"geladen": zustand.geladen, "ladezeit_s": zustand.ladezeit_s}
        yield _ereignis(laden)
        beginn = time.monotonic()
        erster = True
        woerter = 0
        fertig = uebungstext.Fertig("", None)
        try:
            for stand in staende:
                if erster and zustand is not None and not zustand.geladen:
                    # Bis zum ersten Stück hat das Modell geladen.
                    ollama.merke_ladezeit(zustand.modell, time.monotonic() - beginn)
                erster = False
                if isinstance(stand, uebungstext.Fertig):
                    fertig = stand
                elif isinstance(stand, uebungstext.Nachbessern):
                    yield _ereignis({"stufe": "nachbessern", **asdict(stand)})
                elif stand.woerter > woerter:
                    woerter = stand.woerter
                    yield _ereignis({"stufe": "schreiben", "woerter": woerter})
            bericht = asdict(fertig.bericht) if fertig.bericht else None
            quelle = _lege_quelle_an(
                db,
                sprecher,
                art="llm",
                titel=auftrag.thema.strip(),
                parameter={
                    **auftrag.model_dump(),
                    "anbieter": konfiguration.llm_provider,
                    "modell": konfiguration.llm_model,
                    **({"bericht": bericht} if bericht else {}),
                },
                text=fertig.text.strip(),
                sprache=sprache,
            )
        except ValueError as fehler:
            yield _ereignis({"fehler": str(fehler)})
            return
        except HTTPException as fehler:
            yield _ereignis({"fehler": fehler.detail})
            return
        yield _ereignis(
            {"quelle": quelle.model_dump(), **({"bericht": bericht} if bericht else {})}
        )

    return StreamingResponse(
        ereignisse(),
        media_type="text/event-stream",
        # Kein Zwischenspeicher unterwegs, sonst kämen alle Stände am Ende.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _staende(
    auftrag: LLMAuftrag, sprache: str
) -> Iterator[uebungstext.Schreiben | uebungstext.Nachbessern | uebungstext.Fertig]:
    """Der Text als Folge von Zwischenständen, frei oder nach Vorgaben.

    Was an der Einstellung fehlt, kommt sofort als `ValueError`, nicht erst
    beim ersten Stand.
    """
    konfiguration = einstellungen()
    zugang = {
        "anbieter": konfiguration.llm_provider,
        "api_schluessel": konfiguration.llm_api_key,
        "modell": konfiguration.llm_model,
        "basis_url": konfiguration.llm_base_url,
    }
    wunsch = llm.Auftrag(auftrag.thema, auftrag.altersspanne, auftrag.umfang, sprache)
    vorgaben = uebungstext.Vorgaben(
        wortschatz=auftrag.wortschatz,
        uebungswoerter=tuple(dict.fromkeys(auftrag.uebungswoerter)),
        silben_median=auftrag.silben_median,
        silben_max=auftrag.silben_max,
    )
    if vorgaben.leer:
        return _frei(llm.stroeme_text(wunsch, **zugang))
    return uebungstext.schreibe(wunsch, vorgaben, llm.verbindung(**zugang))


def _frei(stuecke: Iterator[str]) -> Iterator[uebungstext.Schreiben | uebungstext.Fertig]:
    text = ""
    for stueck in stuecke:
        text += stueck
        yield uebungstext.Schreiben(len(text.split()))
    yield uebungstext.Fertig(text, None)


def _ereignis(daten: dict) -> str:
    return f"data: {json.dumps(daten, ensure_ascii=False)}\n\n"


@router.post("/upload", response_model=QuellenAntwort, status_code=201)
async def aus_upload(
    sprecher: SprecherId, sprache: Sprache, db: Datenbank, datei: UploadFile = File()
) -> QuellenAntwort:
    inhalt = await datei.read()
    if len(inhalt) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Datei ist zu groß (Grenze: 10 MB).")

    try:
        text = upload.lies_text(inhalt, datei.filename or "")
    except upload.UploadFehler as fehler:
        raise HTTPException(status_code=400, detail=str(fehler)) from fehler
    if not text.strip():
        raise HTTPException(status_code=400, detail="Die Datei enthält keinen lesbaren Text.")

    return _lege_quelle_an(
        db,
        sprecher,
        art="upload",
        titel=datei.filename or "Hochgeladener Text",
        parameter={"dateiname": datei.filename, "bytes": len(inhalt)},
        text=text,
        sprache=sprache,
    )


@router.get("/erkennung", response_model=Erkennung)
def erkennung_moeglich() -> Erkennung:
    """Ob dieser Server Bilder lesen kann - damit die Oberfläche nichts verspricht.

    `ki` steht da, wenn Ollama das Lesemodell (`WORTLAUT_OCR_MODEL`) kennt -
    ein zweiter Weg neben Tesseract, kein Ersatz dafür.

    Ohne Wächter: keine Auskunft über einen Menschen.
    """
    konfiguration = einstellungen()
    ki = _modellzustand(konfiguration.ocr_base_url, konfiguration.ocr_model)
    return Erkennung(
        moeglich=ocr.verfuegbar(),
        formate=list(ocr.UNTERSTUETZT),
        ki=ki,
    )


@router.post("/erkennen", response_model=ErkannterText)
async def erkenne(
    sprecher: SprecherId,
    sprache: Sprache,
    datei: UploadFile = File(),
    ki: bool = Form(False),
) -> ErkannterText:
    """Eine Datei lesen und den Text **zurückgeben**, ohne etwas zu speichern.

    Getrennt vom Anlegen, weil Erkanntes geraten ist: Ein Fehler wanderte
    sonst über Vorlage und Aufnahme ins Training und zählte als Abweichung
    des Sprechers. Ein PDF mit Textebene wird gelesen, eines ohne und jedes
    Bild erkannt; `herkunft` sagt, was geschah.

    Mit `ki` liest ein Bild das Sprachmodell statt Tesseract
    (`wortlaut/text/ki_lesen.py`) - in einem eigenen Faden, denn das erste
    Mal lädt es eine halbe Minute.
    """
    inhalt = await datei.read()
    if len(inhalt) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Datei ist zu groß (Grenze: 10 MB).")

    name = datei.filename or ""

    # Am Inhalt entschieden, nicht am Namen - aus der Zwischenablage kommt ein
    # Bild oft als `image` ohne Endung.
    if inhalt[:5] == b"%PDF-":
        if upload.pdf_hat_text(inhalt):
            return ErkannterText(text=upload.lies_text(inhalt, "x.pdf"), herkunft="gelesen")
        return ErkannterText(text=_erkannt(lambda: ocr.aus_pdf(inhalt, sprache)), herkunft="erkannt")

    if ki and ocr.ist_bild(inhalt):
        konfiguration = einstellungen()
        if not konfiguration.ocr_model:
            raise HTTPException(
                status_code=409, detail="Auf diesem Server ist kein KI-Modell zum Lesen eingerichtet."
            )
        try:
            text = await run_in_threadpool(
                ki_lesen.aus_bild,
                inhalt,
                basis_url=konfiguration.ocr_base_url,
                modell=konfiguration.ocr_model,
            )
        except ocr.OcrFehler as fehler:
            raise HTTPException(status_code=400, detail=str(fehler)) from fehler
        if not text.strip():
            raise HTTPException(status_code=400, detail="Auf dieser Vorlage war kein Text zu erkennen.")
        return ErkannterText(text=text, herkunft="ki")

    if ocr.ist_bild(inhalt):
        return ErkannterText(
            text=_erkannt(lambda: ocr.aus_bild(inhalt, sprache)), herkunft="erkannt"
        )

    # Textformate nach Endung: Ob ein ZIP `docx` oder `epub` ist, sagt der Name
    # billiger als der Inhalt.
    try:
        return ErkannterText(text=upload.lies_text(inhalt, name), herkunft="gelesen")
    except upload.UploadFehler as fehler:
        if not ocr.verfuegbar():
            # Ohne Zeichenerkennung ist das fast immer ein Bild, das sich nicht
            # einmal als solches erkennen lässt - also sagen, was fehlt.
            raise HTTPException(
                status_code=409,
                detail=(
                    "Auf diesem Server ist keine Zeichenerkennung eingerichtet - "
                    "er liest txt, md, pdf, epub und docx."
                ),
            ) from fehler
        raise HTTPException(status_code=400, detail=str(fehler)) from fehler


def _erkannt(arbeit) -> str:
    """Die Zeichenerkennung aufrufen und ihre Fehler in Antworten übersetzen.

    409, wenn sie fehlt - eine fehlende Möglichkeit, kein Serverfehler.
    """
    try:
        text = arbeit()
    except ocr.OcrFehler as fehler:
        schluessel = 409 if not ocr.verfuegbar() else 400
        raise HTTPException(status_code=schluessel, detail=str(fehler)) from fehler
    if not text.strip():
        raise HTTPException(
            status_code=400,
            detail="Auf dieser Vorlage war kein Text zu erkennen. Schärfer, gerader, heller?",
        )
    return text


@router.post("/text", response_model=QuellenAntwort, status_code=201)
def aus_text(
    sprecher: SprecherId, sprache: Sprache, eingabe: EigenerText, db: Datenbank
) -> QuellenAntwort:
    """Text übernehmen, den ein Mensch vor sich gesehen hat.

    Das Gegenstück zu `/erkennen` und der Weg für einen eingefügten Text.
    """
    if not eingabe.text.strip():
        raise HTTPException(status_code=400, detail="Der Text ist leer.")
    return _lege_quelle_an(
        db,
        sprecher,
        art="upload",
        titel=eingabe.titel.strip() or "Eigener Text",
        parameter={"herkunft": eingabe.herkunft, "zeichen": len(eingabe.text)},
        text=eingabe.text,
        sprache=sprache,
    )


@router.get("", response_model=list[QuellenAntwort])
def liste(sprecher: SprecherId, db: Datenbank) -> list[QuellenAntwort]:
    return [
        _als_antwort(quelle, einheiten)
        for quelle, einheiten in quellen_mit_einheiten(db, Textquelle.speaker_id == sprecher)
    ]


def _hole(db: Session, sprecher: str, quelle_id: str) -> Textquelle:
    quelle = db.get(Textquelle, quelle_id)
    if quelle is None or quelle.speaker_id != sprecher:
        raise HTTPException(status_code=404, detail="Unbekannte Textquelle")
    return quelle


@router.get("/{quelle_id}/text", response_class=PlainTextResponse)
def text_ansehen(sprecher: SprecherId, quelle_id: str, db: Datenbank) -> str:
    """Der Text, wie er in der Warteschlange steht - eine Einheit je Absatz.

    Das Geschnittene, denn das wird vorgesprochen.
    """
    quelle = _hole(db, sprecher, quelle_id)
    einheiten = db.scalars(
        select(Vorlage.text).where(Vorlage.source_id == quelle.id).order_by(Vorlage.position)
    ).all()
    return f"{quelle.titel}\n\n" + "\n\n".join(einheiten)


@router.patch("/{quelle_id}", response_model=QuellenAntwort)
def stelle_um(
    sprecher: SprecherId, quelle_id: str, aenderung: AktivAenderung, db: Datenbank
) -> QuellenAntwort:
    """Quelle stilllegen oder wieder aufnehmen - ohne Datenverlust."""
    quelle = _hole(db, sprecher, quelle_id)
    quelle.aktiv = aenderung.aktiv
    db.commit()

    einheiten = db.scalar(
        select(func.count()).select_from(Vorlage).where(Vorlage.source_id == quelle.id)
    )
    return _als_antwort(quelle, einheiten or 0)


@router.delete("/{quelle_id}", status_code=204)
def loesche(sprecher: SprecherId, quelle_id: str, db: Datenbank) -> None:
    """Quelle mitsamt ihren Einheiten löschen - solange nichts daran hängt.

    Mit gültigen Aufnahmen daran nicht - die Quelle ist ihre Herkunft; dann
    wird sie abgestellt. Verworfene Aufnahmen gehen mit.
    """
    quelle = _hole(db, sprecher, quelle_id)
    vorlagen = select(Vorlage.id).where(Vorlage.source_id == quelle.id)

    gueltige = db.scalar(
        select(func.count())
        .select_from(Aufnahme)
        .where(Aufnahme.prompt_id.in_(vorlagen), Aufnahme.status == GUELTIG)
    )
    if gueltige:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Zu dieser Quelle gibt es {gueltige} Aufnahme(n). "
                "Sie lässt sich deshalb nicht löschen - stelle sie stattdessen ab."
            ),
        )

    # Reihenfolge zählt: SQLite prüft die Fremdschlüssel (PRAGMA foreign_keys).
    db.execute(delete(Aufnahme).where(Aufnahme.prompt_id.in_(vorlagen)))
    db.execute(delete(Vorlage).where(Vorlage.source_id == quelle.id))
    db.delete(quelle)
    db.commit()


def _lege_quelle_an(
    db: Session,
    sprecher_id: str,
    *,
    art: str,
    titel: str,
    parameter: dict,
    text: str,
    sprache: str,
) -> QuellenAntwort:
    """Quelle speichern, Text schneiden, Vorlagen hinten anhängen.

    `sprache` steuert den Schnitt (`text/chunker.py`).
    """
    einheiten = chunker.schneide(text, sprache)
    if not einheiten:
        raise HTTPException(status_code=400, detail="Aus dem Text ließ sich keine Einheit bilden.")

    quelle = Textquelle(
        id=ids.neue_id("src"),
        speaker_id=sprecher_id,
        art=art,
        titel=titel[:200],
        parameter=json.dumps(parameter, ensure_ascii=False),
        erstellt=jetzt(),
    )
    db.add(quelle)

    position = naechste_position(db, sprecher_id)
    db.add_all(
        Vorlage(
            id=ids.neue_id("prm"),
            source_id=quelle.id,
            speaker_id=sprecher_id,
            position=position + versatz,
            text=einheit.text,
            dauer_geschaetzt_s=einheit.dauer_geschaetzt_s,
            erstellt=jetzt(),
        )
        for versatz, einheit in enumerate(einheiten)
    )
    db.commit()

    return _als_antwort(quelle, len(einheiten))

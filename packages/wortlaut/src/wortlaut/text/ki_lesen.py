"""Ein Foto mit einem Sprachmodell lesen, das Bilder versteht (über Ollama).

Der zweite Weg neben Tesseract (`ocr.py`), für Fotos, an denen Tesseract
scheitert: schräg, im Trapez, gewölbt, mit Schreibschrift. Gemessen in
`tests/ocr_fotos/BEFUND.md` - auf drei von vier solchen Fotos las Tesseract
kein Wort, `gemma4:e2b` die meisten.

Das Modell liest anders falsch als Tesseract: kein Bruchwerk, sondern glatte,
plausible Wörter - es macht aus „MICHALE" „MICHAEL" und lässt eine Zeile
weg, ohne es zu sagen. Deshalb ist es ein Weg, den man wählt, und nicht die
Vorgabe, und sein Text geht wie jeder erkannte durch den Prüfschritt.

Auch dieser Weg verlässt die Maschine nicht: Ollama läuft im selben
Containernetz (`docs/datenschutz.md`).
"""

from __future__ import annotations

import base64
import io
import re
import time

from . import ocr, ollama

# Die längste Seite, mit der ein Bild hinausgeht. Das Modell rechnet ohnehin
# auf ein kleineres Raster herunter; mehr Pixel wären nur mehr Bytes.
MAX_KANTE = 2048

# Laden plus Lesen; das Laden allein dauert gemessen 25 bis 40 s.
_TIMEOUT_S = 300

# Der Wortlaut, mit dem `tests/ocr_fotos/BEFUND.md` gemessen wurde. Jeder
# weitere Satz ist eine neue Messung wert: „Beschreibe keine Symbole" und „in
# der Sprache, in der er dasteht" kosteten auf der Friseurkarte zwei Wörter.
PROMPT = (
    "Schreibe den gesamten Text auf diesem Foto wörtlich ab, Zeichen für Zeichen, "
    "in der Reihenfolge, in der man ihn liest. Korrigiere nichts, ergänze nichts, "
    "lass nichts weg. Zeilenumbrüche wie im Bild, Absätze durch eine Leerzeile. "
    "Gib nur den Text aus, ohne Einleitung, ohne Kommentar, ohne Markdown. "
    "Ist eine Stelle unlesbar, schreibe [?]."
)

# Was das Modell hinzufügt, ohne dass es dasteht: „[Facebook Icon]" statt
# eines Symbols, ein Codeblock um den Text.
_SYMBOL = re.compile(r"\[[^\]\n]*\b(icon|symbol|logo|bild|image)\b[^\]\n]*\]", re.IGNORECASE)
_ZAUN = re.compile(r"^```[\w-]*\s*$", re.MULTILINE)


def _als_jpeg(inhalt: bytes) -> bytes:
    """Nach EXIF aufgerichtet und verkleinert.

    Ohne Tesseracts Lageprobe (`ocr._aufgerichtet`): Sie zählt Wörter, die
    Tesseract findet, und auf genau den Fotos, für die dieser Weg da ist,
    findet es keine. Dann entscheidet Rauschen - eine schräge Visitenkarte
    stellte sie auf den Kopf. Das Modell liest ein quer liegendes Bild
    schlechter, aber es liest es.
    """
    from PIL import Image, ImageOps

    bild = ocr._oeffne(inhalt)
    bild = (ImageOps.exif_transpose(bild) or bild).convert("RGB")
    bild.thumbnail((MAX_KANTE, MAX_KANTE), Image.LANCZOS)
    puffer = io.BytesIO()
    bild.save(puffer, "JPEG", quality=90)
    return puffer.getvalue()


def bereinige(text: str) -> str:
    """Symbolbeschreibungen und Codezäune heraus, Leerzeilen zusammengefasst."""
    text = _ZAUN.sub("", _SYMBOL.sub("", text))
    zeilen = [zeile.rstrip() for zeile in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(zeilen)).strip()


def aus_bild(inhalt: bytes, *, basis_url: str, modell: str) -> str:
    """Den Text eines Fotos vom Modell abschreiben lassen.

    Wirft `ocr.OcrFehler`, wenn Ollama nicht antwortet oder das Bild sich
    nicht öffnen lässt - derselbe Fehler wie beim anderen Weg, damit die API
    beide gleich beantwortet. Die gemessene Ladezeit wird für die nächste
    Vorhersage behalten (`ollama.merke_ladezeit`).
    """
    import httpx

    bild = _als_jpeg(inhalt)
    rumpf = {
        "model": modell,
        "stream": False,
        # Nachdenken kostet hier nur Zeit: Abschreiben ist keine Denkaufgabe.
        "think": False,
        "options": {"temperature": 0, "num_predict": 2000},
        "messages": [
            {"role": "user", "content": PROMPT, "images": [base64.b64encode(bild).decode()]}
        ],
    }
    beginn = time.monotonic()
    try:
        antwort = httpx.post(
            f"{ollama.wurzel(basis_url)}/api/chat", json=rumpf, timeout=_TIMEOUT_S
        )
    except httpx.HTTPError as fehler:
        raise ocr.OcrFehler(f"Das KI-Modell ist nicht erreichbar: {fehler}") from fehler
    if antwort.status_code != 200:
        raise ocr.OcrFehler(
            f"Das KI-Modell antwortete mit {antwort.status_code}: {antwort.text[:200]}"
        )
    try:
        daten = antwort.json()
        text = daten["message"]["content"]
    except (ValueError, KeyError, TypeError) as fehler:
        raise ocr.OcrFehler("Unerwartete Antwort des KI-Modells.") from fehler

    # Ollama sagt selbst, wie lange es geladen hat; sonst die ganze Dauer.
    geladen_ns = daten.get("load_duration")
    ollama.merke_ladezeit(
        modell, geladen_ns / 1e9 if geladen_ns else time.monotonic() - beginn
    )
    return bereinige(text)

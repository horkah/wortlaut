"""Tesseract (`wortlaut.text.ocr`) gegen gemma4 an den Fotos dieses Ordners.

Läuft im Container, weil dort Tesseract steht und Ollama erreichbar ist:

    docker cp packages/wortlaut/tests/ocr_fotos wortlaut-wortlaut-1:/tmp/ocr_fotos
    docker exec -e MODELLE=gemma4:e4b-it-qat,gemma4:e2b wortlaut-wortlaut-1 \
        python /tmp/ocr_fotos/messen.py /tmp/ocr_fotos

Gemessen wird gegen die `.txt` neben jedem Foto, wortweise und ohne Rücksicht
auf die Reihenfolge (Wortanteil) sowie als Zeichenfolge (Ähnlichkeit). Die
vollen Texte landen in `$AUS` (Vorgabe `/tmp/ocr_fotos.json`).
"""

import base64
import collections
import difflib
import glob
import io
import json
import os
import re
import sys
import time
import urllib.request

from PIL import Image, ImageOps
from wortlaut.text import ocr

ORDNER = sys.argv[1]
MODELLE = os.environ.get("MODELLE", "gemma4:e4b-it-qat").split(",")
OLLAMA = os.environ.get("OLLAMA", "http://ollama:11434")
PROMPT = (
    "Schreibe den gesamten Text auf diesem Foto wörtlich ab, Zeichen für Zeichen, "
    "in der Reihenfolge, in der man ihn liest. Korrigiere nichts, ergänze nichts, "
    "lass nichts weg. Zeilenumbrüche wie im Bild, Absätze durch eine Leerzeile. "
    "Gib nur den Text aus, ohne Einleitung, ohne Kommentar, ohne Markdown. "
    "Ist eine Stelle unlesbar, schreibe [?]."
)


def woerter(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"\S+", text) if re.search(r"\w", w)]


def bewerte(wahr: str, text: str) -> dict:
    w, g = collections.Counter(woerter(wahr)), collections.Counter(woerter(text))
    treffer = sum((w & g).values())
    gesamt = sum(w.values())
    aehnlich = difflib.SequenceMatcher(None, " ".join(woerter(wahr)), " ".join(woerter(text))).ratio()
    return {
        "woerter": f"{treffer}/{gesamt}",
        "anteil": round(100 * treffer / gesamt),
        "aehnlich": round(100 * aehnlich),
        "fremd": list((g - w).elements()),
        "fehlt": list((w - g).elements()),
    }


def gemma(modell: str, inhalt: bytes) -> str:
    bild = ImageOps.exif_transpose(Image.open(io.BytesIO(inhalt))).convert("RGB")
    puffer = io.BytesIO()
    bild.save(puffer, "JPEG", quality=92)
    rumpf = json.dumps({
        "model": modell,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_predict": 1200},
        "messages": [{
            "role": "user",
            "content": PROMPT,
            "images": [base64.b64encode(puffer.getvalue()).decode()],
        }],
    }).encode()
    anfrage = urllib.request.Request(
        f"{OLLAMA}/api/chat", rumpf, {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(anfrage, timeout=600) as antwort:
        return json.load(antwort)["message"]["content"]


ergebnisse = []
for pfad in sorted(glob.glob(os.path.join(ORDNER, "*.jp*g"))):
    inhalt = open(pfad, "rb").read()
    wahr = open(os.path.splitext(pfad)[0] + ".txt", encoding="utf-8").read()
    print(f"== {os.path.basename(pfad)}", flush=True)
    laeufe = {}
    for sprache in ("de", "en"):
        start = time.time()
        text = ocr.aus_bild(inhalt, sprache)
        laeufe[f"tesseract-{sprache}"] = {
            **bewerte(wahr, text), "sek": round(time.time() - start, 1), "text": text
        }
    for modell in MODELLE:
        gemma(modell, inhalt)  # lädt das Modell, damit die Zeit nur das Lesen misst
        start = time.time()
        text = gemma(modell, inhalt)
        laeufe[modell] = {**bewerte(wahr, text), "sek": round(time.time() - start, 1), "text": text}
    for name, lauf in laeufe.items():
        print(
            f"   {name:22} Wörter {lauf['woerter']:>6} ({lauf['anteil']:3}%)  "
            f"Ähnlichkeit {lauf['aehnlich']:3}%  fremd {len(lauf['fremd']):2}  {lauf['sek']:5.1f}s",
            flush=True,
        )
    ergebnisse.append({"datei": os.path.basename(pfad), "wahr": wahr, "laeufe": laeufe})

with open(os.environ.get("AUS", "/tmp/ocr_fotos.json"), "w", encoding="utf-8") as ziel:
    json.dump(ergebnisse, ziel, ensure_ascii=False, indent=1)

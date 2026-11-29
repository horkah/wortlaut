# Befund: Tesseract gegen gemma4 an schwer lesbaren Fotos

Gemessen am 2026-11-29 mit `messen.py`.

## Aufbau

- **Tesseract:** der Weg aus `wortlaut/text/ocr.py` (`aus_bild`) mit allen
  Filtern, einmal mit dem deutschen Wörterbuch (Profilsprache) und einmal mit
  dem englischen.
- **gemma4:** `gemma4:e4b-it-qat` (die Textquelle in `.env`) und
  `gemma4:e2b` über das lokale Ollama, `think` aus, Temperatur 0, das Bild nach
  EXIF aufgerichtet. Der Prompt verlangt eine wörtliche Abschrift ohne
  Korrektur, ohne Ergänzung und ohne Kommentar (`messen.py`, `PROMPT`).
- **Referenz:** die `.txt` neben jedem Foto, von Claude am Bild abgelesen. Auf
  der hinteren Karte von `IMG_5404` ist der Text schon im Bild verdruckt
  („Geschatt.führierm"); die Referenz ist das Gedruckte, nicht das Gemeinte.
- **Maße:** *Wortanteil* zählt, wie viele Wörter der Referenz vorkommen,
  unabhängig von der Reihenfolge. *Ähnlichkeit* vergleicht die Zeichenfolge
  und bestraft auch Umstellungen.

## Fotos

| Foto | Inhalt | Schwierigkeit |
|---|---|---|
| `IMG_5404` | zwei Visitenkarten, deutsch | eine gerade, eine schräg dahinter; Text auf der hinteren verdruckt |
| `IMG_5405` | zwei Visitenkarten, englisch | etwa 35° gedreht und perspektivisch, kleine Schrift, unscharf |
| `IMG_5406` | Visitenkarte Friseur, deutsch | etwa 20° gedreht, Trapez, Schreibschrift, gesperrte Versalien, Telefonnummer um 90° gedreht |
| `IMG_5407` | Buchseite, englisches Gedicht | etwa 23° gedreht, sonst sauber |

## Ergebnis

Wortanteil / Ähnlichkeit:

| Foto | Tesseract de | Tesseract en | gemma4:e4b | gemma4:e2b |
|---|---|---|---|---|
| `IMG_5404` | 43% / 65% | 29% / 62% | 64% / 96% | 71% / 97% |
| `IMG_5405` | **0% / 0%** | **0% / 0%** | 50% / 25% | 62% / 85% |
| `IMG_5406` | **0% / 0%** | **0% / 0%** | 64% / 63% | 91% / 99% |
| `IMG_5407` | **0%** / 13% | 10% / 16% | **100% / 100%** | **100% / 100%** |
| Zeit je Foto | 0,9–1,8 s | 0,9–1,6 s | 0,4–0,9 s | 0,2–0,5 s |

Die gemma-Zeiten gelten für ein geladenes Modell. Der erste Aufruf nach dem
Entladen dauert rund 50 s.

## Befunde

**1. Tesseract liest auf drei der vier Fotos kein einziges Wort.** Das ist die
bekannte Grenze (`docs/hoeren.md`, „Die Grenze: schräg fotografiert"): Ab vier
Grad bricht die Zeilenausrichtung ein, und alle drei Fotos liegen bei 20 bis 35
Grad. Bei `IMG_5404` liest es nur die gerade Karte; die schräge dahinter fehlt
ganz, ohne Hinweis. Die Filter halten das Rauschen fern, und so ist das Ergebnis
leer statt falsch.

**2. Gerade gedreht liest Tesseract die Buchseite fast fehlerfrei,** aber die
Visitenkarte nicht. `IMG_5407` von Hand um 20°, 23° und 26° zurückgedreht:
Der Text kommt fast Zeichen für Zeichen, doch bei 23° und 26° fehlt die Zeile
„is a fallacy," ohne Spur. `IMG_5406` bleibt auch gedreht leer, weil dort
Trapez, Schreibschrift und gesperrte, graue Versalien zusammenkommen.

**3. gemma4 liest, wo Tesseract nichts sieht.** Die Buchseite fehlerfrei in
beiden Größen, die Karten zum größten Teil.

**4. gemma4 schreibt um, was es zu kennen glaubt.** Die Fehler sind kein
Bruchwerk wie bei Tesseract, sondern glatte, plausible Wörter:

| Im Bild | e4b | e2b |
|---|---|---|
| MICHALE | MICHAEL | MICHALE |
| www.urwebsite.com | www.yourwebsite.com | *(Karte fehlt)* |
| www.websitename.com | www.yourwebsite.com | www.website.com |
| 01234:567890 | 01234567890 | 01234:567990 |
| 00123 | 0012 | 0012 |
| FRISEURMEISTER | FRISSEURMEISTER | FRISEURMEISTER |
| T. 01234 567890 | T 01234 56789 | T.L 01234 567890 |
| Geschatt.führierm (verdruckt) | Geschäftsführm | Geschäftführem |

Dazu kommen Auslassungen ohne `[?]`: Bei e4b fehlen auf `IMG_5405` die Adresse
und die zweite Telefonnummer, und zwei Zeilen sind ineinandergeschoben
(„+000 yourname@gmail.com"). Bei e2b fehlt die ganze BRANDNAME-Karte. Statt
der Symbole schreibt e4b „[Facebook Icon] [Instagram Icon] [YouTube Icon]".

Das deckt sich mit dem nachgestellten Aushang: Dort machte gemma aus
„Erdgeschoß" „Erdgeschoss", aus „rege" „regelmäßige", aus „Jürgen Weiß"
„Jürgen Weber" und ließ eine ganze Zeile weg.

**5. e2b schlägt e4b auf drei von vier Fotos** und ist doppelt so schnell. Das
ist eine Messung je Foto, kein belastbarer Abstand. Es spricht aber dagegen,
für die Abschrift einfach das größere Modell zu nehmen.

## Nachgestellt: derselbe Aushang, verschieden verzerrt

Ein gerenderter deutscher Aushang (55 Wörter, Umlaute, ß, Namen, Zahlen),
`gemma4:e4b`, Ähnlichkeit:

| Fall | Tesseract | gemma4:e4b |
|---|---|---|
| gerade, 2°, 4° | 100% | 99% |
| 6° | 99% | 99% |
| 10° | 29% | 99% |
| 15° | 12% | 99% |
| Trapez | 91% | 98% |
| Trapez + 5° | 20% | 93% |
| Bildschirm mit Moiré | 100% | 99% |
| dunkel, unscharf, JPEG q45 | 99% | 99% |
| gewölbt | 100% | 99% |
| ein Drittel der Größe | 100% | 97% |
| 90° ohne EXIF | 100% | 88% |

Wo Tesseract liest, liest es genauer. gemma bleibt über alle Verzerrungen bei
etwa 99% Ähnlichkeit, erreicht aber nie 100%.

## Folgerung

- **gemma4 ist für schwer lesbare Fotos ein klarer Gewinn:** von nichts zu
  „größtenteils richtig". Für gerade, saubere Vorlagen bringt es nichts, und
  dort ist Tesseract genauer.
- **gemma4 darf nicht allein lesen.** Seine Fehler sehen aus wie richtiger
  Text und rutschen durch den Prüfschritt. Für den Korpus ist das weniger
  schlimm als Bruchwerk, weil der Sprecher sprechen kann, was dasteht. Es ist
  aber nicht mehr der Text auf dem Papier.
- **Vorschlag: beide lesen lassen.** Ein Bild wird erst aufgerichtet (EXIF,
  Lageprobe), dann lesen Tesseract und gemma. Wo beide Text liefern, markiert
  der Prüfschritt die Wörter, in denen sie sich unterscheiden. Wo Tesseract
  nichts liefert, gilt gemmas Text als ganz ungeprüft.
- **Prompt und Nachbearbeitung:** Symbolbeschreibungen in eckigen Klammern
  verbieten und herausfiltern. `[?]` hat gemma in keinem Fall gesetzt; es meldet
  Unsicherheit nicht von sich aus.
- **Betrieb:** gemma braucht die Karte (e4b etwa 3 GB) und wird vor jedem
  Training entladen (`entlade_ollama`). Wo das Modell fehlt, bleibt Tesseract
  der Weg.

## Was fehlt

Drei der vier Fotos sind Vorlagen für Visitenkarten, drei von vier sind
englisch, und keines ist ein längerer deutscher Text. Für den Korpus zählen
eher Brief, Zeitungsausschnitt, Buchseite und Aushang, mit dem Telefon
fotografiert, auch quer und mit EXIF-Lage, dazu Handschrift.

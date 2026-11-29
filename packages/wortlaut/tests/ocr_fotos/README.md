# Fotos für den Vergleich der Zeichenerkennung

Schwer lesbare Fotos, an denen Tesseract (`wortlaut/text/ocr.py`) und ein
Sprachmodell mit Bildeingang gegeneinander gemessen werden: schräg
fotografiert, Trapez, abfotografierter Bildschirm, gewölbte Verpackung,
schlechtes Licht, quer ohne EXIF-Lage.

**Dieses Repo ist öffentlich.** Nur Fotos ohne persönliche Inhalte - keine
Briefe, keine Namen, keine Adressen.

## Ablage

Je Foto zwei Dateien mit demselben Namen:

```
aushang_schraeg.jpg    das Foto, so wie es aus der Kamera kommt
aushang_schraeg.txt    der Text, der wirklich im Bild steht
```

- Das Foto unverändert lassen: nicht drehen, nicht zuschneiden, EXIF
  behalten. HEIC, JPEG und PNG gehen.
- Die `.txt` enthält den Wortlaut Zeichen für Zeichen, in Leserichtung,
  Absätze durch eine Leerzeile getrennt, UTF-8. Gemessen wird gegen sie; ohne
  sie zählt nur, was die beiden Verfahren voneinander abweichen.
- Der Name sagt, was das Foto schwer macht (`schraeg`, `trapez`,
  `bildschirm`, `gewoelbt`, `dunkel`, `quer`).

`messen.py` misst alle Fotos des Ordners; was dabei herauskam, steht in
`BEFUND.md`.

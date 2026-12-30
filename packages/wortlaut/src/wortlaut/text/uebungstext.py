"""Vorlesetexte nach Vorgabe: Wortschatz, Silben, Übungswörter.

Eine Anweisung allein genügt nicht: Ein Sprachmodell zählt keine Silben und
verliert eine Wortliste nach ein paar Sätzen aus dem Blick. Deshalb schreibt es
hier in kleinen Schritten, und nachgezählt wird im Programm:

1. **Zuteilen.** Die Übungswörter gehen reihum an die Sätze, bevor einer
   geschrieben ist. So kommt jedes gleich oft vor.
2. **Schreiben.** Blockweise, ein Satz je Zeile, jeder mit seinem Wort. Nimmt
   das Modell ein anderes aus der Liste, ist das recht, solange die Verteilung
   stimmt: Jedes unnötige Umschreiben kostet Zusammenhang.
3. **Prüfen.** Silben (`silben.py`), Wortschatz und Übungswort (`wortschatz.py`)
   je Satz, der Median über den ganzen Text.
4. **Nachbessern.** Nur die beanstandeten Sätze gehen zurück, mit den Wörtern,
   die stören. Eine neue Fassung gilt nur, wenn sie besser ist als die alte.

Was nach der letzten Runde noch abweicht, bleibt stehen und wird im `Bericht`
genannt.
"""

from __future__ import annotations

import math
import re
import statistics
from collections.abc import Iterator
from dataclasses import dataclass, field

from .. import sprachen
from . import chunker, silben, wortschatz
from .llm import Auftrag, Frage

# So viele Sätze je Anfrage: Mehr, und ein kleines Modell überspringt Wörter.
SAETZE_JE_BLOCK = 8
# Was davon der nächsten Anfrage beiliegt. Bei mehr schreibt es ein kleines ab.
ANSCHLUSS = 3
RUNDEN = 4
MAX_UEBUNGSWOERTER_JE_SATZ = 3


@dataclass(frozen=True)
class Vorgaben:
    """Was der Text einhalten soll. Die Vorgabewerte verlangen nichts."""

    wortschatz: str = wortschatz.FREI
    uebungswoerter: tuple[str, ...] = ()
    silben_median: int | None = None
    silben_max: int | None = None

    def __post_init__(self) -> None:
        if self.wortschatz not in wortschatz.STUFEN:
            raise ValueError(f"Unbekannter Wortschatz: {self.wortschatz!r}")
        if self.silben_median and self.silben_max and self.silben_median > self.silben_max:
            raise ValueError("Der Median der Silbenzahl kann nicht über der Höchstzahl liegen.")

    @property
    def leer(self) -> bool:
        return self == Vorgaben()


@dataclass(frozen=True)
class Schreiben:
    """Zwischenstand: der erste Entwurf wächst."""

    woerter: int


@dataclass(frozen=True)
class Nachbessern:
    """Zwischenstand: beanstandete Sätze werden neu geschrieben."""

    runde: int
    runden: int
    offen: int


@dataclass(frozen=True)
class Bericht:
    """Was der fertige Text einhält - nachgezählt, nicht versprochen."""

    saetze: int
    woerter: int
    silben_median: float | None
    silben_max: int
    # Wörter, die trotz Nachbessern über einer Vorgabe liegen.
    zu_lang: list[str]
    selten: list[str]
    # Je Übungswort die Zahl der Sätze, in denen es vorkommt.
    uebungswoerter: dict[str, int]
    saetze_mit_uebungswort: int


@dataclass(frozen=True)
class Fertig:
    text: str
    bericht: Bericht | None  # `None` bei einem Text ohne Vorgaben


@dataclass
class _Satz:
    """Ein Platz im Text: sein Übungswort steht fest, sein Wortlaut wird."""

    nummer: int
    soll: tuple[str, ...]
    text: str = ""


@dataclass(frozen=True)
class _Befund:
    leer: bool = False
    doppelt: bool = False
    mehrere: bool = False
    fehlt: tuple[str, ...] = ()
    zu_lang: tuple[str, ...] = ()
    selten: tuple[str, ...] = ()
    ausufernd: bool = False
    # Wie weit der Satz den Median vom Ziel wegzieht; ≤ 0 zieht ihn hin.
    median_zug: int = 0
    median_stoerer: tuple[str, ...] = field(default=(), compare=False)

    @property
    def schwere(self) -> int:
        return (
            100 * self.leer
            + 3 * self.doppelt
            + 3 * len(self.fehlt)
            + 2 * len(self.zu_lang)
            + len(self.selten)
            + self.ausufernd
            + self.mehrere
        )


def schreibe(
    auftrag: Auftrag, vorgaben: Vorgaben, frage: Frage
) -> Iterator[Schreiben | Nachbessern | Fertig]:
    """Den Text schreiben lassen, prüfen, nachbessern - zuletzt kommt `Fertig`.

    Scheitert der Entwurf, kommt der `ValueError` des Anbieters durch; scheitert
    erst das Nachbessern, gilt der Entwurf.
    """
    return _Werkstatt(auftrag, vorgaben, frage).arbeite()


def teile_zu(woerter: tuple[str, ...], saetze: int) -> list[tuple[str, ...]]:
    """Die Übungswörter reihum auf die Sätze verteilen.

    Je Satz eines; mehrere nur, wenn es mehr Wörter als Sätze gibt.
    """
    if not woerter:
        return [()] * saetze
    je_satz = min(MAX_UEBUNGSWOERTER_JE_SATZ, math.ceil(len(woerter) / saetze))
    return [
        tuple(woerter[(i * je_satz + j) % len(woerter)] for j in range(je_satz))
        for i in range(saetze)
    ]


class _Werkstatt:
    def __init__(self, auftrag: Auftrag, vorgaben: Vorgaben, frage: Frage) -> None:
        self.auftrag = auftrag
        self.vorgaben = vorgaben
        self.frage = frage
        self.stufe = wortschatz.STUFEN[vorgaben.wortschatz]
        self.themenwoerter = wortschatz.woerter(auftrag.thema)
        anzahl = max(3, round(auftrag.umfang / statistics.mean(self.stufe.woerter_je_satz)))
        self.saetze = [
            _Satz(i, soll)
            for i, soll in enumerate(teile_zu(vorgaben.uebungswoerter, anzahl), start=1)
        ]

    def arbeite(self) -> Iterator[Schreiben | Nachbessern | Fertig]:
        yield from self._entwirf()
        yield from self._bessere_nach()
        fertige = [satz for satz in self.saetze if satz.text]
        yield Fertig(text=self._als_text(), bericht=self._bericht(fertige))

    # ── Schreiben ───────────────────────────────────────────────────────────

    def _entwirf(self) -> Iterator[Schreiben]:
        gezaehlt = 0
        for anfang in range(0, len(self.saetze), SAETZE_JE_BLOCK):
            block = self.saetze[anfang : anfang + SAETZE_JE_BLOCK]
            antwort = ""
            for stueck in self._frage(self._entwurfsfrage(block), len(block)):
                antwort += stueck
                yield Schreiben(gezaehlt + len(wortschatz.woerter(antwort)))
            for nummer, text in _zeilen(antwort, [satz.nummer for satz in block]).items():
                self.saetze[nummer - 1].text = text
            gezaehlt = sum(len(wortschatz.woerter(satz.text)) for satz in self.saetze)
            yield Schreiben(gezaehlt)
        if not any(satz.text for satz in self.saetze):
            raise ValueError("Das Sprachmodell hat keinen brauchbaren Text geschrieben.")

    def _frage(self, nutzer: str, saetze: int) -> Iterator[str]:
        """Die Antwort in Stücken - bis zum letzten verlangten Satz.

        Kleine Modelle schreiben danach gern weiter; das wäre verlorene Zeit.
        """
        antwort = ""
        for stueck in self.frage(self._anweisung(), nutzer, max(512, saetze * 100)):
            antwort += stueck
            yield stueck
            ganze = antwort.split("\n")[:-1]
            if sum(bool(_NUMMERIERT.match(zeile)) for zeile in ganze) >= saetze:
                return

    def _anweisung(self) -> str:
        hoechstens = self.stufe.woerter_je_satz[1]
        regeln = [
            self.stufe.anweisung,
            f"Jeder Satz hat höchstens {hoechstens} Wörter. Er ist grammatisch richtig, ergibt "
            "einen Sinn und klingt, wie ein Mensch spricht. Keine Füllwörter.",
        ]
        if self.vorgaben.silben_max:
            regeln.append(
                f"Kein Wort hat mehr als {self.vorgaben.silben_max} Silben. Teile lange "
                "Zusammensetzungen auf oder nimm ein kürzeres Wort."
            )
        if self.vorgaben.silben_median:
            regeln.append(self._median_regel())
        if self.vorgaben.uebungswoerter:
            regeln.append(
                "Steht bei einem Satz ein Übungswort, kommt es in genau diesem Satz vor. "
                "Es darf gebeugt werden, aber nicht ersetzt. Baue es so ein, dass der Satz "
                "einen Sinn ergibt."
            )
        return (
            "Du schreibst Vorlesetexte zum Sprechenüben in dieser Sprache: "
            f"{sprachen.name(self.auftrag.sprache)}. Schreibe ausschließlich in dieser Sprache.\n"
            + "\n".join(f"- {regel}" for regel in regeln)
            + "\nAntworte nur mit nummerierten Zeilen, je Zeile genau ein Satz, in der Form "
            "„1. Satz“. Keine Überschrift, keine Formatierung, keine Erklärung."
        )

    def _median_regel(self) -> str:
        zahl = self.vorgaben.silben_median
        regel = (
            "Die meisten Hauptwörter, Tätigkeitswörter und Eigenschaftswörter haben "
            f"{_silben(zahl)}"
        )
        beispiele = _BEISPIELE.get(sprachen.normiere(self.auftrag.sprache), {}).get(zahl)
        return f"{regel}, wie {beispiele}." if beispiele else f"{regel}."

    def _kopf(self) -> str:
        return f"Thema: {self.auftrag.thema}\nZielgruppe (Alter): {self.auftrag.altersspanne}\n"

    def _entwurfsfrage(self, block: list[_Satz]) -> str:
        teile = [self._kopf()]
        erster, letzter = block[0].nummer, block[-1].nummer
        davor = [satz.text for satz in self.saetze[: erster - 1] if satz.text]
        if davor:
            teile.append(
                f"Zuletzt stand im Text: {' '.join(davor[-ANSCHLUSS:])}\n\n"
                "Schreibe, wie es danach weitergeht. Wiederhole nichts davon."
            )
        teile.append(
            f"Schreibe die Sätze {erster} bis {letzter} von {len(self.saetze)}. Alle Sätze "
            "zusammen ergeben einen fortlaufenden Text zum Thema, einer folgt aus dem anderen."
        )
        if self.vorgaben.uebungswoerter:
            teile.append("\nÜbungswörter:")
            teile += [f"{satz.nummer}. {', '.join(satz.soll)}" for satz in block]
        return "\n".join(teile)

    # ── Prüfen ──────────────────────────────────────────────────────────────

    def _untersuche(
        self, text: str, soll: tuple[str, ...], richtung: int = 0, andere: list[_Satz] | None = None
    ) -> _Befund:
        """`richtung` ist +1, wenn der Text zu lange Wörter hat, -1 bei zu kurzen;
        `andere` sind die Sätze, die dieser nicht wiederholen soll."""
        sprache = self.auftrag.sprache
        worte = wortschatz.woerter(text)
        if not worte:
            return _Befund(leer=True)

        # Ein Übungswort darf alles; ein Wort aus dem Thema darf selten sein.
        geuebt = self._uebungsstellen(worte)
        uebrige = [wort for i, wort in enumerate(worte) if i not in geuebt]
        hoechstens = self.vorgaben.silben_max
        ziel = self.vorgaben.silben_median
        inhalt = self._inhaltswoerter(worte)
        stoerer = [
            wort for wort in inhalt if ziel and richtung * (silben.zaehle(wort, sprache) - ziel) > 0
        ]
        return _Befund(
            doppelt=bool(
                self._einzelne(text) & {e for satz in andere or [] for e in self._einzelne(satz.text)}
            ),
            mehrere=len(self._einzelne(text)) > 1,
            fehlt=tuple(w for w in soll if not wortschatz.kommt_vor(w, worte, sprache)),
            zu_lang=_einmal(
                w for w in uebrige if hoechstens and silben.zaehle(w, sprache) > hoechstens
            ),
            selten=_einmal(
                w
                for w in uebrige
                if not wortschatz.ist_gelaeufig(w, self.stufe.schwelle, sprache)
                and not any(wortschatz.passt(t, w, sprache) for t in self.themenwoerter)
            ),
            ausufernd=len(worte) > self.stufe.woerter_je_satz[1] * 1.5,
            median_zug=2 * len(stoerer) - len(inhalt) if richtung else 0,
            median_stoerer=_einmal(stoerer),
        )

    def _einzelne(self, text: str) -> set[tuple[str, ...]]:
        """Die Sätze einer Zeile als Wortfolgen - verlangt ist einer."""
        saetze = chunker.saetze(text, self.auftrag.sprache)
        return {tuple(w.lower() for w in wortschatz.woerter(satz)) for satz in saetze} - {()}

    def _uebungsstellen(self, worte: list[str]) -> set[int]:
        stellen: set[int] = set()
        for wort in self.vorgaben.uebungswoerter:
            stellen |= wortschatz.kommt_vor(wort, worte, self.auftrag.sprache)
        return stellen

    def _inhaltswoerter(self, worte: list[str]) -> list[str]:
        """Ohne die kleinen Wörter - sie sind fast alle einsilbig."""
        return [w for w in worte if not wortschatz.ist_kleines_wort(w, self.auftrag.sprache)]

    def _silben_im_text(self) -> list[int]:
        return [
            silben.zaehle(wort, self.auftrag.sprache)
            for satz in self.saetze
            for wort in self._inhaltswoerter(wortschatz.woerter(satz.text))
        ]

    def _richtung(self) -> int:
        """0: der Median stimmt. +1: die Wörter sind zu lang, -1: zu kurz."""
        ziel, zahlen = self.vorgaben.silben_median, self._silben_im_text()
        if not ziel or not zahlen:
            return 0
        median = statistics.median(zahlen)
        return (median > ziel) - (median < ziel)

    # ── Nachbessern ─────────────────────────────────────────────────────────

    def _bessere_nach(self) -> Iterator[Nachbessern]:
        for runde in range(1, RUNDEN + 1):
            richtung = self._richtung()
            self._teile_neu_zu()
            befunde = {
                satz.nummer: self._untersuche(satz.text, satz.soll, richtung, self.saetze[:platz])
                for platz, satz in enumerate(self.saetze)
            }
            offen = [s for s in self.saetze if befunde[s.nummer].schwere]
            if richtung:
                # Für den Median genügen die Sätze, die ihn am stärksten ziehen.
                ziehend = sorted(
                    (s for s in self.saetze if s not in offen and befunde[s.nummer].median_zug > 0),
                    key=lambda s: -befunde[s.nummer].median_zug,
                )
                offen += ziehend[: math.ceil(len(self.saetze) / 3)]
                offen.sort(key=lambda s: s.nummer)
            if not offen:
                return
            for anfang in range(0, len(offen), SAETZE_JE_BLOCK):
                yield Nachbessern(runde, RUNDEN, len(offen) - anfang)
                block = offen[anfang : anfang + SAETZE_JE_BLOCK]
                try:
                    antwort = "".join(self._frage(self._besserungsfrage(block, befunde), len(block)))
                except ValueError:
                    return  # Der Entwurf steht; ihn deshalb zu verwerfen, hülfe niemandem.
                for platz, neu in _zeilen(antwort, list(range(1, len(block) + 1))).items():
                    satz = block[platz - 1]
                    alt = befunde[satz.nummer]
                    andere = [s for s in self.saetze if s is not satz]
                    befund = self._untersuche(neu, satz.soll, richtung, andere)
                    if (befund.schwere, befund.median_zug) < (alt.schwere, alt.median_zug):
                        satz.text = neu

    def _teile_neu_zu(self) -> None:
        """Die Zuteilung an den Text anpassen, statt den Text an sie.

        Steht in einem Satz ein anderes Übungswort als sein eigenes, gilt
        dieses - außer es kommt schon zu oft vor. Ein Satz ohne Übungswort
        bekommt das bis dahin seltenste.
        """
        liste = self.vorgaben.uebungswoerter
        if not liste or len(self.saetze[0].soll) > 1:
            return
        sprache = self.auftrag.sprache
        vorhanden = {
            satz.nummer: [
                wort
                for wort in liste
                if wortschatz.kommt_vor(wort, wortschatz.woerter(satz.text), sprache)
            ]
            for satz in self.saetze
        }
        anteil = math.ceil(len(self.saetze) / len(liste))
        mal = dict.fromkeys(liste, 0)
        ohne = []
        for satz in self.saetze:
            # Das eigene zuerst, sonst das bisher seltenste der übrigen.
            passende = sorted(vorhanden[satz.nummer], key=lambda w: (w not in satz.soll, mal[w]))
            wahl = next((w for w in passende if mal[w] <= anteil), None)
            if wahl is None:
                ohne.append(satz)
            else:
                satz.soll = (wahl,)
                mal[wahl] += 1
        for satz in ohne:
            satz.soll = (min(liste, key=lambda w: mal[w]),)
            mal[satz.soll[0]] += 1
        # Wer noch gar nicht vorkommt, bekommt einen Satz des häufigsten Worts.
        for wort in [w for w in liste if not mal[w]]:
            haeufigstes = max(liste, key=lambda w: mal[w])
            if mal[haeufigstes] < 2:
                break
            satz = next(s for s in reversed(self.saetze) if s.soll == (haeufigstes,))
            satz.soll = (wort,)
            mal[haeufigstes] -= 1
            mal[wort] += 1

    def _besserungsfrage(self, block: list[_Satz], befunde: dict[int, _Befund]) -> str:
        # Je Satz eine Zeile, auch der Auftrag dazu: Ein Modell ahmt die Form
        # der Frage nach. Ab eins gezählt, denn so nummeriert es ohnehin.
        zeilen = [
            f"{platz}. „{satz.text}“ - {'; '.join(self._hinweise(satz, befunde[satz.nummer]))}"
            if satz.text
            else f"{platz}. (fehlt noch) - {'; '.join(self._hinweise(satz, befunde[satz.nummer]))}"
            for platz, satz in enumerate(block, start=1)
        ]
        return (
            f"{self._kopf()}\n"
            "Diese Sätze stammen aus einem längeren Text. Schreibe jeden neu, wie hinter ihm "
            "steht. Der Satz darf dabei ganz anders gebaut sein, muss aber zum Thema passen.\n\n"
            + "\n".join(zeilen)
            + f"\n\nAntworte mit genau {len(block)} nummerierten Zeilen, jede nur der neue Satz."
        )

    def _hinweise(self, satz: _Satz, befund: _Befund) -> list[str]:
        hinweise = []
        if befund.leer:
            hinweise.append("schreibe einen Satz zum Thema")
        if befund.doppelt:
            hinweise.append("steht schon im Text, schreibe etwas anderes zum Thema")
        if satz.soll:
            hinweise.append(f"der neue Satz enthält {_genannt(satz.soll)} in passender Form")
        if befund.zu_lang:
            hinweise.append(
                f"ersetze {_genannt(befund.zu_lang)} durch Wörter mit höchstens "
                f"{_silben(self.vorgaben.silben_max)}"
            )
        if befund.selten:
            hinweise.append(f"ersetze {_genannt(befund.selten)} durch einfachere Wörter")
        if befund.mehrere:
            hinweise.append("nur ein einziger Satz")
        if befund.ausufernd:
            hinweise.append(f"höchstens {self.stufe.woerter_je_satz[1]} Wörter")
        stoerer = [w for w in befund.median_stoerer if w not in befund.zu_lang]
        if stoerer and befund.median_zug > 0:
            hinweise.append(
                f"nimm statt {_genannt(stoerer)} möglichst Wörter mit "
                f"{_silben(self.vorgaben.silben_median)}"
            )
        return hinweise

    # ── Ergebnis ────────────────────────────────────────────────────────────

    def _als_text(self) -> str:
        bloecke = [
            " ".join(satz.text for satz in self.saetze[i : i + SAETZE_JE_BLOCK] if satz.text)
            for i in range(0, len(self.saetze), SAETZE_JE_BLOCK)
        ]
        return "\n\n".join(block for block in bloecke if block)

    def _bericht(self, fertige: list[_Satz]) -> Bericht:
        sprache = self.auftrag.sprache
        je_satz = [wortschatz.woerter(satz.text) for satz in fertige]
        befunde = [self._untersuche(satz.text, satz.soll) for satz in fertige]
        zahlen = self._silben_im_text()
        return Bericht(
            saetze=len(fertige),
            woerter=sum(len(worte) for worte in je_satz),
            silben_median=statistics.median(zahlen) if zahlen else None,
            silben_max=max((silben.zaehle(w, sprache) for ws in je_satz for w in ws), default=0),
            zu_lang=list(_einmal(w for b in befunde for w in b.zu_lang)),
            selten=list(_einmal(w for b in befunde for w in b.selten)),
            uebungswoerter={
                wort: sum(bool(wortschatz.kommt_vor(wort, worte, sprache)) for worte in je_satz)
                for wort in self.vorgaben.uebungswoerter
            },
            saetze_mit_uebungswort=sum(bool(self._uebungsstellen(worte)) for worte in je_satz),
        )


# Was „zwei Silben" heißt, versteht ein Modell am Beispiel besser als an der Zahl.
_BEISPIELE = {
    sprachen.DEUTSCH: {
        1: "„Brot“, „geht“ und „schön“",
        2: "„Garten“, „kochen“ und „sauber“",
        3: "„Kartoffel“, „einkaufen“ und „gemütlich“",
        4: "„Kartoffelbrei“, „vorbereiten“ und „wunderbare“",
    },
    sprachen.ENGLISCH: {
        1: "„bread“, „walk“ und „warm“",
        2: "„garden“, „water“ und „happy“",
        3: "„potato“, „remember“ und „beautiful“",
    },
}

_NUMMERIERT = re.compile(r"^\s*(\d+)\s*[.):\-]\s*(.+)$")


def _zeilen(antwort: str, erwartet: list[int]) -> dict[int, str]:
    """Die Sätze aus der Antwort, nach ihrer Nummer.

    Zählt das Modell anders - von eins statt weiter, oder gar nicht -, gilt
    die Reihenfolge.
    """
    zeilen = [z.strip() for z in re.sub(r"[*_#`]", "", antwort).splitlines() if z.strip()]
    nummeriert = [(int(t[1]), t[2]) for z in zeilen if (t := _NUMMERIERT.match(z))]
    if nummeriert and any(nummer in erwartet for nummer, _ in nummeriert) and (
        nummeriert[0][0] >= erwartet[0]
    ):
        paare = [(nummer, text) for nummer, text in nummeriert if nummer in erwartet]
    else:
        paare = list(zip(erwartet, [text for _, text in nummeriert] or zeilen, strict=False))
    ergebnis = {}
    for nummer, text in paare:
        text = _saeubere(text)
        if len(wortschatz.woerter(text)) >= 2:
            ergebnis.setdefault(nummer, text)
    return ergebnis


def _saeubere(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 1 and text[0] in "„“\"»" and text[-1] in "“”\"«":
        text = text[1:-1].strip()
    return text if text.endswith((".", "!", "?", "…", "“", "”", '"')) else f"{text}."


def _genannt(worte: tuple[str, ...] | list[str]) -> str:
    return ", ".join(f"„{wort}“" for wort in worte)


def _silben(zahl: int | None) -> str:
    return f"{zahl} {'Silbe' if zahl == 1 else 'Silben'}"


def _einmal(worte: Iterator[str] | list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(worte))

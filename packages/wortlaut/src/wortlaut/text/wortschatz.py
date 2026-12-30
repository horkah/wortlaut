"""Wie geläufig ein Wort ist, und ob es in einem Satz vorkommt.

**Geläufig** misst die Häufigkeit im Sprachgebrauch (Paket `wordfreq`,
Zipf-Skala: 3 heißt einmal je Million Wörter, 6 tausendmal). Häufig ist nicht
dasselbe wie leicht, deshalb wird es von beiden Seiten ergänzt: Leichte Wörter,
die selten geschrieben werden, stehen in `alltagswoerter.txt`; und häufige, die
nicht leicht sind („Verordnung"), hält die Anweisung ans Sprachmodell fern.
Damit das Seltene nicht am Bau des Wortes hängt, zählen gebeugte Formen wie ihre
Grundform und Zusammensetzungen wie ihre Teile.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path

from .. import sprachen

_WORT = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")


@dataclass(frozen=True)
class Stufe:
    """Eine Stufe des Wortschatzes: das Maß und was das Sprachmodell dazu hört."""

    schwelle: float  # Zipf-Wert, ab dem ein Wort dazugehört
    anweisung: str
    woerter_je_satz: tuple[int, int]


FREI = "frei"

# Die Schwellen entsprechen im Deutschen grob den 36.000, 14.000 und 8.000
# häufigsten Wortformen.
STUFEN: dict[str, Stufe] = {
    FREI: Stufe(0.0, "Verwende geläufige Wörter.", (7, 13)),
    "alltag": Stufe(
        3.0,
        "Verwende nur Wörter, die im Alltag jeder kennt. Keine Fachwörter.",
        (6, 12),
    ),
    "einfach": Stufe(
        3.6,
        "Verwende nur einfache Wörter aus dem täglichen Leben, wie in einem Gespräch am "
        "Küchentisch. Keine Fachwörter, keine Fremdwörter, keine Schriftsprache. Einfache "
        "Hauptsätze.",
        (5, 10),
    ),
    "sehr_einfach": Stufe(
        3.9,
        "Verwende nur ganz einfache Wörter, die auch ein Kind in der ersten Klasse kennt. "
        "Kurze Hauptsätze ohne Nebensatz.",
        (4, 8),
    ),
}

_HOECHSTE_HAEUFIGKEIT = 8.0

# Die kleinen Wörter. Sie machen jeden zweiten Platz im Satz aus und sind fast
# alle einsilbig; über sie gemessen, sagte ein Median nichts über den Text.
_KLEINE_WOERTER: dict[str, frozenset[str]] = {
    sprachen.DEUTSCH: frozenset(
        """
        der die das den dem des ein eine einen einem einer eines kein keine keinen keinem
        keiner keines ich du er sie es wir ihr mich dich sich uns euch ihn ihm ihnen mir dir
        mein meine meinen meinem meiner meines dein deine deinen deinem deiner deines sein
        seine seinen seinem seiner seines ihre ihren ihrem ihrer ihres unser unsere unseren
        unserem unserer unseres euer eure euren eurem eurer dieser diese dieses diesen diesem
        jeder jede jedes jeden jedem jener jene jenes welcher welche welches welchen welchem
        man wer wen wem was wo wie wann warum wohin woher und oder aber denn doch sondern
        dass weil wenn als ob damit bevor nachdem während obwohl bis seit sobald solange
        in im ins an am ans auf aufs aus bei beim mit nach vor zu zum zur von vom für um
        durch über unter neben zwischen hinter gegen ohne wegen trotz ab entlang
        nicht nur auch noch schon so sehr da dann hier dort nun jetzt mal ja nein etwa eben
        halt gar ganz immer wieder dabei dazu davon daran darauf darin darüber dafür danach
        bin bist ist sind seid war warst waren wart gewesen habe hab hast hat haben habt hatte
        hattest hatten werde wirst wird werden wurde wurden worden kann kannst können konnte
        konnten muss musst müssen musste mussten will willst wollen wollte wollten soll sollst
        sollen sollte sollten darf darfst dürfen durfte durften mag magst mögen möchte möchten
        würde würden wäre wären hätte hätten
        """.split()
    ),
    sprachen.ENGLISCH: frozenset(
        """
        the a an this that these those i you he she it we they me him her us them my your his
        its our their mine yours hers ours theirs who whom whose which what where when why how
        and or but nor so yet if because although while until since unless than as in on at to
        of for from with by about into onto over under between behind through against without
        after before during up down out off not no yes only also too very just then there here
        now again am is are was were be been being have has had having do does did done will
        would shall should can could may might must some any all each every
        """.split()
    ),
}

# Womit ein deutsches Wort gebeugt wird - für „kaufst" zu „kaufen".
_ENDUNGEN = {
    sprachen.DEUTSCH: (
        "", "e", "n", "s", "t", "en", "er", "es", "em", "st", "te", "et", "ern", "est", "ten",
        "tet", "test", "nen", "in", "innen", "sten", "ste", "eren", "ere",
    ),
    sprachen.ENGLISCH: ("", "s", "es", "d", "ed", "ing", "er", "est", "ly"),
}  # fmt: skip
# Vorsilben, die im Hauptsatz ans Ende rücken: „einkaufen" - „kaufe … ein".
_TRENNBAR = re.compile(
    r"(ab|an|auf|aus|bei|ein|fest|her|hin|los|mit|nach|vor|weg|weiter|zu|zurück|um)(\w{3,}n)$"
)
_UMLAUTE = str.maketrans("äöü", "aou")
_FUGEN = ("", "s", "n", "en", "es", "er")


def woerter(text: str) -> list[str]:
    return _WORT.findall(text)


def ist_kleines_wort(wort: str, sprache: str) -> bool:
    return wort.lower() in _KLEINE_WOERTER.get(sprachen.normiere(sprache), frozenset())


def _staemme(klein: str, sprache: str) -> set[str]:
    """Was vom Wort bleibt, wenn eine Endung fehlt - mindestens drei Zeichen."""
    endungen = _ENDUNGEN.get(sprache, ("",))
    return {
        klein[: len(klein) - len(e)] for e in endungen if klein.endswith(e) and len(klein) - len(e) >= 3
    }


@cache
def _alltagswoerter() -> frozenset[str]:
    zeilen = (Path(__file__).parent / "alltagswoerter.txt").read_text(encoding="utf-8").splitlines()
    return frozenset(
        wort.lower().translate(_UMLAUTE)
        for zeile in zeilen
        if not zeile.startswith("#")
        for wort in zeile.split()
    )


def _formen(wort: str, sprache: str) -> set[str]:
    """Das Wort und was seine Grundform sein könnte: „kochst" - „kochen"."""
    klein = wort.lower()
    formen = {klein}
    for stamm in _staemme(klein, sprache):
        # Ein kurzer Rest ist kein Stamm mehr, sondern ein anderes Wort.
        if len(stamm) >= 4 or stamm == klein:
            formen |= {stamm, stamm + "e"}
            if sprache == sprachen.DEUTSCH:
                formen.add(stamm + "en")
    if sprache == sprachen.DEUTSCH:
        formen |= {form.translate(_UMLAUTE) for form in formen}
    return formen


@lru_cache(maxsize=50_000)
def haeufigkeit(wort: str, sprache: str) -> float:
    """Der Zipf-Wert der geläufigsten Form dieses Wortes. Alltagswörter haben
    den höchsten."""
    from wordfreq import zipf_frequency

    sprache = sprachen.normiere(sprache)
    formen = _formen(wort, sprache)
    if sprache == sprachen.DEUTSCH and formen & _alltagswoerter():
        return _HOECHSTE_HAEUFIGKEIT
    return max(zipf_frequency(form, sprache) for form in formen)


@lru_cache(maxsize=50_000)
def ist_gelaeufig(wort: str, schwelle: float, sprache: str) -> bool:
    if schwelle <= 0:
        return True
    sprache = sprachen.normiere(sprache)
    if any(haeufigkeit(teil, sprache) < schwelle for teil in re.split(r"[-'’]", wort) if teil):
        return sprache == sprachen.DEUTSCH and _aus_gelaeufigen_teilen(wort.lower(), schwelle)
    return True


def _aus_gelaeufigen_teilen(klein: str, schwelle: float) -> bool:
    """„Zahnbürste" ist so geläufig wie „Zahn" und „Bürste"."""
    for stelle in range(3, len(klein) - 2):
        hinten = klein[stelle:]
        if not _ist_teil(hinten, schwelle):
            continue
        for fuge in _FUGEN:
            vorn = klein[: stelle - len(fuge)] if klein[:stelle].endswith(fuge) else ""
            if len(vorn) >= 3 and (_ist_teil(vorn, schwelle) or _aus_gelaeufigen_teilen(vorn, schwelle)):
                return True
    return False


def _ist_teil(teil: str, schwelle: float) -> bool:
    # Kurze Stücke sind schnell ein Zufallstreffer („tat", „ion"); sie müssen
    # häufiger sein.
    mindestens = {3: 4.3, 4: 3.6}.get(len(teil), 0.0)
    return haeufigkeit(teil, sprachen.DEUTSCH) >= max(schwelle, mindestens)


def passt(gesucht: str, wort: str, sprache: str) -> bool:
    """Ob `wort` das gesuchte ist, auch gebeugt: „Apfel" - „Äpfel", „Apfels".

    Unregelmäßige Formen („gehen" - „ging") gehören nicht dazu.
    """
    a, b = gesucht.lower(), wort.lower()
    if a == b:
        return True
    if len(a) < 3:  # „Ei" ist nicht „Eis"
        return b == a + "er"
    sprache = sprachen.normiere(sprache)
    if sprache == sprachen.DEUTSCH:
        a, b = a.translate(_UMLAUTE), b.translate(_UMLAUTE)
    # Der Grundform fehlt höchstens „-e", „-n" oder „-en"; der Rest ist der Stamm.
    grund = [a]
    if sprache == sprachen.DEUTSCH:
        grund += [a[: -len(e)] for e in ("en", "n", "e") if a.endswith(e) and len(a) - len(e) >= 3]
    elif a.endswith("e") and len(a) > 3:
        grund.append(a[:-1])
    endungen = _ENDUNGEN.get(sprache, ("",))
    return any(b.startswith(g) and b[len(g) :] in endungen for g in grund)


def kommt_vor(gesucht: str, satz: list[str], sprache: str) -> set[int]:
    """An welchen Stellen das Gesuchte im Satz steht. Mehrere Wörter („Guten
    Tag") müssen aufeinander folgen."""
    teile = woerter(gesucht)
    if not teile:
        return set()
    treffer: set[int] = set()
    for anfang in range(len(satz) - len(teile) + 1):
        if all(passt(t, satz[anfang + i], sprache) for i, t in enumerate(teile)):
            treffer.update(range(anfang, anfang + len(teile)))
    if not treffer and len(teile) == 1 and sprachen.normiere(sprache) == sprachen.DEUTSCH:
        treffer = _getrennt(teile[0].lower(), satz)
    return treffer


def _getrennt(gesucht: str, satz: list[str]) -> set[int]:
    """„einkaufen" in „Wir kaufen heute ein" - die Vorsilbe steht am Satzende."""
    teile = _TRENNBAR.match(gesucht)
    if not teile or not satz or satz[-1].lower() != teile[1]:
        return set()
    verb = next((i for i, w in enumerate(satz) if passt(teile[2], w, sprachen.DEUTSCH)), None)
    return set() if verb is None else {verb, len(satz) - 1}

"""Textquelle „LLM": Thema und Altersspanne → Vorlesetext.

Je Anbieter eine Funktion in `_ANBIETER`, die eine Antwort in Stücken liefert.
`stroeme_text()` und `erzeuge_text()` schreiben damit einen freien Text;
Texte nach Vorgabe - Wortschatz, Silben, Übungswörter - schreibt
`uebungstext.py` über dieselbe `verbindung()`.
Den Server verlassen nur Thema, Altersspanne und diese Vorgaben, nie Stimm-
oder Personendaten; ohne `WORTLAUT_LLM_PROVIDER` ist die Quelle aus.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from .. import sprachen

# Die Anweisung ist deutsch, der Text entsteht in der Sprache des Profils.
def systemanweisung(sprache: str) -> str:
    return (
        f"Du schreibst Vorlesetexte für Sprachaufnahmen in dieser Sprache: "
        f"{sprachen.name(sprache)}. Schreibe ausschließlich in dieser Sprache. "
        "Antworte ausschließlich mit dem Text selbst: Fließtext in ganzen Sätzen, "
        "keine Überschriften, keine Aufzählungen, keine Formatierung, keine Anrede "
        "und keine Erklärung deiner Antwort. Verwende geläufige Wörter und Sätze von "
        "höchstens etwa zwanzig Wörtern, damit der Text gut sprechbar ist."
    )


@dataclass(frozen=True)
class Auftrag:
    """Die Parameter, die später zur Nachvollziehbarkeit gespeichert werden."""

    thema: str
    altersspanne: str  # z. B. „8-12" oder „Erwachsene"
    umfang: int  # ungefähre Wortzahl
    # In welcher Sprache geschrieben werden soll - die des Profils.
    sprache: str = sprachen.VORGABE


# Anweisung, Frage, höchstens so viele Token → die Antwort in Stücken.
Frage = Callable[[str, str, int], Iterator[str]]


def verbindung(*, anbieter: str, api_schluessel: str, modell: str, basis_url: str = "") -> Frage:
    """Der Weg zum Sprachmodell, als Funktion zum Fragen.

    Wirft `ValueError` bei fehlender oder unbekannter Einstellung sofort, nicht
    erst bei der ersten Frage - so lässt sich das vorab als Fehler beantworten.
    Fehler unterwegs kommen beim Durchlaufen der Antwort, ebenfalls als
    `ValueError`. Ob ein Schlüssel nötig ist, entscheidet der Anbieter selbst:
    „anthropic" verlangt einen, „openai" (Ollama & Verwandte) kommt lokal ohne aus.
    """
    if not anbieter:
        raise ValueError("Keine Textquelle konfiguriert (WORTLAUT_LLM_PROVIDER ist leer).")
    if anbieter not in _ANBIETER:
        raise ValueError(f"Unbekannter LLM-Anbieter: {anbieter!r}")
    return _ANBIETER[anbieter](api_schluessel=api_schluessel, modell=modell, basis_url=basis_url)


def stroeme_text(
    auftrag: Auftrag,
    *,
    anbieter: str,
    api_schluessel: str,
    modell: str,
    basis_url: str = "",
) -> Iterator[str]:
    """Der Vorlesetext in Stücken, so wie das Modell ihn schreibt.

    Fehler wie bei `verbindung()`.
    """
    frage = verbindung(
        anbieter=anbieter, api_schluessel=api_schluessel, modell=modell, basis_url=basis_url
    )
    # Ollama deckelt sonst früh; großzügig am Umfang bemessen.
    return frage(
        systemanweisung(auftrag.sprache), _nutzeranweisung(auftrag), max(512, auftrag.umfang * 4)
    )


def erzeuge_text(
    auftrag: Auftrag,
    *,
    anbieter: str,
    api_schluessel: str,
    modell: str,
    basis_url: str = "",
) -> str:
    """Der ganze Vorlesetext auf einmal - `stroeme_text()` zusammengesetzt."""
    return "".join(
        stroeme_text(
            auftrag,
            anbieter=anbieter,
            api_schluessel=api_schluessel,
            modell=modell,
            basis_url=basis_url,
        )
    ).strip()


def _nutzeranweisung(auftrag: Auftrag) -> str:
    return (
        f"Thema: {auftrag.thema}\n"
        f"Zielgruppe (Alter): {auftrag.altersspanne}\n"
        f"Umfang: etwa {auftrag.umfang} Wörter"
    )


def _openai(*, api_schluessel: str, modell: str, basis_url: str) -> Frage:
    """Jeder Anbieter mit OpenAI-kompatibler Schnittstelle - dieselbe Funktion
    für Ollama (lokal), Groq, Gemini oder Mistral; sie unterscheiden sich nur
    in `basis_url` und (außer Ollama) im Schlüssel.
    """
    if not basis_url:
        raise ValueError("WORTLAUT_LLM_BASE_URL fehlt (z. B. http://ollama:11434/v1).")

    def frage(anweisung: str, nutzer: str, max_token: int) -> Iterator[str]:
        return _openai_stuecke(
            anweisung,
            nutzer,
            max_token,
            api_schluessel=api_schluessel,
            modell=modell,
            basis_url=basis_url,
        )

    return frage


def _openai_stuecke(
    anweisung: str, nutzer: str, max_token: int, *, api_schluessel: str, modell: str, basis_url: str
) -> Iterator[str]:
    import httpx

    url = f"{basis_url.rstrip('/')}/chat/completions"
    kopf = {"Authorization": f"Bearer {api_schluessel}"} if api_schluessel else {}
    rumpf = {
        "model": modell,
        "messages": [
            {"role": "system", "content": anweisung},
            {"role": "user", "content": nutzer},
        ],
        "max_tokens": max_token,
        # Denkende Modelle wie gemma4 verbrauchen sonst einen wechselnd großen
        # Teil von `max_tokens` fürs Nachdenken, und der Text bricht ab.
        "reasoning_effort": "none",
        "stream": True,
    }

    def oeffne():
        # Beim ersten Aufruf lädt ein lokales Modell erst in den Speicher;
        # so lange kommt kein Stück.
        return httpx.stream("POST", url, headers=kopf, json=rumpf, timeout=300)

    try:
        with oeffne() as antwort:
            if antwort.status_code == 400:
                antwort.read()
            # Wer `reasoning_effort` nicht kennt, weist die Anfrage ab; dann
            # ohne, ein Modell ohne Nachdenken braucht es nicht.
            abgewiesen = antwort.status_code == 400 and "reasoning" in antwort.text.lower()
            if not abgewiesen:
                yield from _openai_lies(antwort)
                return
        del rumpf["reasoning_effort"]
        with oeffne() as antwort:
            yield from _openai_lies(antwort)
    except httpx.HTTPError as fehler:
        raise ValueError(f"Textquelle nicht erreichbar: {fehler}") from fehler


def _openai_lies(antwort) -> Iterator[str]:
    import json

    if antwort.status_code != 200:
        antwort.read()
        raise ValueError(f"Textquelle antwortete mit {antwort.status_code}: {antwort.text[:200]}")
    geschrieben = False
    ende = None
    # Server-Sent Events: je Zeile `data: {…}`, am Ende `data: [DONE]`.
    for zeile in antwort.iter_lines():
        if not zeile.startswith("data:"):
            continue
        inhalt = zeile[len("data:") :].strip()
        if inhalt == "[DONE]":
            break
        try:
            wahl = json.loads(inhalt)["choices"][0]
            stueck = wahl["delta"].get("content")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as fehler:
            raise ValueError(f"Unerwartete Antwort der Textquelle: {inhalt[:200]}") from fehler
        ende = wahl.get("finish_reason") or ende
        if stueck:
            geschrieben = True
            yield stueck
    # Ein abgeschnittener Text wäre als Vorlage unbrauchbar: Der letzte Satz
    # hörte mitten im Wort auf.
    if ende == "length":
        raise ValueError(
            "Das Sprachmodell hat vor dem Ende des Textes aufgehört. "
            "Bitte noch einmal oder mit kleinerem Umfang."
        )
    if not geschrieben:
        raise ValueError("Das Sprachmodell hat keinen Text geschrieben.")


def _anthropic(*, api_schluessel: str, modell: str, basis_url: str = "") -> Frage:
    # `basis_url` ungenutzt - alle Adapter teilen eine Signatur.
    if not api_schluessel:
        raise ValueError("WORTLAUT_LLM_API_KEY fehlt.")

    def frage(anweisung: str, nutzer: str, max_token: int) -> Iterator[str]:
        return _anthropic_stuecke(anweisung, nutzer, api_schluessel=api_schluessel, modell=modell)

    return frage


def _anthropic_stuecke(
    anweisung: str, nutzer: str, *, api_schluessel: str, modell: str
) -> Iterator[str]:
    import anthropic

    klient = anthropic.Anthropic(api_key=api_schluessel)
    with klient.messages.stream(
        model=modell,
        # Großzügig bemessen: bei aktuellen Modellen zählt auch das Nachdenken
        # gegen dieses Budget, und ein abgeschnittener Text wäre unbrauchbar.
        # Deshalb gilt hier nicht das `max_token` der Frage.
        max_tokens=8000,
        system=anweisung,
        # Niedriger Aufwand genügt: Text schreiben ist keine Denksportaufgabe,
        # und die Antwort soll schnell da sein.
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": nutzer}],
    ) as strom:
        # Absätze zwischen Textblöcken wie beim Zusammensetzen ohne Strom.
        erster_block = True
        for ereignis in strom:
            if ereignis.type == "content_block_start" and ereignis.content_block.type == "text":
                if not erster_block:
                    yield "\n\n"
                erster_block = False
            elif ereignis.type == "content_block_delta" and ereignis.delta.type == "text_delta":
                yield ereignis.delta.text
        if strom.get_final_message().stop_reason == "refusal":
            raise ValueError("Das Sprachmodell hat die Anfrage abgelehnt. Bitte Thema ändern.")


_ANBIETER = {"anthropic": _anthropic, "openai": _openai}

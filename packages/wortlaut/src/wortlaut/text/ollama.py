"""Was Ollama über ein Modell sagt: ob es da ist, ob es geladen ist, wie lange
das Laden dauert.

Ein lokales Modell lädt beim ersten Aufruf nach einer Pause erst in die Karte -
eine halbe Minute und mehr, in der sonst nichts zu sehen wäre. Mit diesen
Angaben kann die Oberfläche vorher sagen, dass es dauert, und währenddessen,
wie lange noch.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

# Was das Laden dauert, solange es auf diesem Server noch nicht gemessen wurde.
# Gemessen auf einer RTX 2080 Ti, Modelle auf der langsamen Platte:
# `gemma4:e2b` 39 s, `gemma4:e4b-it-qat` 32 s. Danach gilt die letzte Messung.
VORGABE_LADEZEIT_S = 40.0

# Eine Auskunft, kein Auftrag: Antwortet Ollama nicht sofort, gilt es als fort.
_AUSKUNFT_TIMEOUT_S = 2.0

_gemessen: dict[str, float] = {}
_sperre = threading.Lock()


@dataclass(frozen=True)
class Modellzustand:
    modell: str
    # Liegt es schon in der Karte? Dann antwortet es in Sekundenbruchteilen.
    geladen: bool
    # Was das Laden voraussichtlich dauert, falls es nicht geladen ist.
    ladezeit_s: int


def wurzel(basis_url: str) -> str:
    """`http://ollama:11434/v1` → `http://ollama:11434` - die eigene
    Schnittstelle liegt neben der OpenAI-kompatiblen."""
    url = basis_url.rstrip("/")
    return url[: -len("/v1")] if url.endswith("/v1") else url


def _vollname(modell: str) -> str:
    """Ollama führt `gemma4` als `gemma4:latest`."""
    return modell if ":" in modell else f"{modell}:latest"


def ladezeit(modell: str) -> float:
    with _sperre:
        return _gemessen.get(_vollname(modell), VORGABE_LADEZEIT_S)


def merke_ladezeit(modell: str, sekunden: float) -> None:
    """Eine gemessene Ladezeit für die nächste Vorhersage behalten.

    Unter einer Sekunde war das Modell schon geladen; das ist keine Ladezeit.
    """
    if sekunden >= 1:
        with _sperre:
            _gemessen[_vollname(modell)] = sekunden


def _namen(url: str) -> set[str] | None:
    import httpx

    try:
        antwort = httpx.get(url, timeout=_AUSKUNFT_TIMEOUT_S)
        antwort.raise_for_status()
        return {eintrag["name"] for eintrag in antwort.json().get("models", [])}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def zustand(basis_url: str, modell: str) -> Modellzustand | None:
    """Wie es um `modell` steht - `None`, wenn Ollama nicht antwortet oder das
    Modell nicht kennt. Dann gibt es den Weg nicht."""
    if not basis_url or not modell:
        return None
    vorhanden = _namen(f"{wurzel(basis_url)}/api/tags")
    if vorhanden is None or _vollname(modell) not in vorhanden:
        return None
    geladen = _namen(f"{wurzel(basis_url)}/api/ps") or set()
    return Modellzustand(
        modell=modell,
        geladen=_vollname(modell) in geladen,
        ladezeit_s=round(ladezeit(modell)),
    )

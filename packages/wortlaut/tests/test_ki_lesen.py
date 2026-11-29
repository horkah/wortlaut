"""Lesen mit KI und was Ollama über seine Modelle sagt - ohne Ollama.

Wie gut das Modell liest, steht in `tests/ocr_fotos/BEFUND.md` und wird mit
`tests/ocr_fotos/messen.py` gemessen, nicht hier.
"""

from __future__ import annotations

import httpx
import pytest
from wortlaut.text import ki_lesen, ollama


@pytest.fixture(autouse=True)
def _ohne_messungen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ollama, "_gemessen", {})


class TestWurzel:
    def test_die_openai_schnittstelle_liegt_unter_v1(self) -> None:
        # Dieselbe Variable wie für die Textquelle soll genügen.
        assert ollama.wurzel("http://ollama:11434/v1") == "http://ollama:11434"
        assert ollama.wurzel("http://ollama:11434/v1/") == "http://ollama:11434"

    def test_ohne_v1_bleibt_sie_stehen(self) -> None:
        assert ollama.wurzel("http://ollama:11434") == "http://ollama:11434"


class TestLadezeit:
    def test_ungemessen_gilt_die_vorgabe(self) -> None:
        assert ollama.ladezeit("gemma4:e2b") == ollama.VORGABE_LADEZEIT_S

    def test_die_letzte_messung_gilt(self) -> None:
        ollama.merke_ladezeit("gemma4:e2b", 31.5)
        assert ollama.ladezeit("gemma4:e2b") == 31.5

    def test_ein_geladenes_modell_ist_keine_messung(self) -> None:
        # Eine halbe Sekunde hieß: Es lag schon in der Karte.
        ollama.merke_ladezeit("gemma4:e2b", 0.3)
        assert ollama.ladezeit("gemma4:e2b") == ollama.VORGABE_LADEZEIT_S

    def test_ohne_kennzeichen_ist_es_latest(self) -> None:
        ollama.merke_ladezeit("gemma4", 12)
        assert ollama.ladezeit("gemma4:latest") == 12


class TestZustand:
    def _ollama(self, monkeypatch: pytest.MonkeyPatch, tags: list[str], ps: list[str]) -> None:
        def hole(url: str, **_: object) -> httpx.Response:
            namen = tags if url.endswith("/api/tags") else ps
            return httpx.Response(
                200,
                json={"models": [{"name": n} for n in namen]},
                request=httpx.Request("GET", url),
            )

        monkeypatch.setattr(httpx, "get", hole)

    def test_geladen(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._ollama(monkeypatch, ["gemma4:e2b"], ["gemma4:e2b"])
        stand = ollama.zustand("http://ollama:11434", "gemma4:e2b")
        assert stand is not None and stand.geladen

    def test_nicht_geladen_mit_vorhersage(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._ollama(monkeypatch, ["gemma4:e2b"], [])
        ollama.merke_ladezeit("gemma4:e2b", 38.6)
        stand = ollama.zustand("http://ollama:11434/v1", "gemma4:e2b")
        assert stand == ollama.Modellzustand("gemma4:e2b", geladen=False, ladezeit_s=39)

    def test_ein_unbekanntes_modell_gibt_es_nicht(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Nicht gezogen heißt: Der Weg wird gar nicht erst angeboten.
        self._ollama(monkeypatch, ["gemma2:9b"], [])
        assert ollama.zustand("http://ollama:11434", "gemma4:e2b") is None

    def test_ohne_ollama_gibt_es_keinen_zustand(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def weg(url: str, **_: object) -> httpx.Response:
            raise httpx.ConnectError("weg")

        monkeypatch.setattr(httpx, "get", weg)
        assert ollama.zustand("http://ollama:11434", "gemma4:e2b") is None

    def test_leer_eingestellt_fragt_niemanden(self) -> None:
        assert ollama.zustand("http://ollama:11434", "") is None
        assert ollama.zustand("", "gemma4:e2b") is None


class TestBereinigen:
    def test_symbolbeschreibungen_fallen_weg(self) -> None:
        # So schrieb `gemma4:e4b` die Symbole einer Visitenkarte ab.
        text = "@c.meier\n[Facebook Icon] [Instagram Icon] [YouTube Icon]\nwww.meier.com"
        assert ki_lesen.bereinige(text) == "@c.meier\n\nwww.meier.com"

    def test_eckige_klammern_ohne_symbol_bleiben(self) -> None:
        assert ki_lesen.bereinige("Seite [3] von 5") == "Seite [3] von 5"

    def test_ein_codezaun_faellt_weg(self) -> None:
        assert ki_lesen.bereinige("```text\nHallo Welt\n```") == "Hallo Welt"

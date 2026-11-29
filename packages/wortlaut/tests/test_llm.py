"""Die Textquelle „LLM" - Auswahl des Anbieters und der Weg nach draußen.

Ohne Netz: Der einzige Punkt, an dem diese Datei die Maschine verlässt, ist
`httpx.stream`, und der wird hier ersetzt. Geprüft wird, was der Adapter
verschickt und was er aus einer Antwort macht - besonders aus einer kaputten.
Ein Modell, das nicht antwortet, ist im Betrieb der Normalfall (Container aus,
Modell nicht geladen), und die Meldung muss dann sagen, wo man nachsehen soll.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from wortlaut import sprachen
from wortlaut.text import llm

AUFTRAG = llm.Auftrag(thema="Ein Tag am Meer", altersspanne="Erwachsene", umfang=60)


class FakeStrom:
    """So viel von einem `httpx.stream(...)`, wie der Adapter anfasst."""

    def __init__(self, status_code: int = 200, zeilen: list[str] | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._zeilen = zeilen or []
        self.text = text

    def __enter__(self) -> FakeStrom:
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def read(self) -> bytes:
        return self.text.encode()

    def iter_lines(self) -> Any:
        return iter(self._zeilen)


def ereignis(daten: Any) -> str:
    return f"data: {json.dumps(daten)}"


def strom_mit(*stuecke: str) -> FakeStrom:
    """Eine geglückte Antwort, Stück für Stück wie von Ollama."""
    return FakeStrom(
        zeilen=[
            *(ereignis({"choices": [{"delta": {"content": stueck}}]}) for stueck in stuecke),
            "",
            ereignis({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
            "data: [DONE]",
        ]
    )


def antwort_mit(inhalt: str) -> FakeStrom:
    return strom_mit(inhalt)


def fake_stream(antwort: FakeStrom, gesehen: dict[str, Any] | None = None) -> Any:
    def stream(methode: str, url: str, **kwargs: Any) -> FakeStrom:
        if gesehen is not None:
            gesehen.update(methode=methode, url=url, **kwargs)
        return antwort

    return stream


class TestAnbieterwahl:
    def test_ohne_anbieter_nennt_die_variable(self) -> None:
        # Die Meldung landet als 400 im Frontend; sie muss sagen, was fehlt.
        with pytest.raises(ValueError, match="WORTLAUT_LLM_PROVIDER"):
            llm.erzeuge_text(AUFTRAG, anbieter="", api_schluessel="k", modell="m")

    def test_unbekannter_anbieter(self) -> None:
        with pytest.raises(ValueError, match="Unbekannter LLM-Anbieter"):
            llm.erzeuge_text(AUFTRAG, anbieter="gibtsnicht", api_schluessel="k", modell="m")

    def test_anthropic_verlangt_einen_schluessel(self) -> None:
        with pytest.raises(ValueError, match="WORTLAUT_LLM_API_KEY"):
            llm.erzeuge_text(AUFTRAG, anbieter="anthropic", api_schluessel="", modell="m")

    def test_openai_kommt_ohne_schluessel_aus(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Der ganze Sinn des lokalen Ollama: kein Schlüssel, keine Rechnung.
        monkeypatch.setattr(httpx, "stream", fake_stream(antwort_mit("Ein Satz.")))
        text = llm.erzeuge_text(
            AUFTRAG,
            anbieter="openai",
            api_schluessel="",
            modell="gemma2:9b",
            basis_url="http://ollama:11434/v1",
        )
        assert text == "Ein Satz."

    def test_openai_ohne_adresse(self) -> None:
        with pytest.raises(ValueError, match="WORTLAUT_LLM_BASE_URL"):
            llm.erzeuge_text(AUFTRAG, anbieter="openai", api_schluessel="", modell="m")


class TestSprache:
    """Ein englisches Profil bekommt englische Vorlagen."""

    def test_die_anweisung_nennt_die_sprache(self) -> None:
        # Sonst schriebe das Modell deutsch, und jemand läse Sätze vor, die
        # nicht seine sind.
        assert sprachen.name("en") in llm.systemanweisung("en")
        assert sprachen.name("de") in llm.systemanweisung("de")

    def test_ohne_angabe_gilt_die_vorgabe(self) -> None:
        auftrag = llm.Auftrag(thema="Meer", altersspanne="Erwachsene", umfang=60)
        assert auftrag.sprache == sprachen.VORGABE


class TestOpenAiAdapter:
    def test_schickt_auftrag_und_systemanweisung(self, monkeypatch: pytest.MonkeyPatch) -> None:
        gesehen: dict[str, Any] = {}
        monkeypatch.setattr(httpx, "stream", fake_stream(antwort_mit("Text."), gesehen))
        llm.erzeuge_text(
            AUFTRAG,
            anbieter="openai",
            api_schluessel="",
            modell="gemma2:9b",
            basis_url="http://ollama:11434/v1/",  # mit Schrägstrich am Ende
        )

        # Der Schrägstrich darf sich nicht verdoppeln.
        assert gesehen["url"] == "http://ollama:11434/v1/chat/completions"
        rumpf = gesehen["json"]
        assert gesehen["methode"] == "POST"
        assert rumpf["model"] == "gemma2:9b"
        assert rumpf["stream"] is True
        assert rumpf["messages"][0]["role"] == "system"
        assert rumpf["messages"][0]["content"] == llm.systemanweisung(sprachen.VORGABE)
        # Thema, Zielgruppe und Umfang müssen beim Modell ankommen.
        nutzer = rumpf["messages"][1]["content"]
        assert "Ein Tag am Meer" in nutzer
        assert "Erwachsene" in nutzer
        assert "60" in nutzer

    def test_ohne_schluessel_keine_leere_kopfzeile(self, monkeypatch: pytest.MonkeyPatch) -> None:
        gesehen: dict[str, Any] = {}
        monkeypatch.setattr(httpx, "stream", fake_stream(antwort_mit("T."), gesehen))
        llm.erzeuge_text(
            AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
        )
        # Ein „Authorization: Bearer " ohne Wert weisen manche Anbieter ab.
        assert gesehen["headers"] == {}

    def test_mit_schluessel_wird_er_mitgeschickt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        gesehen: dict[str, Any] = {}
        monkeypatch.setattr(httpx, "stream", fake_stream(antwort_mit("T."), gesehen))
        llm.erzeuge_text(
            AUFTRAG, anbieter="openai", api_schluessel="geheim", modell="m", basis_url="http://x/v1"
        )
        assert gesehen["headers"] == {"Authorization": "Bearer geheim"}

    def test_raum_am_rand_faellt_weg(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(httpx, "stream", fake_stream(antwort_mit("\n\n  Ein Satz.  \n")))
        text = llm.erzeuge_text(
            AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
        )
        assert text == "Ein Satz."


class TestStrom:
    def test_liefert_die_stuecke_der_reihe_nach(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Was die Oberfläche mitzählt: jedes Stück, sobald es da ist.
        monkeypatch.setattr(httpx, "stream", fake_stream(strom_mit("Ein ", "Tag ", "am Meer.")))
        stuecke = list(
            llm.stroeme_text(
                AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
            )
        )
        assert stuecke == ["Ein ", "Tag ", "am Meer."]

    def test_fehlende_einstellung_schon_beim_aufruf(self) -> None:
        # Vor dem ersten Stück - sonst stünde der Fehler erst im laufenden Strom.
        with pytest.raises(ValueError, match="WORTLAUT_LLM_BASE_URL"):
            llm.stroeme_text(AUFTRAG, anbieter="openai", api_schluessel="", modell="m")
        with pytest.raises(ValueError, match="WORTLAUT_LLM_API_KEY"):
            llm.stroeme_text(AUFTRAG, anbieter="anthropic", api_schluessel="", modell="m")


class TestWennEsKlemmt:
    def test_nicht_erreichbar(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Der häufigste Fall im Betrieb: Ollama läuft nicht.
        def wirft(*args: Any, **kwargs: Any) -> None:
            raise httpx.ConnectError("connection refused")

        monkeypatch.setattr(httpx, "stream", wirft)
        with pytest.raises(ValueError, match="nicht erreichbar"):
            llm.erzeuge_text(
                AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
            )

    def test_fehlerstatus_nennt_code_und_rumpf(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # 404 heißt bei Ollama fast immer: Modell nicht geladen.
        monkeypatch.setattr(
            httpx,
            "stream",
            fake_stream(FakeStrom(status_code=404, text='{"error":"model not found"}')),
        )
        with pytest.raises(ValueError, match="404") as fehler:
            llm.erzeuge_text(
                AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
            )
        assert "model not found" in str(fehler.value)

    def test_unerwartete_antwort(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            httpx, "stream", fake_stream(FakeStrom(zeilen=[ereignis({"kein": "choices"})]))
        )
        with pytest.raises(ValueError, match="Unerwartete Antwort"):
            llm.erzeuge_text(
                AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
            )

    def test_leere_auswahl(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            httpx, "stream", fake_stream(FakeStrom(zeilen=[ereignis({"choices": []})]))
        )
        with pytest.raises(ValueError, match="Unerwartete Antwort"):
            llm.erzeuge_text(
                AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
            )


class TestDenkendeModelle:
    """gemma4 & Co. denken vor dem Schreiben - und das zählt gegen `max_tokens`."""

    def test_nachdenken_ist_abgeschaltet(self, monkeypatch: pytest.MonkeyPatch) -> None:
        gesehen: dict[str, Any] = {}
        monkeypatch.setattr(httpx, "stream", fake_stream(antwort_mit("T."), gesehen))
        llm.erzeuge_text(
            AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
        )
        assert gesehen["json"]["reasoning_effort"] == "none"

    def test_wer_es_nicht_kennt_bekommt_die_anfrage_ohne(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        antworten = [
            FakeStrom(status_code=400, text='{"error":"reasoning_effort is not supported"}'),
            antwort_mit("Ein Satz."),
        ]
        rumpfe: list[dict[str, Any]] = []

        def stream(methode: str, url: str, **kwargs: Any) -> FakeStrom:
            rumpfe.append(dict(kwargs["json"]))
            return antworten.pop(0)

        monkeypatch.setattr(httpx, "stream", stream)
        text = llm.erzeuge_text(
            AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
        )
        assert text == "Ein Satz."
        assert "reasoning_effort" in rumpfe[0]
        assert "reasoning_effort" not in rumpfe[1]

    def test_anderer_400_kommt_als_fehler(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            httpx, "stream", fake_stream(FakeStrom(status_code=400, text='{"error":"bad model"}'))
        )
        with pytest.raises(ValueError, match="400"):
            llm.erzeuge_text(
                AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
            )

    def test_abgeschnittener_text_ist_ein_fehler(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Sonst landete ein Text, der mitten im Satz aufhört, als Vorlage.
        strom = FakeStrom(
            zeilen=[
                ereignis({"choices": [{"delta": {"content": "Ein Tag am"}}]}),
                ereignis({"choices": [{"delta": {}, "finish_reason": "length"}]}),
                "data: [DONE]",
            ]
        )
        monkeypatch.setattr(httpx, "stream", fake_stream(strom))
        with pytest.raises(ValueError, match="vor dem Ende"):
            llm.erzeuge_text(
                AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
            )

    def test_nur_nachgedacht_ist_ein_fehler(self, monkeypatch: pytest.MonkeyPatch) -> None:
        strom = FakeStrom(
            zeilen=[
                ereignis({"choices": [{"delta": {"reasoning": "Hm, das Meer …"}}]}),
                ereignis({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
                "data: [DONE]",
            ]
        )
        monkeypatch.setattr(httpx, "stream", fake_stream(strom))
        with pytest.raises(ValueError, match="keinen Text"):
            llm.erzeuge_text(
                AUFTRAG, anbieter="openai", api_schluessel="", modell="m", basis_url="http://x/v1"
            )

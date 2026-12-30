"""Textquellen: Upload, Erkennen, LLM-Schalter, Reihenfolge der Vorlagen."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from wortlaut.text import ocr


class TestEigenerText:
    """Der Weg für alles, was ein Mensch vorher gesehen hat.

    Dahinter steckt der Prüfschritt: Was aus einem Foto kommt, ist geraten, und
    ein Lesefehler in der Vorlage wanderte über die Aufnahme ins Training. Er
    ist zugleich der Weg für einen Schnipsel aus der Zwischenablage - in beiden
    Fällen stand der Text in der Oberfläche, bevor er hier ankam.
    """

    def test_legt_eine_quelle_an(self, klient: TestClient, sprecher: str) -> None:
        antwort = klient.post(
            f"/api/sources/text?sprecher={sprecher}",
            json={
                "text": "Am Montag gehe ich zum Markt. Dort kaufe ich frisches Brot.",
                "titel": "Aus der Zwischenablage",
                "herkunft": "eingefügt",
            },
        )
        assert antwort.status_code == 201, antwort.text
        assert antwort.json()["einheiten"] >= 1
        assert antwort.json()["titel"] == "Aus der Zwischenablage"

    def test_ohne_titel_bekommt_die_quelle_einen(self, klient: TestClient, sprecher: str) -> None:
        antwort = klient.post(
            f"/api/sources/text?sprecher={sprecher}",
            json={"text": "Ein Satz, der für sich steht und lang genug ist."},
        )
        assert antwort.status_code == 201
        assert antwort.json()["titel"]

    def test_leerer_text_wird_abgewiesen(self, klient: TestClient, sprecher: str) -> None:
        antwort = klient.post(
            f"/api/sources/text?sprecher={sprecher}", json={"text": "   \n  "}
        )
        assert antwort.status_code == 400


class TestErkennen:
    def test_liest_eine_textdatei_ohne_sie_anzulegen(
        self, klient: TestClient, sprecher: str
    ) -> None:
        # Der Prüfschritt legt nichts an - das ist seine ganze Aufgabe.
        vorher = len(klient.get(f"/api/sources?sprecher={sprecher}").json())
        antwort = klient.post(
            f"/api/sources/erkennen?sprecher={sprecher}",
            files={"datei": ("notiz.txt", "Ein Satz zum Ansehen.".encode(), "text/plain")},
        )
        assert antwort.status_code == 200, antwort.text
        assert antwort.json()["herkunft"] == "gelesen"
        assert "Ansehen" in antwort.json()["text"]
        assert len(klient.get(f"/api/sources?sprecher={sprecher}").json()) == vorher

    def test_die_auskunft_sagt_ob_erkannt_werden_kann(self, klient: TestClient) -> None:
        # Die Oberfläche bietet Bilder nur an, wo der Server sie lesen kann -
        # ein Versprechen, das das Abbild nicht hält, ist schlechter als keines.
        antwort = klient.get("/api/sources/erkennung").json()
        assert antwort["moeglich"] == ocr.verfuegbar()
        assert ".png" in antwort["formate"]

    def test_ein_bild_ohne_endung_wird_erkannt(self, klient: TestClient, sprecher: str) -> None:
        """Der Fall aus der Zwischenablage - entschieden wird am Inhalt.

        Ein Bildschirmfoto kommt als `image.png` an, ein Foto aus der Mediathek
        des iPhones je nach Browser als `image` ohne Endung. Beides ist dasselbe
        Bild. Entschied der Name, wies der Server das zweite ab - und genau so
        war es: Bildschirmfotos gingen, Fotos nicht.

        Geprüft wird hier die **Weiche**, nicht das Lesen: Ohne Tesseract endet
        derselbe Weg in „keine Zeichenerkennung eingerichtet" statt in „nicht
        unterstütztes Format". Beides heißt, dass die Datei als Bild erkannt
        wurde.
        """
        # Ein winziges, gültiges PNG - ein Pixel genügt, um ein Bild zu sein.
        punkt = bytes.fromhex(
            "89504e470d0a1a0a0000000d494844520000000100000001080600000"
            "01f15c4890000000a49444154789c6360000002000100ffff0300000600"
            "05579bf7b40000000049454e44ae426082"
        )
        antwort = klient.post(
            f"/api/sources/erkennen?sprecher={sprecher}",
            files={"datei": ("image", punkt, "image/png")},
        )
        assert antwort.status_code in (200, 400, 409), antwort.text
        assert "Nicht unterstütztes Format" not in antwort.text

    @pytest.mark.skipif(ocr.verfuegbar(), reason="Hier steht Tesseract zur Verfügung.")
    def test_ohne_tesseract_kommt_eine_klare_ansage(
        self, klient: TestClient, sprecher: str
    ) -> None:
        # 409 und nicht 500: Es ist kein Fehler dieses Servers, sondern eine
        # Möglichkeit, die er nicht hat.
        antwort = klient.post(
            f"/api/sources/erkennen?sprecher={sprecher}",
            files={"datei": ("seite.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        )
        assert antwort.status_code == 409
        assert "Zeichenerkennung" in antwort.json()["detail"]


class TestMitKi:
    """Der zweite Weg für Fotos. Das Modell selbst wird nicht angerufen."""

    PUNKT = bytes.fromhex(
        "89504e470d0a1a0a0000000d494844520000000100000001080600000"
        "01f15c4890000000a49444154789c6360000002000100ffff0300000600"
        "05579bf7b40000000049454e44ae426082"
    )

    def test_ohne_modell_bietet_die_auskunft_keine_ki_an(self, klient: TestClient) -> None:
        # WORTLAUT_OCR_MODEL ist im Test leer.
        assert klient.get("/api/sources/erkennung").json()["ki"] is None

    def test_die_auskunft_nennt_modell_und_ladezeit(
        self, klient: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from apps.hoeren.backend.api import sources
        from wortlaut.text import ollama

        monkeypatch.setattr(
            sources.ollama,
            "zustand",
            lambda url, modell: ollama.Modellzustand("gemma4:e2b", False, 39),
        )
        ki = klient.get("/api/sources/erkennung").json()["ki"]
        assert ki == {"modell": "gemma4:e2b", "geladen": False, "ladezeit_s": 39}

    def test_mit_ki_liest_das_modell(
        self, klient: TestClient, sprecher: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from apps.hoeren.backend.api import sources

        monkeypatch.setenv("WORTLAUT_OCR_MODEL", "gemma4:e2b")
        sources.einstellungen.cache_clear()
        monkeypatch.setattr(sources.ocr, "ist_bild", lambda inhalt: True)
        gesehen = {}

        def liest(inhalt: bytes, *, basis_url: str, modell: str) -> str:
            gesehen.update(modell=modell, basis_url=basis_url)
            return "Hausversammlung am Donnerstag"

        monkeypatch.setattr(sources.ki_lesen, "aus_bild", liest)
        antwort = klient.post(
            f"/api/sources/erkennen?sprecher={sprecher}",
            files={"datei": ("aushang.png", self.PUNKT, "image/png")},
            data={"ki": "true"},
        )
        assert antwort.status_code == 200, antwort.text
        assert antwort.json() == {
            "text": "Hausversammlung am Donnerstag",
            "herkunft": "ki",
            "seiten": None,
        }
        assert gesehen == {"modell": "gemma4:e2b", "basis_url": "http://ollama:11434"}

    def test_ohne_den_schalter_liest_tesseract(
        self, klient: TestClient, sprecher: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Die Vorgabe ist ohne KI - auch wo ein Modell eingerichtet ist.
        from apps.hoeren.backend.api import sources

        monkeypatch.setenv("WORTLAUT_OCR_MODEL", "gemma4:e2b")
        sources.einstellungen.cache_clear()
        monkeypatch.setattr(sources.ocr, "ist_bild", lambda inhalt: True)
        monkeypatch.setattr(sources.ocr, "aus_bild", lambda inhalt, sprache: "von Tesseract")
        monkeypatch.setattr(
            sources.ki_lesen, "aus_bild", lambda *_, **__: pytest.fail("KI ungefragt")
        )
        antwort = klient.post(
            f"/api/sources/erkennen?sprecher={sprecher}",
            files={"datei": ("aushang.png", self.PUNKT, "image/png")},
        )
        assert antwort.json()["herkunft"] == "erkannt"

    def test_ohne_modell_kommt_mit_ki_eine_klare_ansage(
        self, klient: TestClient, sprecher: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from apps.hoeren.backend.api import sources

        monkeypatch.setattr(sources.ocr, "ist_bild", lambda inhalt: True)
        antwort = klient.post(
            f"/api/sources/erkennen?sprecher={sprecher}",
            files={"datei": ("aushang.png", self.PUNKT, "image/png")},
            data={"ki": "true"},
        )
        assert antwort.status_code == 409
        assert "KI-Modell" in antwort.json()["detail"]


class TestUpload:
    def test_erzeugt_sprecheinheiten(self, klient: TestClient, sprecher: str, quelle: str) -> None:
        liste = klient.get(f"/api/sources?sprecher={sprecher}").json()
        assert len(liste) == 1
        assert liste[0]["art"] == "upload"
        assert liste[0]["einheiten"] > 1

    def test_zweite_quelle_haengt_hinten_an(
        self, klient: TestClient, sprecher: str, quelle: str
    ) -> None:
        vorher = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()

        klient.post(
            f"/api/sources/upload?sprecher={sprecher}",
            files={"datei": ("mehr.txt", b"Ein ganz neuer Satz kommt hinzu.", "text/plain")},
        )

        # Die Warteschlange arbeitet weiter vorne ab, statt vorzuspringen.
        danach = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()
        assert danach["aktuell"]["id"] == vorher["aktuell"]["id"]
        assert danach["gesamt"] > vorher["gesamt"]

    def test_lehnt_unbekanntes_format_ab(self, klient: TestClient, sprecher: str) -> None:
        antwort = klient.post(
            f"/api/sources/upload?sprecher={sprecher}",
            files={"datei": ("lied.mp3", b"...", "audio/mpeg")},
        )
        assert antwort.status_code == 400

    def test_lehnt_leeren_text_ab(self, klient: TestClient, sprecher: str) -> None:
        antwort = klient.post(
            f"/api/sources/upload?sprecher={sprecher}",
            files={"datei": ("leer.txt", b"   \n  ", "text/plain")},
        )
        assert antwort.status_code == 400


class TestLLM:
    def test_ohne_anbieter_klare_ansage(self, klient: TestClient, sprecher: str) -> None:
        # WORTLAUT_LLM_PROVIDER ist im Test leer: die Quelle ist abgeschaltet.
        antwort = klient.post(
            f"/api/sources/llm?sprecher={sprecher}",
            json={"thema": "Einkaufen", "altersspanne": "Erwachsene", "umfang": 200},
        )
        assert antwort.status_code == 400
        assert "WORTLAUT_LLM_PROVIDER" in antwort.json()["detail"]

    def test_erzeugt_vorlagen_aus_dem_gelieferten_text(
        self, klient: TestClient, sprecher: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Der Anbieter selbst wird nicht angerufen: geprüft wird der Weg vom
        # gelieferten Text über die Zwischenstände zu den Vorlagen.
        from apps.hoeren.backend.api import sources

        monkeypatch.setattr(
            sources.llm,
            "stroeme_text",
            lambda *_, **__: iter(
                ["Auf dem Markt ", "gibt es Obst. ", "Der Stand nebenan verkauft Blumen."]
            ),
        )

        antwort = klient.post(
            f"/api/sources/llm?sprecher={sprecher}",
            json={"thema": "Wochenmarkt", "altersspanne": "8-12", "umfang": 120},
        )

        assert antwort.status_code == 200
        assert antwort.headers["content-type"].startswith("text/event-stream")
        ereignisse = lies_ereignisse(antwort.text)
        assert ereignisse[0] == {"stufe": "laden"}
        # Gezählt wird mit, solange geschrieben wird - ein Stand je neuem Wort.
        woerter = [e["woerter"] for e in ereignisse if e.get("stufe") == "schreiben"]
        assert woerter == sorted(woerter)
        assert woerter[-1] == 11
        quelle = ereignisse[-1]["quelle"]
        assert quelle["art"] == "llm"
        assert quelle["titel"] == "Wochenmarkt"
        assert quelle["einheiten"] >= 1

    def test_fehler_unterwegs_kommt_im_strom(
        self, klient: TestClient, sprecher: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Die Antwort hat schon begonnen; der Fehler muss trotzdem ankommen.
        from apps.hoeren.backend.api import sources

        def bricht_ab(*_: object, **__: object):
            yield "Ein Anfang"
            raise ValueError("Textquelle nicht erreichbar: weg")

        monkeypatch.setattr(sources.llm, "stroeme_text", lambda *_, **__: bricht_ab())

        antwort = klient.post(
            f"/api/sources/llm?sprecher={sprecher}",
            json={"thema": "Wochenmarkt", "altersspanne": "8-12", "umfang": 120},
        )

        assert lies_ereignisse(antwort.text)[-1] == {"fehler": "Textquelle nicht erreichbar: weg"}
        assert klient.get(f"/api/sources?sprecher={sprecher}").json() == []

    def test_beim_laden_kommt_die_vorhersage_mit(
        self, klient: TestClient, sprecher: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Ein lokales Modell, noch nicht geladen: Die Oberfläche soll sagen
        # können, wie lange das Laden dauert.
        from apps.hoeren.backend.api import sources
        from wortlaut.text import ollama

        monkeypatch.setenv("WORTLAUT_LLM_PROVIDER", "openai")
        sources.einstellungen.cache_clear()
        monkeypatch.setattr(
            sources.ollama,
            "zustand",
            lambda url, modell: ollama.Modellzustand(modell, False, 33),
        )
        monkeypatch.setattr(
            sources.llm, "stroeme_text", lambda *_, **__: iter(["Auf dem Markt gibt es Obst."])
        )

        antwort = klient.post(
            f"/api/sources/llm?sprecher={sprecher}",
            json={"thema": "Wochenmarkt", "altersspanne": "8-12", "umfang": 120},
        )
        assert lies_ereignisse(antwort.text)[0] == {
            "stufe": "laden",
            "geladen": False,
            "ladezeit_s": 33,
        }
        assert klient.get("/api/sources/llm/zustand").json()["ladezeit_s"] == 33


    def test_mit_vorgaben_wird_nachgebessert_und_berichtet(
        self, klient: TestClient, sprecher: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from apps.hoeren.backend.api import sources

        def frage(anweisung: str, nutzer: str, max_token: int):
            if "Schreibe jeden neu" in nutzer:
                wortlaut = "Der Apfel ist rot."
            else:
                wortlaut = "Die Sonne scheint heute."
            yield from (f"{n}. {wortlaut}\n" for n in range(1, 9))

        monkeypatch.setattr(sources.llm, "verbindung", lambda **_: frage)

        antwort = klient.post(
            f"/api/sources/llm?sprecher={sprecher}",
            json={
                "thema": "Obst",
                "umfang": 50,
                "wortschatz": "einfach",
                "uebungswoerter": [" Apfel ", "Apfel"],
                "silben_max": 3,
            },
        )

        ereignisse = lies_ereignisse(antwort.text)
        assert any(e.get("stufe") == "nachbessern" for e in ereignisse)
        bericht = ereignisse[-1]["bericht"]
        assert bericht["uebungswoerter"] == {"Apfel": bericht["saetze"]}
        assert ereignisse[-1]["quelle"]["art"] == "llm"

    def test_unmoegliche_vorgaben_sind_ein_400(self, klient: TestClient, sprecher: str) -> None:
        antwort = klient.post(
            f"/api/sources/llm?sprecher={sprecher}",
            json={"thema": "Obst", "silben_median": 3, "silben_max": 2},
        )
        assert antwort.status_code == 400
        assert "Median" in antwort.json()["detail"]


def lies_ereignisse(rumpf: str) -> list[dict]:
    """Die `data:`-Zeilen eines Server-Sent-Events-Stroms, ausgepackt."""
    return [
        json.loads(block.removeprefix("data:"))
        for block in rumpf.split("\n\n")
        if block.startswith("data:")
    ]


class TestTextAnsehen:
    def test_liefert_die_einheiten_der_reihe_nach(
        self, klient: TestClient, sprecher: str, quelle: str
    ) -> None:
        # Nicht das Original, sondern das Geschnittene - genau das wird
        # vorgesprochen.
        antwort = klient.get(f"/api/sources/{quelle}/text?sprecher={sprecher}")
        assert antwort.status_code == 200
        assert antwort.headers["content-type"].startswith("text/plain")

        vorlagen = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()
        assert vorlagen["aktuell"]["text"] in antwort.text

    def test_fremde_quelle_ist_unbekannt(self, klient: TestClient, sprecher: str) -> None:
        assert klient.get(f"/api/sources/src_gibtsnicht/text?sprecher={sprecher}").status_code == 404


class TestAbstellen:
    def test_neue_quelle_ist_aktiv(self, klient: TestClient, sprecher: str, quelle: str) -> None:
        assert klient.get(f"/api/sources?sprecher={sprecher}").json()[0]["aktiv"] is True

    def test_abgestellte_quelle_verlaesst_die_warteschlange(
        self, klient: TestClient, sprecher: str, quelle: str
    ) -> None:
        vorher = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()
        assert vorher["aktuell"] is not None

        antwort = klient.patch(f"/api/sources/{quelle}?sprecher={sprecher}", json={"aktiv": False})
        assert antwort.status_code == 200
        assert antwort.json()["aktiv"] is False

        # Die einzige Quelle ist abgestellt: nichts mehr vorzusprechen, und der
        # Zähler behauptet auch nichts anderes.
        danach = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()
        assert danach["aktuell"] is None
        assert danach["gesamt"] == 0

    def test_wieder_aufnehmen_stellt_die_einheiten_zurueck(
        self, klient: TestClient, sprecher: str, quelle: str
    ) -> None:
        vorher = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()
        klient.patch(f"/api/sources/{quelle}?sprecher={sprecher}", json={"aktiv": False})
        klient.patch(f"/api/sources/{quelle}?sprecher={sprecher}", json={"aktiv": True})

        danach = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()
        assert danach["aktuell"]["id"] == vorher["aktuell"]["id"]
        assert danach["gesamt"] == vorher["gesamt"]

    def test_offene_einheiten_zaehlen_die_abgestellte_nicht_mit(
        self, klient: TestClient, sprecher: str, quelle: str
    ) -> None:
        klient.patch(f"/api/sources/{quelle}?sprecher={sprecher}", json={"aktiv": False})
        fortschritt = klient.get(f"/api/progress?sprecher={sprecher}").json()
        assert fortschritt["offene_einheiten"] == 0


class TestLoeschen:
    def test_entfernt_quelle_und_einheiten(
        self, klient: TestClient, sprecher: str, quelle: str
    ) -> None:
        assert klient.delete(f"/api/sources/{quelle}?sprecher={sprecher}").status_code == 204
        assert klient.get(f"/api/sources?sprecher={sprecher}").json() == []

        # Mit der Quelle gehen ihre Einheiten; die Warteschlange ist leer.
        danach = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()
        assert danach["aktuell"] is None
        assert danach["gesamt"] == 0

    def test_mit_aufnahme_wird_nicht_geloescht(
        self, klient: TestClient, sprecher: str, quelle: str, audio_datei: dict
    ) -> None:
        # Das Audio ist der Ertrag der Arbeit - es darf nicht an einer
        # Aufräumaktion hängen.
        vorlage = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()["aktuell"]["id"]
        klient.post(
            f"/api/recordings?sprecher={sprecher}",
            files=audio_datei,
            data={"prompt_id": vorlage, "modus": "gelesen"},
        )

        antwort = klient.delete(f"/api/sources/{quelle}?sprecher={sprecher}")
        assert antwort.status_code == 409
        # Die Meldung muss den Ausweg nennen, nicht nur das Nein.
        assert "stattdessen ab" in antwort.json()["detail"]
        assert len(klient.get(f"/api/sources?sprecher={sprecher}").json()) == 1

    def test_verworfene_aufnahme_steht_nicht_im_weg(
        self, klient: TestClient, sprecher: str, quelle: str, audio_datei: dict
    ) -> None:
        # Ihr Audio ist bereits gelöscht; die Zeile ist nur noch ein Vermerk.
        vorlage = klient.get(f"/api/prompts/next?sprecher={sprecher}").json()["aktuell"]["id"]
        aufnahme = klient.post(
            f"/api/recordings?sprecher={sprecher}",
            files=audio_datei,
            data={"prompt_id": vorlage, "modus": "gelesen"},
        ).json()["id"]
        klient.delete(f"/api/recordings/{aufnahme}?sprecher={sprecher}")

        assert klient.delete(f"/api/sources/{quelle}?sprecher={sprecher}").status_code == 204

    def test_unbekannte_quelle(self, klient: TestClient, sprecher: str) -> None:
        assert klient.delete(f"/api/sources/src_gibtsnicht?sprecher={sprecher}").status_code == 404

"""Mehrere Trainings nacheinander: Reihenfolge, Schlüssel, ganz oder gar nicht."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from wortlaut import laeufe

from apps.lernen.backend.services.strategien import reihenfolge

BATCH = "/lernen/api/batch"


class TestReihenfolge:
    @pytest.mark.parametrize(
        ("beste_mal", "folge_mal", "folge", "erwartet"),
        [
            (2, 1, "12345", "B12345B"),
            # Gleich oft: Jede Runde beginnt mit der besten, am Ende steht keine.
            (1, 1, "12", "B12"),
            (2, 2, "12", "B12B12"),
            (4, 2, "12", "B12B12BB"),
            (3, 1, "", "BBB"),
        ],
    )
    def test_folge_umrahmt_von_der_besten(
        self, beste_mal: int, folge_mal: int, folge: str, erwartet: str
    ) -> None:
        assert "".join(reihenfolge("B", list(folge), beste_mal, folge_mal)) == erwartet

    @pytest.mark.parametrize(("beste_mal", "folge_mal"), [(1, 2), (0, 0), (2, 0)])
    def test_beste_mindestens_so_oft_wie_die_folge(self, beste_mal: int, folge_mal: int) -> None:
        with pytest.raises(ValueError):
            reihenfolge("B", ["1"], beste_mal, folge_mal)


def _codes(klient: TestClient) -> list[str]:
    """Die wartenden Läufe in der Reihenfolge, in der der Trainer sie nimmt."""
    alle = klient.get("/lernen/api/laeufe").json()["laeufe"]
    return [lauf["code"].split("/")[0] for lauf in sorted(alle, key=lambda e: e["job_id"])]


def _bestellung(**felder) -> dict:
    return {
        "beste": {"methode": "lora", "lora_ziele": "encoder"},
        "folge": [{"methode": "lora"}, {"methode": "lora", "lora_rang": "8"}],
        **felder,
    }


class TestBestellen:
    def test_steht_in_dieser_reihenfolge_an(
        self, klient: TestClient, quelle: str, sprich, datenverzeichnis, sprecher: str
    ) -> None:
        sprich(6)
        antwort = klient.post(BATCH, json=_bestellung())
        assert antwort.status_code == 201, antwort.text
        bestellt = antwort.json()
        assert _codes(klient) == ["SL-Ze", "SL", "SL-R8", "SL-Ze"]
        assert [lauf["batch"]["stelle"] for lauf in bestellt] == [1, 2, 3, 4]
        assert {lauf["batch"]["von"] for lauf in bestellt} == {4}
        assert len({lauf["batch"]["kennung"] for lauf in bestellt}) == 1
        # Dieselbe Strategie zweimal: Der Buchstabe hält sie auseinander.
        assert bestellt[0]["code"] + "b" == bestellt[-1]["code"]
        naechster = laeufe.naechster_offener(datenverzeichnis)
        assert naechster is not None and naechster.job_id == bestellt[0]["job_id"]

    def test_ein_neustart_bleibt_im_batch(
        self, klient: TestClient, quelle: str, sprich, datenverzeichnis, sprecher: str
    ) -> None:
        sprich(6)
        erster = klient.post(BATCH, json=_bestellung()).json()[0]
        klient.post(f"/lernen/api/laeufe/{erster['job_id']}/abbruch")
        neu = klient.post(f"/lernen/api/laeufe/{erster['job_id']}/neustart").json()
        assert neu["batch"] == erster["batch"]

    def test_geht_eine_nicht_entsteht_keiner(
        self, klient: TestClient, quelle: str, sprich
    ) -> None:
        sprich(6)
        folge = [{"methode": "lora"}, {"methode": "lora", "auswahl": "kern"}]
        antwort = klient.post(BATCH, json=_bestellung(folge=folge))
        assert antwort.status_code == 409
        assert _codes(klient) == []

    def test_ohne_trainerschluessel_kein_batch(
        self, klient: TestClient, quelle: str, sprich
    ) -> None:
        sprich(6)
        antwort = klient.post(BATCH, json=_bestellung(), headers={"X-Trainer-Key": "daneben"})
        assert antwort.status_code == 401
        assert _codes(klient) == []

    def test_beste_seltener_als_folge_geht_nicht(
        self, klient: TestClient, quelle: str, sprich
    ) -> None:
        sprich(6)
        antwort = klient.post(BATCH, json=_bestellung(beste_mal=1, folge_mal=2))
        assert antwort.status_code == 422

    def test_einzeln_bestellt_traegt_keinen_batch(
        self, klient: TestClient, quelle: str, sprich
    ) -> None:
        sprich(6)
        lauf = klient.post("/lernen/api/laeufe", json={"methode": "lora"}).json()
        assert lauf["batch"] is None


class TestBefund:
    def test_was_der_befund_nennt_laesst_sich_bestellen(
        self, klient: TestClient, quelle: str, sprich
    ) -> None:
        sprich(6)
        # Zusehen braucht keinen Trainerschlüssel.
        befund = klient.get("/lernen/api/strategien", headers={"X-Trainer-Key": ""}).json()
        vorgabe = befund["vorgabe"]
        beste, *folge = [s for s in befund["strategien"] if not s["gesperrt"]]
        antwort = klient.post(
            BATCH,
            json={
                "beste": beste,
                "folge": folge[: vorgabe["folge_anzahl"]],
                "beste_mal": vorgabe["beste_mal"],
                "folge_mal": vorgabe["folge_mal"],
            },
        )
        assert antwort.status_code == 201, antwort.text
        assert len(antwort.json()) == 7
        codes = _codes(klient)
        assert codes[0] == codes[-1] == beste["code"]
        assert codes[1:-1] == [s["code"] for s in folge[:5]]

    def test_ohne_zugang_kein_befund(self, klient: TestClient) -> None:
        assert (
            klient.get("/lernen/api/strategien", headers={"Authorization": ""}).status_code == 401
        )

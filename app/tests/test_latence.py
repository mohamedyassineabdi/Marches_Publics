"""Latence de l'assistant : reflexion basse, repli si un modele la refuse, plafond de temps, suivi en direct (flux)."""
import io
import json
import time
import urllib.error

from conftest import connecter
from afi import assistant, groq


def reponse_texte(t):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": t}]}, "finishReason": "STOP"}]}


def test_reflexion_basse_sauf_groq_et_modeles_refusant(monkeypatch):
    monkeypatch.setattr(assistant, "_sans_reflexion", set())
    c = assistant.avec_reflexion("gemini-3-flash-preview", {"generationConfig": {"temperature": 0.1}})
    assert c["generationConfig"] == {"temperature": 0.1, "thinkingConfig": {"thinkingLevel": "low"}}
    assert "thinkingConfig" not in assistant.avec_reflexion(groq.MODELES[0], {"generationConfig": {}})["generationConfig"]
    assistant._sans_reflexion.add("ancien")
    assert "thinkingConfig" not in assistant.avec_reflexion("ancien", {"generationConfig": {}})["generationConfig"]
    assert assistant.MODELES[0] == "gemini-3-flash-preview" and assistant.MODELES[-1] == "gemini-4-hydrogen"
    assert assistant.DELAI_APPEL <= 45


def test_repli_sans_reflexion_si_le_modele_refuse(client, monkeypatch):
    envois = []

    def faux(cle, modele, corps, delai=120):
        envois.append(corps["generationConfig"].get("thinkingConfig"))
        if corps["generationConfig"].get("thinkingConfig"):
            raise urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b"thinking_level is not supported for this model"))
        return reponse_texte("Bonjour.")
    monkeypatch.setattr(assistant, "appeler", faux)
    monkeypatch.setattr(assistant, "_sans_reflexion", set())
    monkeypatch.setattr(assistant, "_indisponibles", {})
    monkeypatch.setattr(groq, "cle", lambda: "")
    monkeypatch.setattr(assistant.config, "reglages", lambda: {"GEMINI_API_KEY": "cle", "GEMINI_MODEL": ""})
    r = assistant.repondre("Bonjour", utilisateur="essai")
    assert r["erreur"] == "" and r["reponse"].startswith("Bonjour")
    assert envois == [{"thinkingLevel": "low"}, None] and assistant.MODELES[0] in assistant._sans_reflexion


def test_plafond_de_temps_supprime_les_outils(client, monkeypatch):
    vus = []

    def faux(cle, modele, corps, delai=120):
        vus.append("tools" in corps)
        return reponse_texte("Réponse rédigée avec ce qui a été consulté.")
    monkeypatch.setattr(assistant, "appeler", faux)
    monkeypatch.setattr(assistant, "_indisponibles", {})
    monkeypatch.setattr(groq, "cle", lambda: "")
    monkeypatch.setattr(assistant.config, "reglages", lambda: {"GEMINI_API_KEY": "cle", "GEMINI_MODEL": ""})
    monkeypatch.setattr(assistant, "BUDGET_REPONSE", -1)
    assistant.repondre("Question", utilisateur="essai")
    assert vus == [False]


def test_flux_etapes_texte_puis_echange_final(client, monkeypatch):
    tours = []

    def faux_flux(cle, modele, corps, delai, sur_texte):
        tours.append(modele)
        if len(tours) == 1:
            return {"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "verifier_seuil", "args": {"nature": "travaux", "montant_ttc": 3000000}}}]}}]}
        for morceau in ("Pour des travaux ", "de 3 MDT : appel d'offres."):
            sur_texte(morceau)
        return reponse_texte("Pour des travaux de 3 MDT : appel d'offres.")
    monkeypatch.setattr(assistant, "appeler_flux", faux_flux)
    monkeypatch.setattr(assistant, "_indisponibles", {})
    monkeypatch.setattr(groq, "cle", lambda: "")
    monkeypatch.setattr(assistant.config, "reglages", lambda: {"GEMINI_API_KEY": "cle", "GEMINI_MODEL": ""})
    connecter(client, "marches")
    r = client.post("/assistant/flux", data={"question": "Travaux de 3 millions : quelle procédure ?"})
    assert r.status_code == 200 and "ndjson" in r.headers["content-type"]
    evs = [json.loads(l) for l in r.text.splitlines() if l.strip()]
    types = [e["type"] for e in evs]
    assert types[0] == "outil" and evs[0]["valeur"] == "verifier_seuil"
    assert "".join(e["valeur"] for e in evs if e["type"] == "texte") == "Pour des travaux de 3 MDT : appel d'offres."
    assert types[-1] == "fin" and "appel d" in evs[-1]["html"] and "Travaux de 3 millions" in evs[-1]["html"]


def test_flux_signale_l_erreur(client, monkeypatch):
    def faux_flux(cle, modele, corps, delai, sur_texte):
        raise urllib.error.HTTPError("u", 429, "quota", {}, io.BytesIO(b"GenerateRequestsPerDay"))
    monkeypatch.setattr(assistant, "appeler_flux", faux_flux)
    monkeypatch.setattr(assistant, "_indisponibles", {})
    monkeypatch.setattr(groq, "cle", lambda: "")
    monkeypatch.setattr(assistant.config, "reglages", lambda: {"GEMINI_API_KEY": "cle", "GEMINI_MODEL": ""})
    connecter(client, "marches")
    evs = [json.loads(l) for l in client.post("/assistant/flux", data={"question": "Bonjour"}).text.splitlines() if l.strip()]
    assert evs[-1]["type"] == "erreur" and "indisponible" in evs[-1]["valeur"]

"""Tests du second lot : evaluation assistee, non-fuite vers le modele externe, programmation, veille, registre,
relecture, annuaire, securite de toutes les routes, performance et absence d'action automatique (BF18)."""
import hashlib
import json
import time

import pytest

from conftest import connecter
from afi import assistant, auth, confidentialite, config, db, evaluation, moteur, notifications, programmation, veille


@pytest.fixture(scope="module")
def proc(client):
    pid = db.inserer("procedures", {"reference": "88/2026", "objet": "Travaux d'amenagement test evaluation", "nature": "travaux",
                                    "type_procedure": "appel_offres", "estimation_ttc": 1_000_000, "date_limite_offres": "2026-10-01",
                                    "date_ouverture": "2026-10-01", "annee": 2026})
    db.inserer("lots", {"procedure_id": pid, "numero": 1})
    ids = {}
    for nom, lu in [("SOCIETE SECRETE SARL", 987654.321), ("ENTREPRISE B", 1_050_000), ("ENTREPRISE C", 700_000)]:
        ids[nom] = db.inserer("offres", {"procedure_id": pid, "lot_numero": 1, "soumissionnaire": nom, "montant_lu": lu})
    c1 = db.inserer("criteres", {"procedure_id": pid, "libelle": "References similaires", "type": "eliminatoire"})
    c2 = db.inserer("criteres", {"procedure_id": pid, "libelle": "Methodologie", "type": "note", "ponderation": 40})
    return {"pid": pid, "offres": ids, "criteres": (c1, c2)}


# ------------------------------------------------------------------ evaluation assistee (T6.4, EV-01 a EV-07)
def test_evaluation_controles_sans_elimination(client, proc):
    pid, o = proc["pid"], proc["offres"]
    connecter(client, "marches")
    pieces = {"piece_%s" % c: "presente" for c, _ in evaluation.PIECES_ART56}
    pieces["piece_caution"] = "manquante"
    r = client.post("/procedures/%d/evaluation/offre/%d" % (pid, o["ENTREPRISE C"]),
                    data=dict(pieces, montant_corrige="690000", conformite_technique="conforme"), follow_redirects=False)
    assert r.status_code == 303
    # Ecarter sans motif : refuse
    client.post("/procedures/%d/evaluation/offre/%d" % (pid, o["ENTREPRISE B"]), data={"decision": "ecartee"})
    assert not db.valeur("SELECT decision FROM offres WHERE id=?", o["ENTREPRISE B"])
    client.post("/procedures/%d/evaluation/critere" % pid, data={"offre_id": o["ENTREPRISE B"], "critere_id": proc["criteres"][1],
                                                                "valeur": "80"})
    client.post("/procedures/%d/evaluation/critere" % pid, data={"offre_id": o["ENTREPRISE B"], "critere_id": proc["criteres"][0],
                                                                "appreciation": "non conforme"})
    p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
    offres = db.lignes("SELECT * FROM offres WHERE procedure_id=?", pid)
    syn = evaluation.synthese(p, offres, db.lignes("SELECT * FROM criteres WHERE procedure_id=?", pid),
                              db.lignes("SELECT * FROM saisies_evaluation"))[0]
    lc = [l for l in syn["offres"] if l["offre"]["id"] == o["ENTREPRISE C"]][0]
    assert lc["bloquants"]  # cautionnement manquant signale (art. 56)...
    assert lc["offre"]["decision"] in ("", None)  # ...mais aucune decision automatique
    assert any("anormalement basse" in x["point"] for x in lc["financier"])  # 690 000 < 80 % de 1 000 000
    assert any(x["point"] == "Correction arithmetique" for x in lc["financier"])
    lb = [l for l in syn["offres"] if l["offre"]["id"] == o["ENTREPRISE B"]][0]
    assert lb["notes"]["note_ponderee"] == 32.0 and lb["notes"]["non_conformes"] == ["References similaires"]
    assert db.valeur("SELECT COUNT(*) FROM journal WHERE action='saisie d''evaluation'") >= 2
    r = client.get("/procedures/%d/evaluation" % pid)
    assert r.status_code == 200 and "SOCIETE SECRETE SARL" in r.text
    r = client.get("/procedures/%d/rapport-evaluation" % pid)
    assert r.status_code == 200 and "PROJET A VALIDER" in r.text and "aucune offre n'a ete eliminee" in r.text


def test_evaluation_reservee(client, proc):
    for login in ("tech", "lecteur"):
        connecter(client, login)
        assert client.get("/procedures/%d/evaluation" % proc["pid"]).status_code == 403
    connecter(client, "juriste")  # voit mais ne saisit pas
    assert client.get("/procedures/%d/evaluation" % proc["pid"]).status_code == 200
    assert client.post("/procedures/%d/evaluation/offre/%d" % (proc["pid"], proc["offres"]["ENTREPRISE B"]),
                       data={"decision": "retenue"}).status_code == 403


# ------------------------------------------------------------------ non-fuite vers le modele externe (T5.1, REC-06)
def test_aucune_fuite_vers_le_modele(client, proc, monkeypatch):
    envoyes = []

    def faux_appel(cle, modele, corps, delai=120):
        envoyes.append(json.dumps(corps, ensure_ascii=False))
        return {"candidates": [{"content": {"role": "model", "parts": [{"text": "Reponse de test sans source."}]}}]}

    monkeypatch.setattr(assistant, "appeler", faux_appel)
    monkeypatch.setattr(config, "reglages", lambda: {"GEMINI_API_KEY": "cle-de-test", "GEMINI_MODEL": ""})
    q = "La SOCIETE SECRETE SARL a propose 987 654,321 DT, soit 987654.321 : est-ce anormalement bas ?"
    r = assistant.repondre(q, "test", [("question precedente sur Societe Secrete SARL", "reponse")])
    tout = " ".join(envoyes)
    assert envoyes and "SECRETE" not in tout.upper() and "987" not in tout
    assert confidentialite.MARQUEUR in tout
    assert "masquee" in db.valeur("SELECT envoi_filtre FROM assistant_journal WHERE id=?", r["id"])
    # Les titulaires publies (marche signe) et les textes ne sont pas masques
    texte, n = confidentialite.filtrer("Article 72 : delai de 20 jours")
    assert n == 0


# ------------------------------------------------------------------ programmation (T6.1)
def test_programmation_et_fractionnement(client):
    for objet in ("Entretien des espaces verts zone industrielle Nord", "Entretien des espaces verts zone industrielle Sud"):
        db.inserer("besoins", {"objet": objet, "nature": "fournitures_services", "estimation_ttc": 60_000, "cree_le": "2026-11-01",
                               "statut": "exprime"})
    p = programmation.proposer("Entretien des espaces verts zone industrielle Est", 60_000, 1, "2027-06-01", "fournitures_services")
    assert p["type_procedure"] == "consultation"
    assert "art. 9" in p["fractionnement"]["alerte"]
    dates = [e["au_plus_tard"] for e in p["retroplanning"]]
    assert dates == sorted(dates) and p["retroplanning"][-1]["code"] == "demarrage"
    connecter(client, "marches")
    r = client.post("/besoins", data={"objet": "Travaux de voirie zone industrielle", "estimation_ttc": "800000",
                                      "date_besoin": "2027-09-01", "lots": "2"}, follow_redirects=False)
    bid = int(r.headers["location"].split("=")[-1])
    page = client.get("/besoins?bid=%d" % bid).text
    assert "Rétroplanning" in page and "Allotissement" in page
    avant = db.valeur("SELECT COUNT(*) FROM plan_lignes")
    client.post("/besoins", data={"id": bid, "action": "plan"})
    assert db.valeur("SELECT COUNT(*) FROM plan_lignes") == avant + 1
    assert db.valeur("SELECT statut FROM besoins WHERE id=?", bid) == "inscrit au plan"


# ------------------------------------------------------------------ veille (T8.1, A1-02, A1-13)
def test_veille_rubriques_et_retraits(client, monkeypatch):
    pages = {"plan": '<a href="/fr/legislation">Legislation</a><a href="/fr/nouvelle-rubrique">Nouvelle rubrique</a>',
             "liste": '<a href="/fr/legislations/1/download">Decret A</a><a href="/fr/legislations/2/download">Decret B</a>'}
    etat = {"n": 0}

    def faux_ouvrir(url, delai=60):
        if "plan-du-site" in url:
            return pages["plan"], "valide"
        return pages["liste"], "valide"

    monkeypatch.setattr(veille, "ouvrir", faux_ouvrir)
    veille.releve("test")  # etat initial
    pages["plan"] += '<a href="/fr/rubrique-inedite">Rubrique inedite</a>'
    pages["liste"] = '<a href="/fr/legislations/1/download">Decret A</a><a href="/fr/legislations/3/download">Circulaire penalites de retard</a>'
    r = veille.releve("test")
    nv = db.lignes("SELECT * FROM veille_nouveautes WHERE releve_id=?", r["id"])
    cats = {x["categorie"] for x in nv}
    assert "retrait" in cats and "rubrique" in cats
    nouvelle = [x for x in nv if "Circulaire penalites" in x["titre"]][0]
    assert nouvelle["statut"] == "a examiner" and nouvelle["incidence"]
    assert db.valeur("SELECT COUNT(*) FROM veille_sources WHERE url LIKE '%rubrique-inedite'") == 1
    assert db.valeur("SELECT COUNT(*) FROM veille_releves WHERE declenche_par='test'") == 2


# ------------------------------------------------------------------ registre, relecture, annuaire, calendrier, droits
def test_registre_relecture_annuaire(client):
    connecter(client, "juriste")
    assert "CONF-05" in client.get("/points").text
    client.post("/points/CONF-05", data={"etat": "en cours", "reponse": "Note demandee a la DG"})
    assert db.valeur("SELECT etat FROM points_a_confirmer WHERE code='CONF-05'") == "en cours"
    doc = db.valeur("SELECT id FROM documents WHERE qualite_texte='ocr' LIMIT 1")
    if doc:
        client.post("/relecture/%s" % doc, data={"pages": "1", "etat": "relue conforme"})
        assert "1/" in db.valeur("SELECT relecture FROM documents WHERE id=?", doc)
        assert client.get("/relecture").status_code == 200
    titulaire = db.valeur("SELECT titulaire FROM lots WHERE titulaire<>'' LIMIT 1")
    connecter(client, "lecteur")
    r = client.get("/entreprises")
    assert r.status_code == 200 and "SOCIETE SECRETE" not in r.text  # soumissionnaire seul : invisible sans habilitation
    if titulaire:
        assert client.get("/entreprises/fiche", params={"nom": titulaire}).status_code == 200
    for url in ("/calendrier", "/droits", "/besoins"):
        assert client.get(url).status_code == 200, url


# ------------------------------------------------------------------ securite (T9.3) et BF18
def test_toutes_les_routes_exigent_une_connexion(client):
    client.cookies.clear()
    libres = {"/login", "/logout", "/static", "/langue/{l}"}
    for r in client.app.routes:
        if "GET" not in getattr(r, "methods", set()) or r.path in libres or r.path.startswith(("/static", "/api/")):
            continue
        url = r.path
        for nom in ("pid", "mid", "cid", "sid", "tid", "doc", "type_", "l"):
            url = url.replace("{%s}" % nom, "1")
        rep = client.get(url, follow_redirects=False)
        assert rep.status_code in (303, 401, 404), (url, rep.status_code)
        if rep.status_code == 303:
            assert rep.headers["location"] == "/login", url
    for r in ("/api/v1/procedures", "/api/v1/alertes", "/api/v1/marches"):
        assert client.get(r).status_code == 401


def test_chemin_original_protege(client):
    connecter(client, "lecteur")
    did = db.valeur("SELECT id FROM documents LIMIT 1")
    ancien = db.valeur("SELECT fichier FROM documents WHERE id=?", did)
    db.executer("UPDATE documents SET fichier=? WHERE id=?", "../../../Windows/win.ini", did)
    assert client.get("/original/%s" % did).status_code == 404
    db.executer("UPDATE documents SET fichier=? WHERE id=?", ancien, did)


def _empreinte_decisions():
    lignes = []
    for t, cols in [("procedures", "id, statut, avis_commission, avis_ca, date_ca"), ("lots", "id, titulaire, date_signature, date_notification, infructueux"),
                    ("offres", "id, decision, conformite_technique"), ("garanties", "id, statut, date_mainlevee"),
                    ("decomptes", "id, statut, date_paiement"), ("regles", "code, statut, actif")]:
        lignes.append(json.dumps(db.lignes("SELECT %s FROM %s ORDER BY 1" % (cols, t)), default=str))
    return hashlib.sha256("".join(lignes).encode()).hexdigest()


def test_aucune_action_reservee_automatique(client):
    """BF18, REC-07 : calculs, alertes, recapitulatifs, scenarios et pages n'attribuent, n'eliminent, ne signent,
    ne notifient, ne paient ni ne valident rien."""
    avant = _empreinte_decisions()
    moteur.alertes()
    moteur.situation_au("2026-05-01")
    notifications.envoyer_recapitulatifs("test")
    connecter(client, "marches")
    for p in db.lignes("SELECT id FROM procedures LIMIT 15"):
        client.get("/procedures/%d/controle" % p["id"])
        client.get("/procedures/%d/evaluation" % p["id"])
    for url in ("/", "/alertes", "/scenarios", "/historique?date=2026-06-01", "/calendrier", "/entreprises"):
        client.get(url)
    assert _empreinte_decisions() == avant


@pytest.mark.parametrize("url", ["/", "/procedures", "/alertes", "/plan", "/referentiel?q=garantie+definitive",
                                 "/coherence", "/historique?date=2026-06-30", "/entreprises", "/calendrier"])
def test_performance(client, url):
    """Temps de reponse sur un poste de travail : moins de 3 secondes par page (donnees 2026 completes)."""
    connecter(client, "marches")
    debut = time.perf_counter()
    r = client.get(url)
    duree = time.perf_counter() - debut
    assert r.status_code == 200 and duree < 3.0, (url, round(duree, 2))

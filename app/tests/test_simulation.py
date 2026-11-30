"""Simulation TUNEPS : regles appliquees a chaque etape, offres fictives, isolation des donnees reelles, assistant."""
import json

import pytest

from conftest import connecter
from afi import assistant, calendrier as cal, db, moteur, pilotage, simulation as sim


def nouvelle(**k):
    args = dict(objet="Acquisition de 40 ordinateurs", utilisateur="marches", quantite=40, prix_unitaire_ttc=2500,
                date_publication="2026-11-27")
    args.update(k)
    return sim.creer(**args)


def test_procedure_delais_et_caution(client):
    s = sim.charger(nouvelle())
    assert s["nature"] == "materiel_informatique" and s["estimation_ttc"] == 100000 and s["type_procedure"] == "simplifiee"
    assert 500 <= s["caution_provisoire"] <= 1500 and s["validite_jours"] == 60
    ao = sim.charger(nouvelle(objet="Travaux d'aménagement de la zone industrielle", quantite=None, prix_unitaire_ttc=None,
                              montant_ttc=3000000, nature="travaux"))
    assert ao["type_procedure"] == "appel_offres" and sim.commission_controle(ao)
    limite = cal.en_date(ao["date_limite"])
    assert (limite - cal.en_date("2026-11-27")).days >= 30 and cal.ouvrable(limite)
    urg = sim.charger(nouvelle(objet="Travaux urgents", quantite=None, prix_unitaire_ttc=None, montant_ttc=3000000,
                               nature="travaux", urgence=True, motif_urgence="Effondrement d'un ouvrage"))
    assert 15 <= (cal.en_date(urg["date_limite"]) - cal.en_date("2026-11-27")).days < 30
    with pytest.raises(sim.Refus):
        nouvelle(objet="Travaux urgents", quantite=None, prix_unitaire_ttc=None, montant_ttc=3000000, nature="travaux",
                 urgence=True, motif_urgence="")
    with pytest.raises(sim.Refus):
        nouvelle(validite_jours=150)
    with pytest.raises(sim.Refus):
        nouvelle(quantite=None, prix_unitaire_ttc=None)


def test_offres_fictives_reproductibles_avec_anomalies(client):
    i = nouvelle()
    db.executer("UPDATE sim_procedures SET graine=42 WHERE id=?", i)
    sim.generer_offres(i, "marches")
    os_ = sim.offres(i)
    assert len(os_) == 7 and all("(fictive)" in o["soumissionnaire"] for o in os_)
    assert {o["anomalie_prevue"] for o in os_} == {""} | {c for c, _, _ in sim.ANOMALIES}
    j = nouvelle()
    db.executer("UPDATE sim_procedures SET graine=42 WHERE id=?", j)
    sim.generer_offres(j, "marches")
    assert [o["montant_lu"] for o in sim.offres(j)] == [o["montant_lu"] for o in os_]
    s = sim.charger(i)
    par = {o["anomalie_prevue"]: sim.recevabilite(s, o) for o in os_}
    assert par["retard"]["ton"] == "danger" and par["sans_caution"]["ton"] == "danger"
    assert par["piece_fiscale"]["ton"] == "attention" and par[""]["ton"] == "ok"
    oab = next(o for o in os_ if o["anomalie_prevue"] == "anormalement_basse")
    assert sim.anormalement_basse(s, oab["id"]) and par["anormalement_basse"]["ton"] == "ok"  # signalee, pas eliminee


def parcours_complet(i):
    sim.generer_offres(i, "marches")
    s = sim.charger(i)
    conv, _ = cal.decaler(s["date_limite"], 5, "ouvrables", "avant")
    sim.seance(i, conv.isoformat(), 4, 4, True, "marches")
    s = sim.charger(i)
    for o in sim.offres(i):
        r = sim.recevabilite(s, o)
        if r["ton"] == "danger":
            with pytest.raises(sim.Refus):
                sim.decider(i, o["id"], "ecartee", "", "marches")  # motif obligatoire
            with pytest.raises(sim.Refus):
                sim.decider(i, o["id"], "retenue", "", "marches")  # motif de rejet constate
            sim.decider(i, o["id"], "ecartee", "Motif de rejet constaté à l'ouverture", "marches")
        elif o["anomalie_prevue"] == "piece_fiscale":
            with pytest.raises(sim.Refus):
                sim.decider(i, o["id"], "retenue", "", "marches")  # piece a completer d'abord
            sim.accorder_delai(i, o["id"], 5, "marches")
            sim.decider(i, o["id"], "retenue", "", "marches")
        elif o["anomalie_prevue"] == "anormalement_basse":
            with pytest.raises(sim.Refus):
                sim.decider(i, o["id"], "ecartee", "Prix anormalement bas", "marches")  # art. 65 : precisions d'abord
            sim.demander_precisions(i, o["id"], "marches")
            sim.decider(i, o["id"], "ecartee", "Prix anormalement bas, justifications insuffisantes", "marches")
        else:
            sim.decider(i, o["id"], "retenue", "", "marches")
    s = sim.charger(i)
    sim.etablir_rapport(i, s["date_simulee"], "marches")
    assert "PROJET A VALIDER" in sim.projet_rapport(sim.charger(i))
    s = sim.charger(i)
    if s["etape"] == "rapport":
        sim.enregistrer_avis(i, s["date_simulee"], "favorable", "marches")
    s = sim.charger(i)
    m = sim.synthese(s)[0]["moins_disante"]["offre"]["id"]
    sim.publier_resultat(i, m, s["date_simulee"], "marches")
    s = sim.charger(i)
    trop_tot, _ = cal.decaler(s["date_publication_resultat"], 4, "ouvrables", "apres")
    with pytest.raises(sim.Refus):
        sim.signer(i, trop_tot.isoformat(), "marches")
    mini, _ = cal.decaler(s["date_publication_resultat"], 5, "ouvrables", "apres")
    sim.signer(i, mini.isoformat(), "marches")
    sim.notifier(i, mini.isoformat(), "marches")
    return sim.charger(i)


def test_parcours_complet_simplifiee_et_appel_offres(client):
    s = parcours_complet(nouvelle())
    assert s["etape"] == "notifiee"
    ao = parcours_complet(nouvelle(objet="Travaux de voirie", quantite=None, prix_unitaire_ttc=None, montant_ttc=3000000,
                                   nature="travaux"))
    assert ao["etape"] == "notifiee" and ao["avis_commission"] == "favorable"
    textes = " ".join(e["texte"] for e in sim.chronologie(ao["id"]))
    assert "20 jours" in textes and "notifié" in textes


def test_isolation_des_donnees_reelles(client):
    avant = (db.valeur("SELECT COUNT(*) FROM procedures"), db.valeur("SELECT COUNT(*) FROM offres"), len(moteur.alertes()),
             json.dumps(pilotage.indicateurs(), default=str, sort_keys=True))
    parcours_complet(nouvelle())
    apres = (db.valeur("SELECT COUNT(*) FROM procedures"), db.valeur("SELECT COUNT(*) FROM offres"), len(moteur.alertes()),
             json.dumps(pilotage.indicateurs(), default=str, sort_keys=True))
    assert avant == apres


def test_pages_et_droits(client):
    from afi import auth
    for login, role in (("membre_com", "commission"), ("directeur", "dg")):
        if not db.ligne("SELECT id FROM utilisateurs WHERE login=?", login):
            auth.creer_utilisateur(login, login, role, "motdepasse-test")
    # publication de l'avis : acheteur public seulement (art. 53) -> service des marches ou Direction Generale
    for login in ("lecteur", "tech", "membre_com"):
        connecter(client, login)
        r = client.get("/simulation/nouvelle?objet=40+ordinateurs&quantite=40&prix=2500")
        assert r.status_code == 200 and "Publication réservée" in r.text and "Publier (simulation)" not in r.text
        r = client.post("/simulation/nouvelle", data={"objet": "40 ordinateurs", "quantite": "40", "prix": "2500"},
                        follow_redirects=False)
        assert r.status_code == 403
    connecter(client, "marches")
    r = client.post("/simulation/nouvelle", data={"objet": "40 ordinateurs", "quantite": "40", "prix": "2500"},
                    follow_redirects=False)
    sid = int(r.headers["location"].split("/")[-1])
    for onglet in ("avis", "offres", "ouverture", "evaluation", "attribution", "chronologie"):
        assert client.get("/simulation/%d?onglet=%s" % (sid, onglet)).status_code == 200
    client.post("/simulation/%d/action" % sid, data={"action": "offres"})
    assert "(fictive)" in client.get("/simulation/%d?onglet=offres" % sid).text
    # la Direction Generale ne joue pas la commission ; la signature lui est reservee (art. 74)
    connecter(client, "directeur")
    assert client.post("/simulation/%d/action" % sid, data={"action": "seance"}).status_code == 403
    connecter(client, "marches")
    assert client.post("/simulation/%d/action" % sid, data={"action": "signer", "date": "2027-01-10"}).status_code == 403
    connecter(client, "tech")  # autre utilisateur sans droit de voir toutes les simulations
    assert client.get("/simulation/%d" % sid).status_code == 403
    connecter(client, "marches")
    assert "Simulation TUNEPS" in client.get("/simulation").text
    # creation d'une procedure reelle : service des marches seulement (la commission ne lance pas la procedure)
    connecter(client, "membre_com")
    assert client.get("/procedures/nouvelle").status_code == 403
    connecter(client, "marches")
    assert client.get("/procedures/nouvelle").status_code == 200


def test_bouton_sous_la_reponse_et_outil_lecture(client):
    connecter(client, "marches")
    fil = "fil-simulation"
    for outils, attendu in ((
            [{"outil": "preparer_marche", "arguments": {"objet": "40 ordinateurs", "quantite": 40, "prix_unitaire_ttc": 2500}}], True),
            ([{"outil": "preparer_marche", "arguments": {"objet": "40 ordinateurs"}}], False)):
        db.executer("DELETE FROM assistant_journal WHERE fil=?", fil)
        db.executer("INSERT INTO assistant_journal(date, utilisateur, question, reponse, sources, outils, modele, duree, fil) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", db.maintenant(), "marches", "J'ai besoin de 40 ordinateurs", "Réponse",
                    "[]", json.dumps(outils), "essai", 1, fil)
        from afi import web
        conv = [dict(x, sources=[], outils=json.loads(x["outils"])) for x in
                db.lignes("SELECT * FROM assistant_journal WHERE fil=?", fil)]
        html = web.TPL.env.get_template("_echanges.html").render(conversation=conv, t=lambda x: x, peut=lambda a: True)
        assert ("/simulation/nouvelle?" in html) == attendu
        html = web.TPL.env.get_template("_echanges.html").render(conversation=conv, t=lambda x: x, peut=lambda a: False)
        assert "/simulation/nouvelle?" not in html and (("réservée à l" in html) == attendu)
    # preparer_marche : quantite x prix calcule par l'outil, pas par le modele
    se = assistant.Session("marches")
    res = se.executer("preparer_marche", {"objet": "Acquisition de 40 ordinateurs", "quantite": 40, "prix_unitaire_ttc": 2500})
    assert res["type_procedure"] == "simplifiee" and "100 000" in res["estimation_calculee"] and res["simulation_tuneps"]
    i = nouvelle()
    sim.generer_offres(i, "marches")
    lu = se.executer("lire_simulation", {"id": i})
    assert lu["simulation"].startswith("SIM-") and len(lu["offres"]) == 7 and "fictives" in lu["avertissement"]
    assert sim.charger(i)["etape"] == "offres_recues"  # lecture seule


def test_estimation_lisible_dans_une_question_d_appel_d_offres(client):
    from afi import confidentialite
    assert confidentialite.masquer_montants_offre("Appel d'offres de travaux de 300 000 DT : quelle procédure ?")[1] == 0
    assert confidentialite.masquer_montants_offre("L'offre de 480 000 DT dans l'appel d'offres 12/2026")[1] == 1


def test_portail_simule_donnees_de_demonstration(client):
    from afi import portail
    connecter(client, "marches")
    r = client.get("/portail")
    assert r.status_code == 200 and "pas TUNEPS" in r.text and 'class="lateral"' not in r.text  # site distinct, sans la barre de l'application
    tous = portail.avis()
    demo = {a["id"]: a for a in tous if a["source"] == "demo"}
    assert len(demo) == 10 and {a["etat"] for a in demo.values()} >= {"en_cours", "ouvert", "attribue", "infructueux", "annule",
                                                                      "attribue_partiel"}
    assert demo["D01"]["offres"] == [] and "scellées" in client.get("/portail/avis/D01").text  # offres non visibles avant l'ouverture
    tons = [o["controle"]["ton"] for o in demo["D02"]["offres"]]
    assert len(tons) == 7 and tons.count("danger") == 2 and "ok" in tons  # tardive et sans cautionnement : rejet
    assert any(f["point"].startswith("Offre potentiellement anormalement basse") for o in demo["D02"]["offres"] for f in o["financier"])
    assert any(f["point"].startswith("Correction") for o in demo["D02"]["offres"] for f in o["financier"])
    assert all(o["controle"]["ton"] == "danger" for o in demo["D05"]["offres"])  # infructueux : aucune offre recevable
    assert all(o["caution"] == "dispense" and o["controle"]["ton"] == "ok" for o in demo["D04"]["offres"])  # etudes, art. 57
    assert demo["D03"]["resultat"]["montant"] == min(o["corrige"] for o in demo["D03"]["offres"] if o["decision"] == "retenue")
    assert {o["lot"] for o in demo["D08"]["offres"]} == {1, 2}
    for ident in demo:
        assert client.get("/portail/avis/" + ident).status_code == 200
    assert [a["id"] for a in portail.filtrer(tous, etat="infructueux") if a["source"] == "demo"] == ["D05"]
    assert client.get("/portail/avis/D99").status_code == 404
    ao = portail.filtrer(tous, mode="ao")  # rubriques Avis A.O / Consultations, comme le portail national
    assert ao and all(a["type"] == "appel_offres" for a in ao)
    assert all(a["type"] != "appel_offres" for a in portail.filtrer(tous, mode="consultation"))
    st = portail.statistiques(tous)
    assert st["ao"] + st["consultation"] == len(tous) and st["fournisseurs"] > 0
    accueil = client.get("/portail").text
    assert "Appels d’offres récents" in accueil and "Consultations récentes" in accueil
    r = client.get("/portail?mode=ao")
    assert r.status_code == 200 and "Filtre de recherche" in r.text and "DEMO-01/" not in r.text  # D01 : procedure simplifiee


def test_portail_affiche_les_simulations(client):
    i = nouvelle(utilisateur="marches")
    connecter(client, "marches")
    assert ("SIM-%d/" % i) in client.get("/portail").text
    r = client.get("/portail/avis/S%d" % i)
    assert r.status_code == 200 and "/simulation/%d" % i in r.text
    sim.generer_offres(i, "marches")
    assert "(fictive)" in client.get("/portail/avis/S%d" % i).text
    connecter(client, "tech")  # simulation d'un autre utilisateur : non affichee
    assert client.get("/portail/avis/S%d" % i).status_code == 404

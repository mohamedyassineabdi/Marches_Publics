"""Espace des commissions : missions par procedure, etats et echeances, avancement, livrables, alertes, assistant."""
import pytest

from conftest import connecter
from afi import assistant, auth, db, notifications
from afi import suivi_commissions as sc


def procedure(**k):
    d = dict(reference="TC-%d/2026" % (db.valeur("SELECT COUNT(*) FROM procedures") + 1), objet="Travaux d'essai commissions",
             nature="travaux", type_procedure="appel_offres", estimation_ttc=3000000, annee=2026,
             date_limite_offres="2026-10-20", date_ouverture="2026-10-20")
    d.update(k)
    return db.inserer("procedures", d)


def commission(type_):
    return db.valeur("SELECT id FROM commissions WHERE type=?", type_)


def test_proposition_et_rattachement(client):
    pid = procedure()
    p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
    prop = sc.proposer(p)
    assert set(prop) == {"ouverture", "evaluation", "controle", "conseil"}
    assert sc.affecter_proposition(pid, "marches") == 4
    with pytest.raises(sc.Refus):
        sc.affecter(pid, "evaluation", commission("conseil"), "marches")  # type de commission incompatible
    ps = procedure(type_procedure="simplifiee", estimation_ttc=300000)
    prop = sc.proposer(db.ligne("SELECT * FROM procedures WHERE id=?", ps))
    assert prop["ouverture"] == prop["evaluation"] == commission("achats_simplifiee")
    assert sc.missions_pour({"type_procedure": "consultation"}) == []


def test_etats_echeances_et_avancement(client):
    pid = procedure(date_envoi_evaluation="2026-10-22")
    sc.affecter_proposition(pid, "marches")
    t = {x["mission"]: x for x in sc.taches(procedure_id=pid)}
    assert t["ouverture"]["etat"]["code"] == "remis"  # ouverture passee (date saisie)
    ev = t["evaluation"]
    assert ev["etat"]["code"] == "a_faire" and ev["etat"]["echeance"] is None  # delai interne inactif : pas d'echeance inventee
    assert t["controle"]["etat"]["code"] == "en_attente" and t["conseil"]["etat"]["code"] == "en_attente"
    with pytest.raises(sc.Refus):
        sc.declarer(ev["id"], "marches", "bloque", 40, "")  # blocage obligatoire
    with pytest.raises(sc.Refus):
        sc.declarer(ev["id"], "marches", "en_cours", 140)
    sc.declarer(ev["id"], "marches", "bloque", 40, "Pièce attendue d'un soumissionnaire", "2026-12-10", "relance faite")
    ev = sc.tache(ev["id"])
    assert ev["etat"]["code"] == "bloque" and ev["etat"]["objectif"].isoformat() == "2026-12-10"
    sc.declarer(ev["id"], "marches", "en_cours", 60, "", "2026-11-20")  # fin prevue depassee
    ev = sc.tache(ev["id"])
    assert ev["etat"]["code"] == "en_retard" and ev["etat"]["jours"] == 7
    assert len(sc.historique(ev["id"])) == 2


def test_depot_livrables_et_echeance_art72(client):
    pid = procedure(date_envoi_evaluation="2026-10-22")
    sc.affecter_proposition(pid, "marches")
    t = {x["mission"]: x for x in sc.taches(procedure_id=pid)}
    with pytest.raises(sc.Refus):
        sc.deposer(t["controle"]["id"], "marches", "avis.pdf", b"%PDF-1.4 avis", "2026-11-20", "favorable")  # rapport absent
    with pytest.raises(sc.Refus):
        sc.deposer(t["evaluation"]["id"], "marches", "rapport.pdf", b"%PDF-1.4", "2026-12-30")  # date future
    sc.deposer(t["evaluation"]["id"], "marches", "rapport.pdf", b"%PDF-1.4 rapport", "2026-11-02", "", True)
    p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
    assert p["date_rapport_evaluation"] == "2026-11-02"
    piece = db.ligne("SELECT * FROM pieces WHERE objet='procedure' AND objet_id=? AND type_piece='rapport_evaluation'", pid)
    assert piece and piece["confidentiel"] == 1
    assert sc.tache(t["evaluation"]["id"])["etat"]["code"] == "remis"
    db.modifier("procedures", pid, {"date_dossier_complet": "2026-11-03"})
    ctl = sc.tache(t["controle"]["id"])
    assert ctl["etat"]["echeance"].isoformat() == "2026-11-23" and ctl["etat"]["code"] == "en_retard"  # 20 j (art. 72)
    with pytest.raises(sc.Refus):
        sc.deposer(ctl["id"], "marches", "avis.pdf", b"%PDF-1.4 avis", "2026-11-25", "")  # sens de l'avis obligatoire
    sc.deposer(ctl["id"], "marches", "avis.pdf", b"%PDF-1.4 avis", "2026-11-25", "favorable")
    ctl = sc.tache(ctl["id"])
    assert ctl["etat"]["code"] == "remis_en_retard" and ctl["etat"]["jours"] == 2
    assert db.valeur("SELECT avis_commission FROM procedures WHERE id=?", pid) == "favorable"
    assert sc.tache(t["conseil"]["id"])["etat"]["code"] == "a_faire"


def test_alertes_par_commission_et_escalade(client):
    pid = procedure(date_envoi_evaluation="2026-10-22")
    sc.affecter_proposition(pid, "marches")
    ev = next(x for x in sc.taches(procedure_id=pid) if x["mission"] == "evaluation")
    sc.declarer(ev["id"], "marches", "en_cours", 50, "", "2026-11-10")  # 17 jours de retard au 27/11
    if not db.ligne("SELECT id FROM utilisateurs WHERE login='membre_eval'"):
        auth.creer_utilisateur("membre_eval", "Membre évaluation", "commission", "motdepasse-test")
    mid = db.inserer("membres_commission", {"commission_id": ev["commission_id"], "nom": "Membre évaluation", "actif": 1,
                                            "login": "membre_eval"})
    membre = db.ligne("SELECT * FROM utilisateurs WHERE login='membre_eval'")
    al = [a for a in notifications.alertes_commissions(membre) if a["objet_id"] == ev["id"]]
    assert al and al[0]["etat"] == "escalade" and al[0]["lien"] == "/commissions/taches/%d" % ev["id"]
    assert any(e["cle"] == al[0]["cle"] for e in notifications.cloche(membre)["elements"])
    sujet, texte = notifications.composer(membre, [], al)
    assert "Commissions" in texte and "/commissions/taches/%d" % ev["id"] in texte
    lecteur = db.ligne("SELECT * FROM utilisateurs WHERE login='lecteur'")
    assert not [a for a in notifications.alertes_commissions(lecteur) if a["objet_id"] == ev["id"]]
    connecter(client, "membre_eval")
    r = client.get("/notifications/ouvrir?cle=" + al[0]["cle"], follow_redirects=False)
    assert r.headers["location"] == "/commissions/taches/%d" % ev["id"]
    db.executer("DELETE FROM membres_commission WHERE id=?", mid)


def test_pages_et_droits(client):
    pid = procedure()
    connecter(client, "marches")
    assert client.get("/procedures/%d/commissions" % pid).status_code == 200
    client.post("/procedures/%d/commissions" % pid, data={"action": "proposer"})
    tid = next(x["id"] for x in sc.taches(procedure_id=pid) if x["mission"] == "evaluation")
    assert "Rapport d" in client.get("/commissions/taches/%d" % tid).text
    assert client.get("/espace-commissions").status_code == 200
    assert client.get("/commissions/%d" % commission("evaluation")).status_code == 200
    client.post("/commissions/taches/%d/avancement" % tid, data={"statut": "en_cours", "avancement_pct": "30"})
    assert sc.tache(tid)["avancement_pct"] == 30
    connecter(client, "lecteur")  # ni membre ni service des marches
    r = client.post("/commissions/taches/%d/avancement" % tid, data={"statut": "en_cours", "avancement_pct": "90"})
    assert r.status_code == 403 and sc.tache(tid)["avancement_pct"] == 30
    assert client.get("/commissions/taches/%d" % tid).status_code == 200  # consultation possible


def test_outil_assistant_lecture_seule(client):
    pid = procedure(date_envoi_evaluation="2026-10-22")
    sc.affecter_proposition(pid, "marches")
    se = assistant.Session("marches")
    res = se.executer("suivi_commissions", {"procedure_id": pid})
    assert len(res["taches"]) == 4 and res["commissions"] and "méthode" not in res
    assert all("contenu" not in t for t in res["taches"])
    assert {t["livrable"] for t in res["taches"]} >= {"Rapport d'évaluation des offres", "Avis de la commission de contrôle"}

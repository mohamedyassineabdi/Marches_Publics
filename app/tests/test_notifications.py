"""Cloche de notification et alertes dediees par role."""
import datetime

from conftest import connecter
from afi import auth, db, moteur, notifications


def fausse(code, etat="imminente", objet_id=1, jours=3):
    return {"code": code, "etat": etat, "objet": "marche", "objet_id": objet_id, "jours": jours, "lien": "/marches/1",
            "echeance": datetime.date(2026, 12, 1), "libelle": code, "titre": "M %d" % objet_id}


ALERTES = [fausse(c) for c in ("MANDATEMENT", "PAIEMENT", "GARANTIE_ECH", "CONSTAT_TRAVAUX", "EXEC_FIN", "VAL_FIN",
                               "AVIS_CONTROLE", "RD_EXAMEN", "SIGN_DELAI", "PLAN_ANNONCE")] + [
    fausse("PLAN_ANNONCE", "escalade", 2, 40), fausse("VAL_FIN", "depassee", 3, 2)]


def codes(role):
    return {a["code"] for a in notifications.alertes_pour({"role": role}, ALERTES)}


def test_chaque_role_recoit_les_alertes_de_son_service(client):
    assert codes("financier") == {"MANDATEMENT", "PAIEMENT", "GARANTIE_ECH", "CONSTAT_TRAVAUX"}
    assert codes("technique") == {"EXEC_FIN", "CONSTAT_TRAVAUX"}
    assert codes("commission") == {"AVIS_CONTROLE", "RD_EXAMEN"}
    assert codes("juridique") == {"AVIS_CONTROLE", "RD_EXAMEN", "SIGN_DELAI"}
    assert len(notifications.alertes_pour({"role": "marches"}, ALERTES)) == len(ALERTES)
    dg = notifications.alertes_pour({"role": "dg"}, ALERTES)
    assert {a["etat"] for a in dg} == {"escalade", "depassee"} and len(dg) == 2
    assert codes("admin") == codes("lecteur") == set()
    # une escalade hors du service n'est pas envoyee au service financier
    assert "PLAN_ANNONCE" not in codes("financier")
    assert notifications.perimetre("financier")["dedie"] and "paiement" in notifications.perimetre("financier")["resume"]


def test_cle_change_quand_l_echeance_s_aggrave():
    a = fausse("PAIEMENT")
    assert notifications.cle(a) != notifications.cle(dict(a, etat="depassee"))
    assert notifications.cle(a) != notifications.cle(dict(a, echeance=datetime.date(2026, 12, 9)))
    assert notifications.quand(a) == "Dans 3 jours"
    assert notifications.quand(dict(a, etat="depassee", jours=1)) == "En retard de 1 jour"


def test_cloche_lecture_et_ouverture(client):
    if not db.ligne("SELECT id FROM utilisateurs WHERE login='marches2'"):
        auth.creer_utilisateur("marches2", "Agent Marchés", "marches", "motdepasse-test")
    connecter(client, "marches2")
    u = db.ligne("SELECT * FROM utilisateurs WHERE login='marches2'")
    c = notifications.cloche(u)
    # echeances des procedures et des marches, plus les alertes de l'espace des commissions (retards, blocages)
    assert c["total"] == len(moteur.alertes()) + len(notifications.alertes_commissions(u)) > 0 and c["non_lues"] == c["total"]
    html = client.get("/").text
    assert "data-cloche" in html and "cloche-compte" in html and "Tout marquer comme lu" in html
    premier = c["elements"][0]
    r = client.get("/notifications/ouvrir", params={"cle": premier["cle"]}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == premier["lien"]
    assert notifications.cloche(u)["non_lues"] == c["total"] - 1
    # cle inconnue : aucune redirection vers une adresse fournie
    r = client.get("/notifications/ouvrir", params={"cle": "x|y|//exemple.test"}, follow_redirects=False)
    assert r.headers["location"] == "/alertes?vue=moi"
    r = client.post("/notifications/tout-lu", data={"retour": "//exemple.test"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert notifications.cloche(u)["non_lues"] == 0
    assert "cloche-compte" not in client.get("/").text


def test_roles_sans_alerte_et_page_mes_alertes(client):
    if not db.ligne("SELECT id FROM utilisateurs WHERE login='finance'"):
        auth.creer_utilisateur("finance", "Agent Finances", "financier", "motdepasse-test")
    connecter(client, "finance")
    r = client.get("/alertes")
    assert r.status_code == 200 and "Mes alertes" in r.text and "paiement" in r.text
    assert 'aria-current=page' in r.text and "Toutes les alertes" in r.text
    attendu = len(notifications.alertes_pour({"role": "financier"}, moteur.alertes()))
    assert "Mes alertes ({})".format(attendu) in r.text
    toutes = client.get("/alertes?vue=toutes").text
    assert "Toutes les alertes ({})".format(len(moteur.alertes())) in toutes
    connecter(client, "lecteur")
    html = client.get("/").text
    assert "data-cloche" in html and "ne reçoit pas d" in html and "cloche-compte" not in html
    client.cookies.clear()
    assert "data-cloche" not in client.get("/login").text


def _ech(code="MANDATEMENT", echeance=datetime.date(2026, 11, 1), fait=None, etat="escalade", actif=True):
    return {"code": code, "objet": "marche", "objet_id": 7, "echeance": echeance, "fait": fait, "etat": etat,
            "actif": actif, "libelle": code, "titre": "M 7", "lien": "/marches/7", "jours": 0}


def test_historique_reconstitue_les_niveaux_successifs(client):
    # date du jour des tests : 27/11/2026 ; escalade au-dela de 10 jours ; rappel MANDATEMENT : 5 jours
    fin = {"role": "financier", "login": "h1"}
    h = notifications.historique(fin, [_ech()])
    assert [(x["niveau"], x["date_notification"].isoformat()) for x in h] == [
        ("escalade", "2026-11-12"), ("depassee", "2026-11-02"), ("aujourd'hui", "2026-11-01"), ("imminente", "2026-10-27")]
    assert h[0]["cle"] == notifications.cle(dict(_ech(), etat="escalade"))  # meme cle que la notification en cours
    # tenue avec retard : les niveaux s'arretent a la date du fait
    h = notifications.historique(fin, [_ech(fait=datetime.date(2026, 11, 4), etat="tenue en retard")])
    assert [x["niveau"] for x in h] == ["tenue en retard", "depassee", "aujourd'hui", "imminente"]
    assert h[0]["quand"] == "Tenue avec 3 jours de retard"
    # tenue avant le rappel : une seule notification
    h = notifications.historique(fin, [_ech(fait=datetime.date(2026, 10, 1), etat="respectee")])
    assert [x["niveau"] for x in h] == ["respectee"]
    # ecartes : hors service, regle inactive, sans objet, jalon, echeance future, plus d'un an
    for e in (_ech(code="PLAN_ANNONCE"), _ech(actif=False), _ech(etat="sans objet"), _ech(etat="jalon passe"),
              _ech(echeance=datetime.date(2027, 3, 1), etat="a venir"),
              _ech(echeance=datetime.date(2025, 6, 1), fait=datetime.date(2025, 6, 1), etat="respectee")):
        assert notifications.historique(fin, [e]) == []
    # la DG ne garde que les depassements et les escalades
    assert [x["niveau"] for x in notifications.historique({"role": "dg", "login": "h2"}, [_ech()])] == ["escalade", "depassee"]
    assert notifications.historique({"role": "lecteur", "login": "h3"}, [_ech()]) == []


def test_cloche_et_page_historique(client):
    if not db.ligne("SELECT id FROM utilisateurs WHERE login='marches3'"):
        auth.creer_utilisateur("marches3", "Agent Historique", "marches", "motdepasse-test")
    connecter(client, "marches3")
    u = db.ligne("SELECT * FROM utilisateurs WHERE login='marches3'")
    c = notifications.cloche(u)
    en_cours = {e["cle"] for e in c["elements"]}
    assert c["anciennes"] and not en_cours & {a["cle"] for a in c["anciennes"]}
    dates = [a["date_notification"] for a in c["anciennes"]]
    assert dates == sorted(dates, reverse=True)
    html = client.get("/").text
    assert "Plus anciennes" in html and "cloche-date" in html
    r = client.get("/alertes/historique")
    assert r.status_code == 200 and "Historique des notifications" in r.text and "histoire-mois" in r.text
    ancienne = c["anciennes"][0]
    r = client.get("/notifications/ouvrir", params={"cle": ancienne["cle"]}, follow_redirects=False)
    assert r.headers["location"] == ancienne["lien"]


def test_courriel_d_essai(client, monkeypatch):
    import smtplib
    envoyes = []

    class FauxSMTP:
        refuser = False

        def __init__(self, hote, port, timeout=30):
            self.hote = hote

        def starttls(self, context=None):
            pass

        def login(self, compte, mdp):
            if FauxSMTP.refuser:
                raise smtplib.SMTPAuthenticationError(535, b"refuse")

        def send_message(self, msg):
            envoyes.append(msg)

        def quit(self):
            pass

    monkeypatch.setattr(notifications.smtplib, "SMTP", FauxSMTP)
    u = {"login": "marches", "role": "marches", "nom": "Agent"}
    for cle, val in (("smtp_hote", ""), ("smtp_utilisateur", "")):
        db.executer("UPDATE parametres SET valeur=? WHERE cle=?", val, cle)
    monkeypatch.delenv("SMTP_MOT_DE_PASSE", raising=False)
    monkeypatch.setattr(notifications.config, "reglages", lambda: {})
    ok, msg = notifications.envoyer_essai(u, "essai@exemple.test")
    assert not ok and "serveur SMTP" in msg and "SMTP_MOT_DE_PASSE" in msg and not envoyes
    assert not notifications.envoyer_essai(u, "pas une adresse\nBcc: x@y.z")[0]
    db.executer("UPDATE parametres SET valeur='smtp.exemple.test' WHERE cle='smtp_hote'")
    db.executer("UPDATE parametres SET valeur='envoi@exemple.test' WHERE cle='smtp_utilisateur'")
    monkeypatch.setenv("SMTP_MOT_DE_PASSE", "secret-de-test")
    assert notifications.etat_smtp()["pret"]
    ok, msg = notifications.envoyer_essai(u, "essai@exemple.test")
    assert ok and len(envoyes) == 1 and envoyes[0]["To"] == "essai@exemple.test"
    assert envoyes[0]["Subject"].startswith("[ESSAI]") and "non valid" not in envoyes[0].get_content()
    FauxSMTP.refuser = True
    ok, msg = notifications.envoyer_essai(u, "essai@exemple.test")
    assert not ok and "mot de passe d'application" in msg
    assert db.ligne("SELECT statut FROM notifications ORDER BY id DESC")["statut"] == "echec"
    # par la page : un utilisateur non administrateur ne peut ecrire qu'a sa propre adresse
    FauxSMTP.refuser = False
    db.executer("UPDATE utilisateurs SET email='marches@exemple.test' WHERE login='marches'")
    connecter(client, "marches")
    assert "Envoi configuré" in client.get("/notifications").text
    client.post("/notifications", data={"essai": "1", "adresse": "autre@exemple.test"})
    assert envoyes[-1]["To"] == "marches@exemple.test"
    for cle in ("smtp_hote", "smtp_utilisateur"):
        db.executer("UPDATE parametres SET valeur='' WHERE cle=?", cle)

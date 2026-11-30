"""Lot 4 (audit des cahiers) : execution (interets moratoires, art. 84-85, art. 103, art. 108), delais impartis en
passation (art. 60, questions, reserves), suivi de l'attribution (art. 62 et 76)."""
import datetime

from conftest import connecter
from afi import db, execution, moteur, regles

D = datetime.date


def nouveau_marche(**k):
    d = {"reference": "T-%s" % datetime.datetime.now().timestamp(), "objet": "Essai", "nature": "travaux",
         "montant_ttc": 1_000_000, "montant_ht": 840_336, "delai_jours": 100}
    d.update(k)
    return db.ligne("SELECT * FROM marches WHERE id=?", db.inserer("marches", d))


def test_interets_moratoires_art_101_a_103(client):
    m = nouveau_marche()
    db.executer("UPDATE parametres SET valeur='' WHERE cle='tmm_pct'")
    # travaux : depot 01/09, constatation 19/09 (limite 09/09 -> 10 jours) ; mandatement 30/10 (limite 19/10 -> 11 jours)
    db.inserer("decomptes", {"marche_id": m["id"], "numero": "1", "date_depot": "2026-09-01", "date_constatation": "2026-09-19",
                             "montant": 100_000, "date_mandatement": "2026-10-30", "statut": "mandate"})
    r = execution.interets_moratoires(m, aujourdhui=D(2026, 11, 27))
    assert [(p["article"], p["jours"]) for p in r["periodes"]] == [("art. 101", 10), ("art. 103", 11)]
    assert r["manque_taux"] and r["total"] == 0
    assert any("TMM" in c for c in moteur.controles_marche(m))
    db.executer("UPDATE parametres SET valeur='7.5' WHERE cle='tmm_pct'")
    r = execution.interets_moratoires(m, aujourdhui=D(2026, 11, 27))
    assert r["periodes"][0]["interets"] == round(100_000 * 7.5 / 100 * 10 / 365, 3)
    assert r["total"] == round(100_000 * 0.075 * 10 / 365, 3) + round(100_000 * 0.075 * 11 / 365, 3)
    db.executer("UPDATE parametres SET valeur='' WHERE cle='tmm_pct'")


def test_motifs_regularisation_et_45_jours(client):
    m = nouveau_marche(nature="fournitures_services", mod_batiment_civil=1)
    # motifs notifies le 20/10 (limite 15/10 -> 5 jours) ; mandatement suspendu tant que le dossier n'est pas regularise
    did = db.inserer("decomptes", {"marche_id": m["id"], "numero": "2", "date_depot": "2026-09-01",
                                   "date_constatation": "2026-09-30", "montant": 50_000, "date_motifs": "2026-10-20"})
    r = execution.interets_moratoires(m, aujourdhui=D(2026, 11, 27))
    assert ("art. 102", 5) in [(p["article"], p["jours"]) for p in r["periodes"]]
    assert not [p for p in r["periodes"] if p["article"] == "art. 103"]
    assert not [e for e in moteur.echeances_marche(m) if e["code"] == "MANDATEMENT"]
    # regularise le 01/10... -> 45 jours (batiment civil, maitre d'ouvrage delegue)
    db.executer("UPDATE decomptes SET date_regularisation='2026-10-01' WHERE id=?", did)
    e = [e for e in moteur.echeances_marche(m) if e["code"] == "MANDATEMENT"][0]
    assert e["echeance"] == D(2026, 11, 15) and "45 jours" in e["note"]


def test_variations_dans_la_masse(client):
    m = nouveau_marche()
    db.inserer("avenants", {"marche_id": m["id"], "numero": "1", "montant": 150_000, "avis_requis": 1, "avis": "favorable"})
    assert execution.variations_masse(m)["constats"] == []
    db.inserer("avenants", {"marche_id": m["id"], "numero": "2", "montant": 30_000, "avis_requis": 1, "avis": "favorable"})
    v = execution.variations_masse(m)
    assert v["taux_avenants"] == 18.0 and "proche de la limite" in v["constats"][0]
    db.inserer("avenants", {"marche_id": m["id"], "numero": "3", "montant": 40_000, "changement_nature": 1})
    v = execution.variations_masse(m)
    assert any("au-delà de la limite de 20 %" in c and "art. 85" in c and "45 jours" in c for c in v["constats"])
    assert any("changement dans la nature" in c for c in v["constats"])
    # limite propre au cahier des charges
    db.executer("UPDATE marches SET limite_variation_pct=25 WHERE id=?", m["id"])
    m = db.ligne("SELECT * FROM marches WHERE id=?", m["id"])
    assert not [c for c in execution.variations_masse(m)["constats"] if "au-delà" in c]
    # diminution par le decompte final
    m2 = nouveau_marche()
    db.inserer("decomptes", {"marche_id": m2["id"], "type": "final", "montant": 700_000})
    assert any("diminution" in c and "indemnité" in c for c in execution.variations_masse(m2)["constats"])


def test_restitution_cautionnement_definitif(client):
    assert execution.ajouter_mois(D(2026, 10, 31), 4) == D(2027, 2, 28)
    m = nouveau_marche(date_reception_provisoire="2026-03-10", date_reception_definitive="2027-03-10")
    db.inserer("garanties", {"marche_id": m["id"], "type": "definitive", "montant": 30_000})
    assert any("Régime de garantie" in c for c in moteur.controles_marche(m))
    for regime, attendu in (("sans_delai_garantie", D(2026, 7, 10)), ("garantie_sans_retenue", D(2027, 7, 10)),
                            ("retenue_apres_provisoire", D(2026, 4, 10)), ("retenue_apres_definitive", D(2027, 4, 10))):
        db.executer("UPDATE marches SET regime_garantie=? WHERE id=?", regime, m["id"])
        mm = db.ligne("SELECT * FROM marches WHERE id=?", m["id"])
        e = [e for e in moteur.echeances_marche(mm) if e["code"] == "CAUTION_DEF_RESTIT"]
        assert e and e[0]["echeance"] == attendu and "art. 108" in " ".join(e[0]["etapes"]), regime
    db.executer("UPDATE garanties SET date_mainlevee='2026-04-12', statut='restituee' WHERE marche_id=?", m["id"])
    db.executer("UPDATE marches SET regime_garantie='retenue_apres_provisoire' WHERE id=?", m["id"])
    e = [e for e in moteur.echeances_marche(db.ligne("SELECT * FROM marches WHERE id=?", m["id"]))
         if e["code"] == "CAUTION_DEF_RESTIT"][0]
    assert e["etat"] == "tenue en retard"


def test_delais_impartis_en_passation(client):
    p = db.ligne("SELECT * FROM procedures ORDER BY id LIMIT 1")
    db.executer("DELETE FROM evenements WHERE procedure_id=?", p["id"])
    db.inserer("evenements", {"procedure_id": p["id"], "type": "demande de pieces manquantes", "date": "2026-11-20",
                              "date_limite": "2026-11-30", "piece": "lettre 12"})
    db.inserer("evenements", {"procedure_id": p["id"], "type": "question d'un soumissionnaire", "date": "2026-11-01",
                              "date_limite": "2026-11-05"})
    db.inserer("evenements", {"procedure_id": p["id"], "type": "reponse / eclaircissement", "date": "2026-11-04"})
    db.inserer("evenements", {"procedure_id": p["id"], "type": "reserves de la commission", "date": "2026-11-02"})
    ech = {e["code"]: e for e in moteur.echeances_procedure(p)}
    assert ech["PIECES_COMPL"]["echeance"] == D(2026, 11, 30) and ech["PIECES_COMPL"]["etat"] == "a venir"
    assert ech["REPONSE_QUESTION"]["etat"] == "respectee"
    assert "LEVEE_RESERVES" not in ech  # aucun delai saisi : aucune echeance inventee
    connecter(client, "marches")
    html = client.get("/procedures/%d" % p["id"]).text
    assert "sans date limite" in html and "Remise des pi" in html
    db.executer("DELETE FROM evenements WHERE procedure_id=?", p["id"])


def test_suivi_attribution_art_62_et_76(client):
    p = db.ligne("SELECT p.* FROM procedures p JOIN lots l ON l.procedure_id=p.id WHERE l.titulaire<>'' "
                 "AND l.infructueux=0 LIMIT 1")
    db.inserer("garanties", {"procedure_id": p["id"], "type": "provisoire", "montant": 1000})
    connecter(client, "marches")
    html = client.get("/procedures/%d" % p["id"]).text
    assert "art. 62" in html and "art. 76" in html
    db.inserer("evenements", {"procedure_id": p["id"], "type": "information des soumissionnaires ecartes",
                              "date": "2026-11-01"})
    db.inserer("evenements", {"procedure_id": p["id"], "type": "restitution des cautions provisoires", "date": "2026-11-02"})
    html = client.get("/procedures/%d" % p["id"]).text
    assert "art. 62" not in html.split("Sections de la fiche")[0] and "(art. 76)" not in html
    db.executer("DELETE FROM evenements WHERE procedure_id=?", p["id"])
    db.executer("DELETE FROM garanties WHERE procedure_id=?", p["id"])


def test_categorie_imparti_et_tmm_par_la_finance(client):
    assert "imparti" in regles.CATEGORIES
    if not db.ligne("SELECT id FROM utilisateurs WHERE login='fin4'"):
        from afi import auth
        auth.creer_utilisateur("fin4", "Finances", "financier", "motdepasse-test")
    connecter(client, "fin4")
    client.post("/parametres", data={"tmm_pct": "7,99", "escalade_jours": "1"})
    assert db.parametre("tmm_pct") == "7,99" and db.parametre("escalade_jours") == "10"
    db.executer("UPDATE parametres SET valeur='' WHERE cle='tmm_pct'")


def test_import_des_marches_en_execution(client, tmp_path):
    import io
    import openpyxl
    from afi import import_execution
    wb = openpyxl.load_workbook(io.BytesIO(import_execution.generer_modele()))
    assert {"Marchés", "Ordres de service", "Décomptes", "Avenants", "Garanties", "Avancements"} <= set(wb.sheetnames)
    ref_ao = db.valeur("SELECT reference FROM procedures WHERE reference IS NOT NULL ORDER BY id")
    wb["Marchés"].append(["IMP-01", "Travaux d'essai", "Entreprise X", "Travaux", ref_ao, 840000, 1000000, 120,
                          "CCAG travaux 2011", 1000, 5, None, "retenue de garantie : 1 mois après la réception définitive",
                          "non", "Direction technique", datetime.datetime(2026, 5, 2)])
    wb["Marchés"].append(["IMP-02", None, "sans objet"])  # objet obligatoire manquant
    wb["Ordres de service"].append(["IMP-01", "1", "commencement", "03/05/2026", "démarrage"])
    wb["Décomptes"].append(["IMP-01", "1", "provisoire", datetime.datetime(2026, 9, 1), None, "100 000"])
    wb["Décomptes"].append(["INCONNU", "1"])
    wb["Avenants"].append(["IMP-01", "1", "prolongation", -50000, 30, "non", "oui"])
    wb["Garanties"].append(["IMP-01", "définitive", "CD-9", 30000, "Banque", None, None, None, "en cours"])
    wb["Avancements"].append(["IMP-01", datetime.datetime(2026, 10, 1), 35, 20, 40])
    wb["Garanties"].append(["IMP-01", "inconnue"])
    chemin = tmp_path / "execution.xlsx"
    wb.save(chemin)
    avant = db.valeur("SELECT COUNT(*) FROM marches")
    r = import_execution.importer_execution(chemin, "test", simulation=True)
    assert r["resume"]["feuilles"]["Marchés"]["crees"] == 1 and db.valeur("SELECT COUNT(*) FROM marches") == avant
    r = import_execution.importer_execution(chemin, "test")
    m = db.ligne("SELECT * FROM marches WHERE reference='IMP-01'")
    assert m and m["nature"] == "travaux" and m["ccag"] == "travaux_2011" and m["procedure_id"]
    assert m["regime_garantie"] == "retenue_apres_definitive" and m["mod_batiment_civil"] == 0 and m["delai_jours"] == 120
    assert db.valeur("SELECT montant FROM decomptes WHERE marche_id=?", m["id"]) == 100000
    assert db.valeur("SELECT montant FROM avenants WHERE marche_id=?", m["id"]) == -50000
    assert db.valeur("SELECT COUNT(*) FROM garanties WHERE marche_id=?", m["id"]) == 1
    messages = " ".join(a["message"] for a in db.lignes("SELECT message FROM anomalies WHERE import_id=?", r["import_id"]))
    assert "Objet obligatoire" in messages and "Marché inconnu" in messages and "valeur non reconnue" in messages
    assert moteur.retard_execution(m)["fin"]  # OS de commencement relie au delai
    # reimport : mise a jour sans doublon
    r = import_execution.importer_execution(chemin, "test")
    assert r["resume"]["feuilles"]["Décomptes"]["mis_a_jour"] == 1
    assert db.valeur("SELECT COUNT(*) FROM decomptes WHERE marche_id=?", m["id"]) == 1
    # page : modele telechargeable, import refuse au lecteur
    connecter(client, "tech")
    assert client.get("/import/modele-execution.xlsx").status_code == 200
    connecter(client, "lecteur")
    with open(chemin, "rb") as fh:
        assert client.post("/import", data={"type": "execution"}, files={"fichier": ("e.xlsx", fh)}).status_code == 403


def test_tous_les_modeles_de_documents(client):
    from afi import documents
    p = db.ligne("SELECT * FROM procedures WHERE date_ouverture IS NOT NULL ORDER BY id")
    m = nouveau_marche(procedure_id=p["id"], titulaire="Entreprise Y", regime_garantie="retenue_apres_provisoire",
                       date_reception_provisoire="2026-10-01")
    db.inserer("garanties", {"marche_id": m["id"], "type": "definitive", "montant": 25000, "banque": "BNA", "reference": "G1"})
    assert len(documents.MODELES) == 17
    for type_ in documents.MODELES:
        for langue in ("fr", "ar"):
            titre, contenu = documents.generer(type_, None if type_ in documents.MODELES_MARCHE else p["id"],
                                               m["id"], langue, "Société Z", "attestation fiscale")
            assert "insuffisantes" not in contenu and documents.MENTION[langue] in contenu, (type_, langue)
    _, c = documents.generer("mainlevee_caution", None, m["id"], "fr")
    assert "01/11/2026" in c and "art" in c  # 1 mois apres la reception provisoire (art. 108)
    _, c = documents.generer("convocation_commission", p["id"], None, "fr")
    assert "trois jours ouvrables" in c
    _, c = documents.generer("avis_appel_offres", p["id"], None, "fr")
    assert "pendant .... jours" in c  # duree par defaut non reprise du cahier des charges : laissee a completer
    connecter(client, "marches")
    html = client.get("/marches/%d" % m["id"]).text
    assert "mise_en_demeure" in html and "notification_marche" in html
    r = client.get("/documents/lettre_rejet", params={"procedure_id": p["id"], "langue": "fr", "soumissionnaire": "Société Z",
                                                     "pieces": "offre hors délai"})
    assert r.status_code == 200 and "Motifs du rejet" in r.text and "offre hors délai" in r.text
    assert "avis_appel_offres" in client.get("/procedures/%d" % p["id"]).text


def test_acces_par_direction_et_par_dossier(client):
    from afi import acces, assistant, auth, notifications
    if not db.ligne("SELECT id FROM utilisateurs WHERE login='tech_r'"):
        auth.creer_utilisateur("tech_r", "Technicien", "technique", "motdepasse-test", direction="Direction technique")
    db.executer("UPDATE utilisateurs SET acces_restreint=1 WHERE login='tech_r'")
    procs = db.lignes("SELECT id, reference FROM procedures WHERE reference IS NOT NULL ORDER BY id LIMIT 3")
    p_dir, p_attr, p_autre = procs
    db.executer("UPDATE procedures SET direction='' WHERE direction='direction technique' OR id IN (?,?,?)",
                *[p["id"] for p in procs])
    db.executer("UPDATE procedures SET direction=' direction  TECHNIQUE' WHERE id=?", p_dir["id"])
    m_dir = nouveau_marche(direction="Direction technique")
    m_autre = nouveau_marche(direction="Direction financière")
    u = db.ligne("SELECT * FROM utilisateurs WHERE login='tech_r'")
    assert acces.peut_voir(u, "procedure", p_dir["id"]) and acces.peut_voir(u, "marche", m_dir["id"])
    assert not acces.peut_voir(u, "procedure", p_autre["id"]) and not acces.peut_voir(u, "marche", m_autre["id"])
    assert acces.enregistrer_attributions("tech_r", "%s, INCONNU-9" % p_attr["reference"], "admin") == ["INCONNU-9"]
    assert acces.peut_voir(u, "procedure", p_attr["id"])
    connecter(client, "tech_r")
    liste = client.get("/procedures").text
    assert "/procedures/%d\"" % p_dir["id"] in liste and "/procedures/%d\"" % p_autre["id"] not in liste
    r = client.get("/procedures/%d" % p_autre["id"])
    assert r.status_code == 403 and "votre direction" in r.text
    assert client.get("/procedures/%d/controle" % p_autre["id"]).status_code == 403
    assert client.get("/documents/fiche_suivi", params={"procedure_id": p_autre["id"]}).status_code == 403
    assert client.get("/marches/%d" % m_autre["id"]).status_code == 403
    assert client.get("/marches/%d" % m_dir["id"]).status_code == 200
    assert client.get("/procedures/%d" % p_attr["id"]).status_code == 200
    assert "/marches/%d\"" % m_autre["id"] not in client.get("/marches").text
    # alertes, cloche et assistant limites au perimetre
    toutes = moteur.alertes()
    for a in notifications.alertes_pour(u, toutes) + acces.filtrer_alertes(u, toutes):
        objet, oid = acces.objet_du_lien(a["lien"])
        assert acces.peut_voir(u, objet, oid)
    s = assistant.Session("tech_r")
    assert "hors du perimetre" in s.executer("details_procedure", {"id": p_autre["id"]})["erreur"]
    assert "erreur" not in s.executer("details_procedure", {"id": p_dir["id"]})
    assert "hors du perimetre" in s.executer("details_marche", {"id": m_autre["id"]})["erreur"]
    # un role de pilotage n'est jamais restreint
    db.executer("UPDATE utilisateurs SET acces_restreint=1 WHERE login='marches'")
    connecter(client, "marches")
    assert client.get("/procedures/%d" % p_autre["id"]).status_code == 200
    db.executer("UPDATE utilisateurs SET acces_restreint=0 WHERE login='marches'")
    db.executer("UPDATE procedures SET direction='' WHERE id=?", p_dir["id"])
    db.executer("DELETE FROM acces_objets WHERE utilisateur='tech_r'")


def test_assistant_unique_et_confidentialite(client, monkeypatch):
    from afi import assistant, confidentialite
    # montants d'offre tapes : masques ; annees, references et montants hors contexte d'offre : conserves
    t, n = confidentialite.masquer_montants_offre("L'offre de 480 000 DT pour l'AO 12/2026 (2026), validité 60 jours")
    assert n == 1 and "480" not in t and "12/2026" in t and "(2026)" in t and "60 jours" in t
    t, n = confidentialite.masquer_montants_offre("عرض بمبلغ 1250000 دينار")
    assert n == 1 and "1250000" not in t
    assert confidentialite.masquer_montants_offre("Seuil de 200 000 DT pour les travaux")[1] == 0
    # documents confidentiels par nature
    assert confidentialite.document_confidentiel("RAPPORT D'ÉVALUATION DES OFFRES - AO 12/2026")
    assert confidentialite.document_confidentiel("تقرير فرز العروض المالية")
    assert confidentialite.document_confidentiel("Soumission ... montant total de l'offre : 1 234 567,000 DT TTC")
    assert not confidentialite.document_confidentiel("Cahier des clauses administratives particulières. Art. 4 : "
                                                     "caution provisoire de 5 000 dinars.")
    # envoi au modele : un seul assistant (trois domaines, profil du demandeur), montants masques ;
    # document confidentiel jamais envoye
    envois = []

    def faux_appel(cle, modele, corps, delai=120):
        envois.append(corps)
        return {"candidates": [{"content": {"role": "model", "parts": [{"text": "Réponse."}]}}]}
    monkeypatch.setattr(assistant, "appeler", faux_appel)
    monkeypatch.setattr(assistant.config, "reglages", lambda: {"GEMINI_API_KEY": "cle-de-test", "GEMINI_MODEL": ""})
    connecter(client, "marches")
    r = client.post("/assistant/envoyer", data={"question": "Notre offre reçue est de 480 000 DT, est-ce recevable ?"})
    assert r.json()["ok"] and envois
    texte = str(envois[-1]["contents"][-1])
    assert "480 000" not in texte and confidentialite.MARQUEUR in texte
    consigne = envois[-1]["systemInstruction"]["parts"][0]["text"]
    assert "UN SEUL ASSISTANT" in consigne and "Execution" in consigne and "Pilotage" in consigne
    assert "PROFIL DE LA PERSONNE QUI POSE LA QUESTION : Service des marches." in consigne
    # le masquage est trace dans le journal de l'assistant (audit) mais n'est plus affiche en encadre
    assert "masquée" in db.valeur("SELECT reponse FROM assistant_journal ORDER BY id DESC LIMIT 1")
    assert "masquée" not in r.json()["html"]
    html = client.get("/").text
    assert 'name="mode"' not in html and "intérêts moratoires" in html  # plus de selecteur ; suggestions des 3 domaines
    n = len(envois)
    r = client.post("/assistant/envoyer", data={"question": "Analyse"},
                    files={"document": ("rapport.txt", "Rapport d'évaluation des offres : société A 1 000 000 DT".encode())})
    assert r.json()["ok"] and len(envois) == n and "Analyse locale" in r.json()["html"]
    r = client.post("/assistant/envoyer", data={"question": "Analyse", "confidentiel": "1"},
                    files={"document": ("cahier.txt", "Cahier des clauses administratives particulières, article 1.".encode() * 3)})
    assert len(envois) == n and "Analyse locale" in r.json()["html"]
    j = db.ligne("SELECT * FROM assistant_journal ORDER BY id DESC")
    assert j["modele"] == "analyse locale" and "aucun envoi" in j["envoi_filtre"]


def test_articles_52_et_152_isoles():
    from afi import referentiel
    pages = [(1, "Art. 51 - Procédure simplifiée.\nSous-section des marchés Art. 52 Les marchés sont passés suivant les "
                 "étapes ci-après.\nArt. 53 - L'avis d'appel.", "texte"),
             (2, "Art. 151 - La commission spécialisée. Art. 152 - La commission des commandes diverses.\n"
                 "Art. 153 - Suite.", "texte")]
    arts = {p["article"]: p["texte"] for p in referentiel.decouper(pages)}
    assert arts["52"].startswith("Art. 52 Les marchés") and "Art. 52" not in arts["51"]
    assert arts["152"].startswith("Art. 152 -") and "commandes diverses" not in arts["151"]


def test_faq_onmp_collecte_et_indexation(client, monkeypatch, tmp_path):
    from afi import faq_onmp, referentiel, assistant

    def item(q, r):
        return ('<div class="haicop-collapse-bar"><a class="dropper collapsed" role="button" href="#b">%s</a>\n'
                '<div class="collapse" id="b"><div class="gray-box bg-gray-2"><p><ul><li>%s</li></ul></p>\n'
                '</div>\n</div>\n</div>' % (q, r))
    pages = {
        faq_onmp.BASE: '<option value="28" >مرحلة فتح العروض</option>' + item("سؤال حول فتح العروض والضمان الوقتي",
                                                                            "جواب يتعلق بالفصل 60") + item("سؤال ثان", "جواب ثان"),
        faq_onmp.BASE + "?page=2": item("سؤال ثالث حول الختم النهائي", "جواب ثالث"),
        faq_onmp.BASE + "?page=3": "",
        faq_onmp.BASE + "?category=28": item("سؤال حول فتح العروض والضمان الوقتي", "جواب يتعلق بالفصل 60"),
        faq_onmp.BASE + "?category=28&page=2": "",
    }
    monkeypatch.setattr(faq_onmp, "FICHIER", tmp_path / "faq.json")
    bilan = faq_onmp.mettre_a_jour("test", ouvrir=lambda u: (pages.get(u, ""), "valide"), pause=0)
    assert bilan == {"questions": 3, "nouvelles_ou_modifiees": 3, "themes": 1}
    d = db.ligne("SELECT * FROM documents WHERE id='onmp_faq_ar'")
    assert d["nature"] == "faq" and d["langue"] == "ar"
    res = referentiel.rechercher("فتح العروض الضمان الوقتي", 8, pour_assistant=True)
    assert any(r["document_id"] == "onmp_faq_ar" and "مرحلة فتح العروض" in r["texte"] for r in res)
    s = assistant.Session("test")
    extraits = s.executer("rechercher_textes", {"requete": "فتح العروض الضمان الوقتي سؤال", "nature": "faq"})["extraits"]
    assert extraits and "eclairage officiel" in extraits[0]["avertissement_faq"]
    # mise a jour sans changement : pas de doublon dans l'index
    bilan = faq_onmp.mettre_a_jour("test", ouvrir=lambda u: (pages.get(u, ""), "valide"), pause=0)
    assert bilan["nouvelles_ou_modifiees"] == 0
    assert db.valeur("SELECT COUNT(*) FROM passages WHERE document_id='onmp_faq_ar'") == 3
    connecter(client, "marches")
    assert "Mettre à jour la FAQ" in client.get("/veille").text


def test_interface_arabe(client):
    import re
    from afi import traduction, i18n
    d = {"Aucune alerte.": "لا توجد تنبيهات.", "en cours": "جارية", "sans objet": "لا ينطبق", "valeur par défaut": "قيمة افتراضية",
         "Inscription au plan": "الإدراج في المخطط", "traite": "معالج"}
    src = ('<p>Aucune alerte.</p><select><option>traite</option></select>'
           '{{ x if a == "en cours" else "valeur par défaut" }}{{ f("en cours") }}'
           '{% for e in ["en cours", "sans objet"] %}{% endfor %}{% for l, v in [("Inscription au plan", 1)] %}{% endfor %}'
           '{% if s.statut == "en cours" %}{% endif %}<script>var t = "Aucune alerte.";</script>')
    t = traduction.traduire_gabarit(src, d)
    assert "<p>لا توجد تنبيهات.</p>" in t and '<option value="traite">معالج</option>' in t
    assert 'a == "en cours"' in t and '"قيمة افتراضية"' in t and 'f("en cours")' in t
    assert '["en cours", "sans objet"]' in t and '("الإدراج في المخطط", 1)' in t
    assert '{% if s.statut == "en cours" %}' in t and 'var t = "Aucune alerte.";' in t
    assert i18n.traduire("Echeances", "ar") == "الآجال" and i18n.traduire("Aucune.", "ar") == "لا شيء."
    connecter(client, "marches")
    client.get("/langue/ar")
    for url in ("/", "/procedures", "/alertes", "/plan"):
        h = client.get(url).text
        assert 'dir="rtl"' in h
        corps = re.sub(r"<script.*?</script>|<[^>]+>", " ", h[h.find("<main"):h.find("</main>")], flags=re.S)
        lat, ar = len(re.findall(r"[A-Za-zÀ-ÿ]", corps)), len(re.findall(r"[؀-ۿ]", corps))
        assert ar > lat, (url, lat, ar)
    h = client.get("/signalements").text
    assert 'value="traite"' in h or "traite" not in h
    client.get("/langue/fr")
    h = client.get("/").text
    assert 'dir="ltr"' in h and "Tous les indicateurs" in h and "كل المؤشرات" not in h

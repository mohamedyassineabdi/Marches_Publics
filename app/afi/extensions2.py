"""Routes du second lot : evaluation assistee, besoins et programmation, registre des points a confirmer,
relecture des transcriptions, annuaire des entreprises (vue par intervenant), calendrier des commissions,
matrice des droits et de la classification des donnees."""
import json

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from . import auth, calendrier as cal, db, evaluation, moteur, programmation, referentiel, regles

POINTS = [
    ("CONF-01", "Structure pilote et structures demandeuses", "Quelle direction pilote l'application et quelles structures expriment les besoins ?", "Droits, alertes et circuits par direction", "Direction Generale"),
    ("CONF-02", "Organisation et decisions des commissions", "Decisions de creation et composition des commissions d'ouverture, d'evaluation, d'achats et de la commission interne de controle.", "Controle du quorum et de la composition (art. 51, 58, 161)", "Service des marches"),
    ("CONF-03", "Manuel de la procedure simplifiee (art. 51)", "Manuel de procedures specifique adopte par l'AFI.", "Etapes internes du parcours de la procedure simplifiee", "Administrateur juridique"),
    ("CONF-04", "Seuils et version consolidee du decret", "Version consolidee du decret 2014-1039 et modifications posterieures a 2018.", "Seuils, delais et versions des articles", "Administrateur juridique"),
    ("CONF-05", "Note du delai interne de 15 jours", "Note de la DG fixant le delai d'etablissement du rapport d'evaluation (ouvrables ou calendaires ?).", "Activation de la regle EVAL_RAPPORT", "Direction Generale"),
    ("CONF-06", "Circuits d'approbation, signature et notification", "Qui approuve, signe et notifie ; delegations de signature.", "Etapes du parcours et alertes", "Direction Generale"),
    ("CONF-07", "CCAG utilises et versions", "CCAG et cahiers des charges types effectivement utilises par l'AFI.", "Controle des clauses et des derogations (art. 29)", "Service des marches"),
    ("CONF-08", "Systemes sources des donnees", "Ou sont tenus les dates, montants, paiements et garanties (Excel, finance, TUNEPS) ?", "Imports et rapprochements", "Direction financiere"),
    ("CONF-09", "Politique de confidentialite et moteurs autorises", "Le modele externe gratuit est-il autorise ? Quelles donnees peuvent lui etre envoyees ?", "Assistant (filtre deja actif)", "Direction Generale"),
    ("A3-10", "Documents a remettre", "Notes DG, manuel, modeles, CCAG utilises, questions ONMP et reponses, liste des habilites.", "Referentiel et regles internes", "Service des marches"),
    ("A3-11", "Acces au portail et aux espaces AFI", "Acces techniques autorises (portail ONMP, espaces documentaires AFI).", "Veille et connecteurs", "Administrateur technique"),
    ("P-12", "Source du delai d'invitation de la commission d'achats", "Le cahier des charges cite l'art. 51 (3 jours ouvrables) ; ce delai n'y figure pas dans le texte initial.", "Regle CONV_ACHATS", "Administrateur juridique"),
    ("P-13", "Droit de timbre de 20 DT sur les cahiers des charges", "L'AFI (entreprise publique) est-elle concernee par l'art. 20 de la loi de finances 2026 ?", "Avis et cahiers des charges", "Direction financiere"),
    ("P-14", "Hebergement", "Serveur interne, HTTPS, application du decret-loi 2023-17 (hebergement labellise).", "Mise en production", "Administrateur technique"),
    ("P-15", "Acces TUNEPS", "Demande d'acces en lecture seule a l'unite d'achat public en ligne.", "Connecteur TUNEPS", "Service des marches"),
    ("P-16", "Jours feries religieux", "Dates officielles 2026-2027 (estimees dans l'application).", "Calcul des jours ouvrables", "Administrateur juridique"),
    ("P-17", "Divergences entre les deux cahiers", "Dialecte tunisien, 3 assistants ou 4 modules, 15 jours ouvrables ou calendaires.", "Perimetre et regles", "Direction Generale"),
    ("P-19", "Quorum de la commission d'achats", "Le decret (art. 51, texte initial) exige la presence de tous les membres ; le guide HAICOP (fiche 3) indique la majorite. Quelle regle applique l'AFI ? Le decret a-t-il ete modifie ?", "Controle des seances de la procedure simplifiee (decret applique par defaut)", "Administrateur juridique"),
    ("P-20", "Adoption du projet de manuel de la procedure simplifiee", "Le projet PROJET_MANUEL_PROCEDURE_SIMPLIFIEE.md laisse en blanc les delais et autorites que seule l'AFI peut fixer.", "Parcours PS01 a PS10", "Direction Generale"),
    ("P-18", "Recette, formation et pilote", "Designation des responsables de la recette, dates de formation, pilote en parallele d'Excel.", "Mise en service", "Direction Generale"),
]

CLASSIFICATION = [
    ("Offres, montants proposes, notes techniques, rapports d'evaluation", "Confidentiel", "marches, commission, juridique, dg",
     "Jamais transmis au modele externe ni a l'API ; pieces chiffrees"),
    ("Pieces jointes des dossiers", "Interne (confidentiel si marque)", "selon le role", "Chiffrees au repos, acces journalise"),
    ("Procedures, plan, marches attribues, echeances", "Interne", "tous les roles", "API en lecture seule par jeton"),
    ("Textes officiels, guides, FAQ", "Public", "tous", "Peut etre envoye au modele externe"),
    ("Notes internes de la DG", "Interne", "tous (validation : juridique)", "Inactives avant validation"),
    ("Journal d'audit", "Interne protege", "admin, juridique, dg", "Non modifiable"),
    ("Comptes et mots de passe", "Secret", "admin", "Mots de passe haches (PBKDF2)"),
]


def semer():
    for code, sujet, question, impact, resp in POINTS:
        db.executer("INSERT OR IGNORE INTO points_a_confirmer(code, sujet, question, impact, responsable) VALUES (?,?,?,?,?)",
                    code, sujet, question, impact, resp)


def installer(app, page, exiger, retour, TPL):
    semer()

    # ------------------------------------------------------------ evaluation assistee
    def charger(pid):
        p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
        if not p:
            raise HTTPException(404)
        offres = db.lignes("SELECT * FROM offres WHERE procedure_id=? ORDER BY lot_numero, id", pid)
        criteres = db.lignes("SELECT * FROM criteres WHERE procedure_id=? ORDER BY id", pid)
        saisies = db.lignes("SELECT s.* FROM saisies_evaluation s JOIN offres o ON o.id=s.offre_id WHERE o.procedure_id=?", pid)
        return p, offres, criteres, saisies

    @app.get("/procedures/{pid}/evaluation", response_class=HTMLResponse)
    def evaluation_page(request: Request, pid: int):
        u = exiger(request, "voir_confidentiel")
        p, offres, criteres, saisies = charger(pid)
        db.journaliser(u["login"], "consultation de l'evaluation", "procedures", pid)
        limite = cal.en_date(p["date_limite_offres"] or p["date_ouverture"])
        return page(request, "evaluation.html", _u=u, p=p, synthese=evaluation.synthese(p, offres, criteres, saisies),
                    criteres=criteres, saisies={(s["offre_id"], s["critere_id"]): s for s in saisies},
                    PIECES=evaluation.PIECES_ART56, ETATS=evaluation.ETATS_PIECE, json=json,
                    figes=bool(limite and limite <= cal.aujourdhui()), seuil_oab=db.parametre("oab_seuil_pct", "20"))

    @app.post("/procedures/{pid}/evaluation/offre/{oid}")
    async def evaluation_offre(request: Request, pid: int, oid: int):
        u = exiger(request, "voir_confidentiel")
        if not auth.peut(u, "saisir_passation"):
            raise HTTPException(403, "Saisie reservee au service des marches et au secretariat de la commission.")
        f = await request.form()
        o = db.ligne("SELECT * FROM offres WHERE id=? AND procedure_id=?", oid, pid)
        if not o:
            raise HTTPException(404)
        d = {"pieces_admin": json.dumps({c: f.get("piece_" + c, "") for c, _ in evaluation.PIECES_ART56}),
             "conformite_technique": f.get("conformite_technique", ""), "motif_technique": f.get("motif_technique", ""),
             "observations": f.get("observations", "")}
        mc = (f.get("montant_corrige") or "").replace(" ", "").replace(",", ".")
        d["montant_corrige"] = float(mc) if mc else None
        if f.get("decision") in ("retenue", "ecartee", "a examiner", ""):
            if f.get("decision") == "ecartee" and not f.get("motif_decision", "").strip():
                return retour(request, "/procedures/%d/evaluation#o%d" % (pid, oid),
                              "Une offre ne peut etre ecartee sans motif ecrit de la commission.")
            d.update(decision=f.get("decision", ""), motif_decision=f.get("motif_decision", ""),
                     decision_par=u["login"] if f.get("decision") else "")
        db.modifier("offres", oid, d, u["login"])
        return retour(request, "/procedures/%d/evaluation#o%d" % (pid, oid), "Evaluation de l'offre enregistree (tracee).")

    @app.post("/procedures/{pid}/evaluation/critere")
    async def evaluation_critere(request: Request, pid: int):
        u = exiger(request, "voir_confidentiel")
        if not auth.peut(u, "saisir_passation"):
            raise HTTPException(403)
        f = await request.form()
        oid, cid = int(f["offre_id"]), int(f["critere_id"])
        if not db.valeur("SELECT COUNT(*) FROM criteres c JOIN offres o ON o.procedure_id=c.procedure_id WHERE c.id=? AND o.id=? "
                         "AND c.procedure_id=?", cid, oid, pid):
            raise HTTPException(404)
        v = (f.get("valeur") or "").replace(",", ".")
        db.executer("INSERT INTO saisies_evaluation(offre_id, critere_id, valeur, appreciation, observation, saisi_par, saisi_le) "
                    "VALUES (?,?,?,?,?,?,?) ON CONFLICT(offre_id, critere_id) DO UPDATE SET valeur=excluded.valeur, "
                    "appreciation=excluded.appreciation, observation=excluded.observation, saisi_par=excluded.saisi_par, "
                    "saisi_le=excluded.saisi_le", oid, cid, float(v) if v else None, f.get("appreciation", ""),
                    f.get("observation", ""), u["login"], db.maintenant())
        db.journaliser(u["login"], "saisie d'evaluation", "offres", oid, critere=cid, valeur=v, appreciation=f.get("appreciation"))
        return retour(request, "/procedures/%d/evaluation#o%d" % (pid, oid), "Saisie enregistree.")

    @app.get("/procedures/{pid}/rapport-evaluation", response_class=HTMLResponse)
    def rapport_evaluation(request: Request, pid: int):
        u = exiger(request, "voir_confidentiel")
        p, offres, criteres, saisies = charger(pid)
        com = db.ligne("SELECT * FROM commissions WHERE type='evaluation' LIMIT 1")
        membres = db.lignes("SELECT nom, qualite FROM membres_commission WHERE commission_id=? AND actif=1", com["id"]) if com else []
        texte = evaluation.projet_rapport(p, offres, criteres, saisies, ", ".join("%s (%s)" % (m["nom"], m["qualite"]) for m in membres))
        db.journaliser(u["login"], "projet de rapport d'evaluation", "procedures", pid)
        return page(request, "projet_document.html", _u=u, titre="Projet de rapport d'evaluation", contenu=texte, langue_doc="fr")

    # ------------------------------------------------------------ besoins et programmation
    @app.get("/besoins", response_class=HTMLResponse)
    def besoins_page(request: Request, bid: int = 0):
        u = exiger(request)
        b = db.ligne("SELECT * FROM besoins WHERE id=?", bid) if bid else None
        prop = programmation.proposer(b["objet"], b["estimation_ttc"], b["lots"], b["date_besoin"], b["nature"]) if b else None
        return page(request, "besoins.html", _u=u, b=b, prop=prop, besoins=db.lignes("SELECT * FROM besoins ORDER BY id DESC"),
                    NATURES=regles.NATURES)

    @app.post("/besoins")
    async def besoins_post(request: Request):
        f = await request.form()
        if f.get("action") in ("plan", "procedure", "abandonner"):
            u = exiger(request, "lancer_procedure")
            b = db.ligne("SELECT * FROM besoins WHERE id=?", int(f["id"]))
            prop = programmation.proposer(b["objet"], b["estimation_ttc"], b["lots"], b["date_besoin"], b["nature"])
            if f["action"] == "abandonner":
                db.modifier("besoins", b["id"], {"statut": "abandonne"}, u["login"])
                return retour(request, "/besoins", "Besoin abandonne.")
            if f["action"] == "plan":
                annee = (cal.en_date(b["date_besoin"]) or cal.aujourdhui()).year
                num = (db.valeur("SELECT MAX(numero) FROM plan_lignes WHERE annee=? AND type='AO'", annee) or 0) + 1
                pub = next((x["au_plus_tard"] for x in prop.get("retroplanning", []) if x["code"] == "publication"), None)
                lid = db.inserer("plan_lignes", {"annee": annee, "type": "AO", "numero": num, "objet": b["objet"],
                                                 "estimation_kdt": (b["estimation_ttc"] or 0) / 1000, "delai_jours": b["delai_execution_jours"],
                                                 "procedure": "إجراءات مبسطة" if prop["type_procedure"] == "simplifiee" else "",
                                                 "d_annonce": pub.strftime("%Y-%m") if pub else None, "source": "besoin %d" % b["id"]}, u["login"])
                db.modifier("besoins", b["id"], {"statut": "inscrit au plan", "plan_ligne_id": lid}, u["login"])
                return retour(request, "/plan", "Ligne ajoutee au plan (n %d), a valider." % num)
            pid = db.inserer("procedures", {"objet": b["objet"], "nature": prop["nature"], "type_procedure": prop["type_procedure"],
                                            "estimation_ttc": b["estimation_ttc"], "delai_execution_jours": b["delai_execution_jours"],
                                            "plan_ligne_id": b["plan_ligne_id"], "annee": cal.aujourdhui().year,
                                            "source": "besoin %d" % b["id"]}, u["login"])
            for n in range(1, (b["lots"] or 1) + 1):
                db.inserer("lots", {"procedure_id": pid, "numero": n}, u["login"])
            db.modifier("besoins", b["id"], {"statut": "procedure creee", "procedure_id": pid}, u["login"])
            return retour(request, "/procedures/%d" % pid, "Procedure creee a partir du besoin.")
        u = exiger(request)
        objet = (f.get("objet") or "").strip()
        if not objet:
            return retour(request, "/besoins", "L'objet est obligatoire.")
        est = (f.get("estimation_ttc") or "").replace(" ", "").replace(",", ".")
        est = float(est) if est else None
        nature = f.get("nature") or regles.deduire_nature(objet)
        prop = programmation.proposer(objet, est, int(f.get("lots") or 1), f.get("date_besoin") or None, nature)
        bid = db.inserer("besoins", {"objet": objet, "service": f.get("service", ""), "nature": nature, "estimation_ttc": est,
                                     "lots": int(f.get("lots") or 1), "date_besoin": f.get("date_besoin") or None,
                                     "delai_execution_jours": int(f.get("delai_execution_jours") or 0) or None,
                                     "justification": f.get("justification", ""), "cree_par": u["login"], "cree_le": db.maintenant(),
                                     "proposition": json.dumps({"type": prop["type_procedure"], "conclusion": prop.get("conclusion", ""),
                                                                "fractionnement": prop["fractionnement"]["alerte"]}, ensure_ascii=False)},
                         u["login"])
        return retour(request, "/besoins?bid=%d" % bid, "Besoin enregistre ; proposition calculee (modifiable).")

    # ------------------------------------------------------------ registre des points a confirmer
    @app.get("/points", response_class=HTMLResponse)
    def points_page(request: Request):
        u = exiger(request)
        return page(request, "points.html", _u=u, points=db.lignes("SELECT * FROM points_a_confirmer ORDER BY etat<>'ouvert', code"))

    @app.post("/points/{code}")
    async def points_post(request: Request, code: str):
        u = exiger(request)
        if not (auth.peut(u, "valider_regles") or auth.peut(u, "gerer_utilisateurs") or u["role"] in ("dg", "marches")):
            raise HTTPException(403)
        f = await request.form()
        db.modifier("points_a_confirmer", code, {"etat": f.get("etat", "ouvert"), "reponse": f.get("reponse", ""),
                                                 "piece": f.get("piece", ""), "traite_par": u["login"], "traite_le": db.maintenant()},
                    u["login"], cle="code")
        return retour(request, "/points#%s" % code, "Point mis a jour.")

    # ------------------------------------------------------------ relecture des transcriptions
    @app.get("/relecture", response_class=HTMLResponse)
    def relecture_page(request: Request):
        u = exiger(request)
        docs = db.lignes("SELECT d.id, d.titre, d.nature, d.rang, d.relecture, (SELECT COUNT(DISTINCT page) FROM passages p WHERE "
                         "p.document_id=d.id AND p.origine LIKE 'ocr%') AS pages_ocr, (SELECT COUNT(DISTINCT page) FROM passages p "
                         "WHERE p.document_id=d.id AND p.origine LIKE 'ocr tesseract%') AS pages_tess, (SELECT COUNT(*) FROM relectures r "
                         "WHERE r.document_id=d.id) AS relues FROM documents d WHERE d.qualite_texte='ocr' ORDER BY "
                         "pages_tess DESC, d.rang, d.titre")
        return page(request, "relecture.html", _u=u, docs=docs)

    @app.post("/relecture/{doc}")
    async def relecture_post(request: Request, doc: str):
        u = exiger(request, "gerer_referentiel")
        f = await request.form()
        pages = [int(x) for x in (f.get("pages") or "").replace(" ", "").split(",") if x.isdigit()]
        if f.get("tout"):
            pages = [r["page"] for r in db.lignes("SELECT DISTINCT page FROM passages WHERE document_id=? AND origine LIKE 'ocr%'", doc)]
        for pg in pages:
            db.executer("INSERT INTO relectures(document_id, page, etat, corrections, relu_par, relu_le) VALUES (?,?,?,?,?,?) "
                        "ON CONFLICT(document_id, page) DO UPDATE SET etat=excluded.etat, corrections=excluded.corrections, "
                        "relu_par=excluded.relu_par, relu_le=excluded.relu_le", doc, pg, f.get("etat", "relue conforme"),
                        f.get("corrections", ""), u["login"], db.maintenant())
        total = db.valeur("SELECT COUNT(DISTINCT page) FROM passages WHERE document_id=? AND origine LIKE 'ocr%'", doc) or 0
        relues = db.valeur("SELECT COUNT(*) FROM relectures WHERE document_id=?", doc)
        db.modifier("documents", doc, {"relecture": "%d/%d pages relues" % (relues, total)}, u["login"], cle="id")
        return retour(request, "/referentiel/%s" % doc, "Relecture enregistree (%d page(s))." % len(pages))

    # ------------------------------------------------------------ annuaire des entreprises (vue par intervenant)
    def entreprises():
        noms = {}
        for r in db.lignes("SELECT titulaire AS nom, 'titulaire de lot' AS role FROM lots WHERE titulaire<>'' "
                           "UNION ALL SELECT titulaire, 'titulaire de marche' FROM marches WHERE titulaire<>'' "
                           "UNION ALL SELECT nom, role FROM intervenants UNION ALL SELECT nom, 'soumissionnaire' FROM soumissionnaires"):
            n = (r["nom"] or "").strip()
            if n:
                noms.setdefault(n, set()).add(r["role"])
        return noms

    @app.get("/entreprises", response_class=HTMLResponse)
    def entreprises_page(request: Request):
        u = exiger(request)
        conf = auth.peut(u, "voir_confidentiel")
        res = []
        for nom, roles in sorted(entreprises().items()):
            if roles == {"soumissionnaire"} and not conf:
                continue
            res.append({"nom": nom, "roles": sorted(roles),
                        "lots": db.valeur("SELECT COUNT(*) FROM lots WHERE titulaire=? AND infructueux=0", nom),
                        "marches": db.valeur("SELECT COUNT(*) FROM marches WHERE titulaire=?", nom),
                        "montant": db.valeur("SELECT COALESCE(SUM(montant_ttc),0) FROM lots WHERE titulaire=? AND infructueux=0", nom)})
        return page(request, "entreprises.html", _u=u, entreprises=res)

    @app.get("/entreprises/fiche", response_class=HTMLResponse)
    def entreprise_page(request: Request, nom: str = ""):
        u = exiger(request)
        lots = db.lignes("SELECT l.*, p.reference, p.objet, p.id AS pid FROM lots l JOIN procedures p ON p.id=l.procedure_id "
                         "WHERE l.titulaire=?", nom)
        ms = db.lignes("SELECT * FROM marches WHERE titulaire=? OR id IN (SELECT marche_id FROM intervenants WHERE nom=?)", nom, nom)
        for m in ms:
            m["retard"] = moteur.retard_execution(m)
            m["alertes"] = [e for e in moteur.echeances_marche(m) if e["etat"] in moteur.ORDRE]
        corr = db.lignes("SELECT c.*, m.reference FROM correspondances c LEFT JOIN marches m ON m.id=c.marche_id WHERE c.correspondant=? "
                         "OR c.marche_id IN (SELECT id FROM marches WHERE titulaire=?) ORDER BY c.date DESC", nom, nom)
        participations = db.lignes("SELECT o.*, p.reference FROM offres o JOIN procedures p ON p.id=o.procedure_id WHERE o.soumissionnaire=?",
                                   nom) if auth.peut(u, "voir_confidentiel") else None
        return page(request, "entreprise.html", _u=u, nom=nom, lots=lots, marches=ms, correspondances=corr, participations=participations,
                    roles=sorted(entreprises().get(nom, [])))

    # ------------------------------------------------------------ calendrier des commissions et responsables
    @app.get("/calendrier", response_class=HTMLResponse)
    def calendrier_page(request: Request):
        u = exiger(request)
        seances = db.lignes("SELECT s.*, c.nom AS commission, p.reference FROM seances s LEFT JOIN commissions c ON c.id=s.commission_id "
                            "LEFT JOIN procedures p ON p.id=s.procedure_id ORDER BY s.date DESC LIMIT 200")
        avis = [e for e in moteur.toutes_echeances() if e["code"] in ("AVIS_CONTROLE", "RD_EXAMEN", "CONV_OUVERTURE", "CONV_ACHATS")
                and e["echeance"] and e["echeance"] >= cal.aujourdhui()]
        avis.sort(key=lambda e: e["echeance"])
        return page(request, "calendrier.html", _u=u, seances=seances, avis=avis,
                    feries=db.lignes("SELECT * FROM jours_feries WHERE date>=? ORDER BY date LIMIT 30", cal.aujourdhui().isoformat()),
                    responsables=db.lignes("SELECT nom, role, direction FROM utilisateurs WHERE actif=1 ORDER BY role, nom"),
                    membres=db.lignes("SELECT m.nom, m.qualite, c.nom AS commission FROM membres_commission m JOIN commissions c "
                                      "ON c.id=m.commission_id WHERE m.actif=1 ORDER BY c.id"))

    # ------------------------------------------------------------ matrice des droits et classification
    @app.get("/droits", response_class=HTMLResponse)
    def droits_page(request: Request):
        u = exiger(request)
        return page(request, "droits.html", _u=u, DROITS=auth.DROITS, FONDEMENTS=auth.FONDEMENTS, CLASSIFICATION=CLASSIFICATION)

    return app

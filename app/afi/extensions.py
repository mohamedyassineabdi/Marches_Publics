"""Routes ajoutees apres la V1 : pieces jointes, commissions et seances, controle des dossiers et parcours,
coherence du referentiel, historique, notifications, scenarios, rapprochement financier, connecteurs, API."""
import datetime
import json
import urllib.parse

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from . import auth, calendrier as cal, coherence, connecteurs, controles, db, finance, moteur, notifications
from . import pieces, referentiel, regles, scenarios

F_MEMBRE = [("nom", "Nom", "text"), ("qualite", "Qualite", "select", [("president", "President"), ("membre", "Membre"),
            ("rapporteur", "Rapporteur"), ("secretaire", "Secretaire (sans voix)")]), ("fonction", "Fonction", "text"),
            ("suppleant", "Suppleant", "check"), ("decision", "Decision de designation", "text"), ("actif", "Actif", "check")]
F_SEANCE = [("date", "Date de la seance", "date"), ("heure", "Heure", "text"), ("procedure_id", "Procedure (identifiant)", "number"),
            ("objet", "Objet", "text"), ("convocation_le", "Convocation / transmission le", "date"),
            ("nb_membres", "Nombre de membres de la commission", "number"), ("membres_presents", "Membres presents", "number"),
            ("president_present", "President present", "check"), ("presents", "Noms des presents", "text"),
            ("pv", "Reference du PV", "text"), ("notes", "Observations", "textarea")]
F_ETAPE = [("code", "Code", "text"), ("type_procedure", "Type de procedure", "select", [("appel_offres", "Appel d'offres"),
           ("simplifiee", "Procedure simplifiee"), ("consultation", "Consultation")]), ("ordre", "Ordre", "number"),
           ("libelle", "Etape", "textarea"), ("categorie", "Categorie", "select", [("reglementaire", "Reglementaire"),
           ("interne", "Interne AFI (manuel)")]), ("source", "Source", "text"), ("article", "Article", "text"),
           ("piece", "Piece justificative", "text"), ("actif", "Active", "check")]


def _num(v):
    v = (v or "").replace(" ", "").replace(",", ".")
    return float(v) if v else None


def installer(app, page, exiger, retour, utilisateur, valeurs_formulaire, TPL):
    TPL.env.globals["TYPES_PIECES"] = pieces.TYPES
    TPL.env.globals["liste_pieces"] = lambda objet, oid, conf: pieces.liste(objet, oid, conf)

    # ------------------------------------------------------------ pieces jointes
    @app.post("/pieces/{objet}/{oid}")
    async def piece_deposer(request: Request, objet: str, oid: int):
        u = exiger(request)
        if not any(auth.peut(u, a) for a in ("saisir_passation", "saisir_execution", "saisir_finance", "gerer_referentiel")):
            raise HTTPException(403, "Depot de pieces non autorise pour votre role.")
        f = await request.form()
        fichier = f.get("fichier")
        if not fichier or not getattr(fichier, "filename", ""):
            return retour(request, f.get("retour") or "/", "Choisissez un fichier.")
        conf = bool(f.get("confidentiel"))
        if conf and not auth.peut(u, "voir_confidentiel"):
            raise HTTPException(403, "Seul un role habilite peut deposer une piece confidentielle.")
        try:
            pieces.deposer(objet, oid, fichier.filename, await fichier.read(), f.get("type_piece") or "autre", conf,
                           u["login"], f.get("notes", ""))
        except ValueError as e:
            return retour(request, f.get("retour") or "/", "Depot refuse : %s" % e)
        return retour(request, f.get("retour") or "/", "Piece deposee (chiffree).")

    @app.get("/pieces/{pid}")
    def piece_lire(request: Request, pid: int):
        u = exiger(request)
        try:
            p, contenu = pieces.lire(pid, u["login"], auth.peut(u, "voir_confidentiel"))
        except LookupError:
            raise HTTPException(404, "Piece introuvable")
        except PermissionError as e:
            raise HTTPException(403, str(e))
        nom = urllib.parse.quote(p["nom"])
        return Response(contenu, media_type="application/octet-stream",
                        headers={"Content-Disposition": "attachment; filename*=UTF-8''%s" % nom,
                                 "X-Content-Type-Options": "nosniff"})

    @app.post("/piece-supprimer/{pid}")
    async def piece_supprimer(request: Request, pid: int):
        u = exiger(request)
        p = db.ligne("SELECT * FROM pieces WHERE id=?", pid)
        if not p:
            raise HTTPException(404)
        if p["depose_par"] != u["login"] and not auth.peut(u, "saisir_passation"):
            raise HTTPException(403, "Seul le deposant ou le service des marches peut retirer une piece.")
        pieces.supprimer(pid, u["login"])
        f = await request.form()
        return retour(request, f.get("retour") or "/", "Piece retiree (trace conservee dans le journal).")

    # ------------------------------------------------------------ controle du dossier et parcours
    def seances_de(pid, procedure=None):
        res = []
        for s in db.lignes("SELECT s.*, c.type AS type_commission, c.nom AS commission FROM seances s LEFT JOIN commissions c "
                           "ON c.id=s.commission_id WHERE s.procedure_id=? ORDER BY s.date", pid):
            com = {"type": s["type_commission"]}
            s["controles"] = controles.controle_seance(s, com, procedure)
            res.append(s)
        return res

    @app.get("/procedures/{pid}/controle", response_class=HTMLResponse)
    def controle_dossier(request: Request, pid: int, piece: int = 0):
        u = exiger(request)
        p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
        if not p:
            raise HTTPException(404)
        lots = moteur.lots_de(pid)
        statut = moteur.statut_procedure(p, lots)
        conf = auth.peut(u, "voir_confidentiel")
        pcs = db.lignes("SELECT * FROM pieces WHERE objet='procedure' AND objet_id=?", pid)
        ech = moteur.echeances_procedure(p, lots=lots)
        sea = seances_de(pid, p)
        clauses, piece_ctrl = None, None
        if piece:
            piece_ctrl = db.ligne("SELECT * FROM pieces WHERE id=? AND objet='procedure' AND objet_id=?", piece, pid)
            if piece_ctrl and (not piece_ctrl["confidentiel"] or conf):
                clauses = controles.controle_clauses(pieces.texte_piece(piece))
                db.journaliser(u["login"], "controle des clauses", "pieces", piece)
        return page(request, "controle.html", _u=u, p=p, statut=statut, lots=lots,
                    pieces_attendues=controles.controle_pieces(p, statut, pcs), dates=controles.controle_dates(p, lots),
                    parcours=controles.parcours(p, lots, statut, pcs, ech, sea), seances=sea, clauses=clauses,
                    piece_ctrl=piece_ctrl, pieces_proc=[x for x in pieces.liste("procedure", pid, conf) if not x["masquee"]],
                    commissions=db.lignes("SELECT * FROM commissions ORDER BY id"), F_SEANCE=F_SEANCE)

    @app.post("/procedures/{pid}/controle-texte", response_class=HTMLResponse)
    async def controle_texte(request: Request, pid: int):
        u = exiger(request)
        f = await request.form()
        p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
        res = controles.controle_clauses(f.get("texte", ""))
        db.journaliser(u["login"], "controle des clauses (texte saisi)", "procedures", pid)
        return page(request, "controle_texte.html", _u=u, p=p, clauses=res)

    @app.post("/procedures/{pid}/etape")
    async def etape_suivi(request: Request, pid: int):
        u = exiger(request, "saisir_passation")
        f = await request.form()
        conforme = {"1": 1, "0": 0}.get(f.get("conforme", ""), None)
        db.executer("INSERT INTO suivi_etapes(procedure_id, etape_code, fait_le, piece, conforme, commentaire, saisi_par, saisi_le) "
                    "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(procedure_id, etape_code) DO UPDATE SET fait_le=excluded.fait_le, "
                    "piece=excluded.piece, conforme=excluded.conforme, commentaire=excluded.commentaire, "
                    "saisi_par=excluded.saisi_par, saisi_le=excluded.saisi_le", pid, f["etape_code"], f.get("fait_le") or None,
                    f.get("piece", ""), conforme, f.get("commentaire", ""), u["login"], db.maintenant())
        db.journaliser(u["login"], "suivi d'etape", "procedures", pid, etape=f["etape_code"], conforme=conforme)
        return retour(request, "/procedures/%d/controle#parcours" % pid, "Etape enregistree.")

    @app.get("/parcours", response_class=HTMLResponse)
    def parcours_page(request: Request):
        u = exiger(request)
        return page(request, "parcours.html", _u=u, etapes=db.lignes("SELECT * FROM etapes_parcours ORDER BY type_procedure, ordre"),
                    F_ETAPE=F_ETAPE)

    @app.post("/parcours")
    async def parcours_post(request: Request):
        u = exiger(request, "valider_regles")
        f = await request.form()
        d = valeurs_formulaire(f, F_ETAPE)
        if not d.get("code") or not d.get("libelle"):
            return retour(request, "/parcours", "Code et libelle obligatoires.")
        d["ordre"] = int(d["ordre"] or 99)
        existant = db.ligne("SELECT * FROM etapes_parcours WHERE code=?", d["code"])
        if f.get("valider"):
            d.update(statut="validee", valide_par=u["login"], valide_le=db.maintenant())
        else:
            d["statut"] = "non validee" if not existant or existant["statut"] != "validee" else "modifiee, a revalider"
        if existant:
            db.modifier("etapes_parcours", d["code"], d, u["login"], cle="code")
        else:
            db.inserer("etapes_parcours", d, u["login"])
        return retour(request, "/parcours#%s" % d["code"], "Etape enregistree.")

    # ------------------------------------------------------------ commissions et seances
    @app.get("/commissions", response_class=HTMLResponse)
    def commissions_page(request: Request):
        u = exiger(request)
        coms = db.lignes("SELECT * FROM commissions ORDER BY id")
        for c in coms:
            c["membres"] = db.lignes("SELECT * FROM membres_commission WHERE commission_id=? ORDER BY qualite<>'president', nom", c["id"])
            c["problemes"] = controles.controle_commission(c, c["membres"])
            c["nb_seances"] = db.valeur("SELECT COUNT(*) FROM seances WHERE commission_id=?", c["id"])
        return page(request, "commissions.html", _u=u, commissions=coms)

    @app.get("/commissions/{cid}", response_class=HTMLResponse)
    def commission_page(request: Request, cid: int):
        u = exiger(request)
        c = db.ligne("SELECT * FROM commissions WHERE id=?", cid)
        if not c:
            raise HTTPException(404)
        membres = db.lignes("SELECT * FROM membres_commission WHERE commission_id=? ORDER BY qualite<>'president', nom", cid)
        sea = db.lignes("SELECT s.*, p.reference, p.objet AS objet_proc, p.date_limite_offres FROM seances s LEFT JOIN procedures p "
                        "ON p.id=s.procedure_id WHERE s.commission_id=? ORDER BY s.date DESC", cid)
        for s in sea:
            s["controles"] = controles.controle_seance(s, c, {"date_limite_offres": s["date_limite_offres"]} if s["date_limite_offres"] else None)
        from . import acces, suivi_commissions as sc
        taches_com = sc.taches([cid], vis=acces.visibles(u))
        return page(request, "commission.html", _u=u, c=c, membres=membres, seances=sea, problemes=controles.controle_commission(c, membres),
                    F_MEMBRE=F_MEMBRE, F_SEANCE=F_SEANCE, taches_com=taches_com, indic=sc.indicateurs(taches_com),
                    comptes=db.lignes("SELECT login, nom FROM utilisateurs WHERE actif=1 ORDER BY nom"),
                    procedures=db.lignes("SELECT id, reference, objet FROM procedures ORDER BY annee DESC, numero"))

    @app.post("/commissions/{cid}")
    async def commission_maj(request: Request, cid: int):
        u = exiger(request, "saisir_passation")
        f = await request.form()
        db.modifier("commissions", cid, {"decision_creation": f.get("decision_creation", ""), "notes": f.get("notes", "")}, u["login"])
        return retour(request, "/commissions/%d" % cid, "Commission enregistree.")

    @app.post("/commissions/{cid}/membres")
    async def membre_post(request: Request, cid: int):
        u = exiger(request, "saisir_passation")
        f = await request.form()
        d = valeurs_formulaire(f, F_MEMBRE)
        d["commission_id"] = cid
        if f.get("id"):
            db.modifier("membres_commission", int(f["id"]), d, u["login"])
        elif d.get("nom"):
            d.setdefault("actif", 1)
            d["actif"] = 1
            db.inserer("membres_commission", d, u["login"])
        return retour(request, "/commissions/%d#membres" % cid, "Membre enregistre.")

    @app.post("/commissions/{cid}/seances")
    async def seance_post(request: Request, cid: int):
        u = exiger(request, "saisir_passation")
        f = await request.form()
        d = valeurs_formulaire(f, F_SEANCE)
        if not d.get("date"):
            return retour(request, f.get("retour") or "/commissions/%d" % cid, "La date de la seance est obligatoire.")
        d["commission_id"] = cid
        d["procedure_id"] = int(d["procedure_id"]) if d.get("procedure_id") else None
        for k in ("nb_membres", "membres_presents"):
            d[k] = int(d[k]) if d.get(k) is not None else None
        if d["nb_membres"] is None:
            d["nb_membres"] = db.valeur("SELECT COUNT(*) FROM membres_commission WHERE commission_id=? AND actif=1 AND suppleant=0", cid) or None
        c = db.ligne("SELECT * FROM commissions WHERE id=?", cid)
        d["type"] = c["type"]
        if f.get("id"):
            db.modifier("seances", int(f["id"]), d, u["login"])
        else:
            sid = db.inserer("seances", d, u["login"])
            if d["procedure_id"] and c["type"] in ("ouverture", "achats_simplifiee"):
                db.inserer("evenements", {"procedure_id": d["procedure_id"], "type": "seance d'ouverture", "date": d["date"],
                                          "piece": d.get("pv") or "", "commentaire": "Seance n %d (%s)" % (sid, c["nom"]),
                                          "saisi_par": u["login"]}, u["login"])
        return retour(request, f.get("retour") or "/commissions/%d#seances" % cid, "Seance enregistree.")

    # ------------------------------------------------------------ coherence et historique
    @app.get("/coherence", response_class=HTMLResponse)
    def coherence_page(request: Request, article: str = "", date: str = ""):
        u = exiger(request)
        version = coherence.versions_pour_date(article, date or cal.aujourdhui()) if article else None
        return page(request, "coherence.html", _u=u, contradictions=coherence.contradictions(), article=article, date=date,
                    version=version, versions=db.lignes("SELECT * FROM versions_articles ORDER BY article, date_debut"))

    @app.get("/historique", response_class=HTMLResponse)
    def historique(request: Request, date: str = ""):
        u = exiger(request)
        sit = moteur.situation_au(date) if cal.en_date(date) else None
        return page(request, "historique.html", _u=u, date=date, situation=sit,
                    echeances_hist=db.lignes("SELECT * FROM echeances_historique ORDER BY id DESC LIMIT 200"),
                    regles_hist=db.lignes("SELECT * FROM regles_historique ORDER BY id DESC LIMIT 100"),
                    validations=db.lignes("SELECT * FROM journal WHERE action LIKE '%valid%' OR details LIKE '%validee%' "
                                          "ORDER BY id DESC LIMIT 100"))

    # ------------------------------------------------------------ notifications
    @app.get("/notifications", response_class=HTMLResponse)
    def notifications_page(request: Request, nid: int = 0):
        u = exiger(request)
        tous = auth.peut(u, "voir_journal")
        sql = "SELECT * FROM notifications" + ("" if tous else " WHERE destinataire=?") + " ORDER BY id DESC LIMIT 200"
        lignes = db.lignes(sql, *([] if tous else [u["login"]]))
        detail = next((x for x in lignes if x["id"] == nid), None)
        return page(request, "notifications.html", _u=u, lignes=lignes, detail=detail,
                    parametres=db.lignes("SELECT * FROM parametres WHERE cle LIKE 'smtp_%' OR cle IN ('url_application','alertes_heure') ORDER BY cle"),
                    apercu=notifications.composer(u, notifications.alertes_pour(u, moteur.alertes())),
                    smtp=notifications.etat_smtp())

    @app.post("/notifications")
    async def notifications_post(request: Request):
        u = exiger(request)
        f = await request.form()
        if f.get("essai"):
            # Un utilisateur s'ecrit a lui-meme ; seul l'administrateur peut viser une autre adresse.
            adresse = f.get("adresse", "") if auth.peut(u, "gerer_utilisateurs") else (u.get("email") or "")
            ok, msg = notifications.envoyer_essai(u, adresse)
            return retour(request, "/notifications", msg)
        if f.get("parametres"):
            exiger(request, "gerer_utilisateurs")
            for k, v in f.items():
                if k.startswith("smtp_") or k in ("url_application", "alertes_heure"):
                    db.modifier("parametres", k, {"valeur": v.strip()}, u["login"], cle="cle")
            return retour(request, "/notifications", "Parametres d'envoi enregistres.")
        if not (auth.peut(u, "gerer_utilisateurs") or auth.peut(u, "saisir_passation")):
            raise HTTPException(403)
        bilan = notifications.envoyer_recapitulatifs(u["login"])
        return retour(request, "/notifications", "Recapitulatifs generes : %s" % json.dumps(bilan, ensure_ascii=False))

    # ------------------------------------------------------------ scenarios
    @app.get("/scenarios", response_class=HTMLResponse)
    def scenarios_page(request: Request, sid: int = 0):
        u = exiger(request)
        res = None
        if sid:
            s = db.ligne("SELECT * FROM scenarios WHERE id=?", sid)
            if s:
                res = dict(s, resultat=json.loads(s["resultat"] or "{}"))
        return page(request, "scenarios.html", _u=u, resultat=res, HYP=scenarios.HYPOTHESES,
                    liste=db.lignes("SELECT * FROM scenarios ORDER BY id DESC LIMIT 50"),
                    procedures=db.lignes("SELECT id, reference, objet FROM procedures ORDER BY annee DESC, numero"),
                    marches=db.lignes("SELECT id, reference, objet FROM marches ORDER BY id DESC"))

    @app.post("/scenarios")
    async def scenarios_post(request: Request):
        u = exiger(request)
        f = await request.form()
        type_ = f.get("type")
        valeurs = {k: f.get("h_" + k) for k, *_ in scenarios.HYPOTHESES}
        if type_ == "retard_procedure":
            p = db.ligne("SELECT * FROM procedures WHERE id=?", int(f.get("procedure_id") or 0))
            if not p:
                return retour(request, "/scenarios", "Choisissez une procedure.")
            r = scenarios.retard_procedure(p, int(_num(f.get("jours")) or 0), valeurs)
            sid = scenarios.enregistrer("Retard de %s jours : %s" % (f.get("jours") or 0, p["reference"] or p["objet"][:40]),
                                        type_, r, u["login"], procedure_id=p["id"], projet_id=p["projet_id"])
        elif type_ == "glissement_marche":
            m = db.ligne("SELECT * FROM marches WHERE id=?", int(f.get("marche_id") or 0))
            if not m:
                return retour(request, "/scenarios", "Choisissez un marche.")
            r = scenarios.glissement_marche(m, int(_num(f.get("jours")) or 0))
            sid = scenarios.enregistrer("Glissement de %s jours : marche %s" % (f.get("jours") or 0, m["reference"]), type_, r,
                                        u["login"], marche_id=m["id"], projet_id=m["projet_id"])
        elif type_ == "relance":
            p = db.ligne("SELECT * FROM procedures WHERE id=?", int(f.get("procedure_id") or 0))
            r = scenarios.relance(p, valeurs, f.get("depart"))
            sid = scenarios.enregistrer("Relance apres infructuosite%s" % (" : " + (p["reference"] or "") if p else ""), type_, r,
                                        u["login"], procedure_id=p["id"] if p else None)
        else:
            raise HTTPException(400)
        return retour(request, "/scenarios?sid=%d" % sid)

    # ------------------------------------------------------------ rapprochement financier
    @app.get("/rapprochement", response_class=HTMLResponse)
    def rapprochement_page(request: Request, import_id: int = 0):
        u = exiger(request)
        return page(request, "rapprochement.html", _u=u, res=finance.rapprocher(import_id or None),
                    imports=db.lignes("SELECT * FROM imports WHERE fichier LIKE 'finance:%' ORDER BY id DESC LIMIT 20"))

    @app.post("/rapprochement")
    async def rapprochement_post(request: Request):
        u = exiger(request, "saisir_finance")
        f = await request.form()
        fichier = f.get("fichier")
        if not fichier or not getattr(fichier, "filename", ""):
            return retour(request, "/rapprochement", "Choisissez un fichier .xlsx ou .csv.")
        try:
            r = finance.importer(fichier.filename, await fichier.read(), u["login"])
        except Exception as e:
            return retour(request, "/rapprochement", "Import impossible : %s" % e)
        return retour(request, "/rapprochement?import_id=%d" % r["import_id"], "%d lignes importees." % r["lignes"])

    # ------------------------------------------------------------ connecteurs et API
    @app.get("/connecteurs", response_class=HTMLResponse)
    def connecteurs_page(request: Request):
        u = exiger(request)
        return page(request, "connecteurs.html", _u=u, jeton=request.session.pop("jeton_api", None),
                    a_jeton=bool(db.parametre("api_jeton_empreinte", "")),
                    propositions=db.lignes("SELECT x.*, p.reference FROM propositions_externes x LEFT JOIN procedures p "
                                           "ON p.id=x.procedure_id ORDER BY x.statut<>'a examiner', x.id DESC LIMIT 200"))

    @app.post("/connecteurs/tuneps")
    async def tuneps_post(request: Request):
        u = exiger(request, "importer")
        f = await request.form()
        fichier = f.get("fichier")
        if not fichier or not getattr(fichier, "filename", ""):
            return retour(request, "/connecteurs", "Choisissez l'export TUNEPS (.xlsx ou .csv).")
        try:
            r = connecteurs.importer_tuneps(fichier.filename, await fichier.read(), u["login"])
        except Exception as e:
            return retour(request, "/connecteurs", "Import impossible : %s" % e)
        return retour(request, "/connecteurs", "%d proposition(s) a examiner ; references inconnues : %d." % (
            r["propositions"], len(r["references_inconnues"])))

    @app.post("/connecteurs/propositions/{pid}")
    async def proposition_post(request: Request, pid: int):
        u = exiger(request, "saisir_passation")
        f = await request.form()
        connecteurs.traiter_proposition(pid, f.get("decision") == "accepter", u["login"])
        return retour(request, "/connecteurs", "Proposition traitee.")

    @app.post("/connecteurs/jeton")
    async def jeton_post(request: Request):
        u = exiger(request, "gerer_utilisateurs")
        request.session["jeton_api"] = connecteurs.creer_jeton(u["login"])
        return retour(request, "/connecteurs", "Nouveau jeton cree : copiez-le maintenant, il ne sera plus affiche.")

    def api_auth(request):
        jeton = request.headers.get("x-api-jeton") or request.headers.get("authorization", "").replace("Bearer ", "")
        if not connecteurs.jeton_valide(jeton):
            raise HTTPException(401, "Jeton d'API invalide.")

    def _json(obj):
        return JSONResponse(json.loads(json.dumps(obj, default=str, ensure_ascii=False)))

    @app.get("/api/v1/procedures")
    def api_procedures(request: Request):
        api_auth(request)
        res = []
        for p in db.lignes("SELECT id, reference, annee, objet, nature, type_procedure, estimation_ttc, date_insertion_tuneps, "
                           "date_limite_offres, date_ouverture, date_rapport_evaluation, date_avis_commission, date_ca "
                           "FROM procedures ORDER BY annee, numero"):
            lots = moteur.lots_de(p["id"])
            p["statut"] = moteur.statut_procedure(p, lots)
            p["lots"] = [{"numero": l["numero"], "titulaire": l["titulaire"], "montant_ttc": l["montant_ttc"],
                          "infructueux": bool(l["infructueux"]), "date_signature": l["date_signature"]} for l in lots]
            res.append(p)
        return _json({"procedures": res, "genere_le": db.maintenant()})

    @app.get("/api/v1/alertes")
    def api_alertes(request: Request):
        api_auth(request)
        return _json({"alertes": [{k: e[k] for k in ("code", "libelle", "categorie", "source", "article", "statut_regle", "titre",
                                                    "depart", "echeance", "etat", "jours", "responsable", "lien")}
                                  for e in moteur.alertes()], "genere_le": db.maintenant()})

    @app.get("/api/v1/marches")
    def api_marches(request: Request):
        api_auth(request)
        ms = db.lignes("SELECT id, reference, objet, titulaire, nature, montant_ht, montant_ttc, delai_jours, statut, "
                       "date_signature, date_notification, date_reception_provisoire, date_reception_definitive FROM marches")
        for m in ms:
            r = moteur.retard_execution(m)
            m["fin_contractuelle"], m["retard_jours"] = (r["fin"], r["retard"]) if r else (None, None)
        return _json({"marches": ms, "genere_le": db.maintenant()})

    # ------------------------------------------------------------ referentiel : depot et version
    @app.post("/referentiel-deposer")
    async def referentiel_deposer(request: Request):
        u = exiger(request, "gerer_referentiel")
        f = await request.form()
        fichier = f.get("fichier")
        if not fichier or not getattr(fichier, "filename", ""):
            return retour(request, "/referentiel", "Choisissez un fichier.")
        try:
            r = referentiel.deposer(fichier.filename, await fichier.read(), f.get("titre", "").strip(),
                                    f.get("nature") or "interne", f.get("langue", ""), u["login"], f.get("reference", ""),
                                    f.get("date_texte", ""), f.get("url", ""))
        except ValueError as e:
            return retour(request, "/referentiel", "Depot refuse : %s" % e)
        msg = "Document depose : %d page(s), %d passage(s), texte %s." % (r["pages"], r["passages"], r["qualite"])
        if r["instructions_suspectes"]:
            msg += " Attention : formules d'instruction detectees, traitees comme donnees."
        return retour(request, "/referentiel/%s" % r["id"], msg + " A qualifier puis valider pour l'activer.")

    # ------------------------------------------------------------ mon compte : adresse et alertes
    @app.post("/compte/alertes")
    async def compte_alertes(request: Request):
        u = exiger(request)
        f = await request.form()
        db.modifier("utilisateurs", u["id"], {"email": f.get("email", "").strip(),
                                              "recevoir_alertes": 1 if f.get("recevoir_alertes") else 0}, u["login"])
        return retour(request, "/compte", "Preferences d'alerte enregistrees.")

    return app


def securiser(app):
    """En-tetes de securite et refus des requetes POST venant d'un autre site (protection CSRF complementaire
    du cookie SameSite=strict)."""
    from starlette.middleware.base import BaseHTTPMiddleware

    class Securite(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            if request.method == "POST" and not request.url.path.startswith("/api/"):
                origine = request.headers.get("origin") or request.headers.get("referer") or ""
                if origine:
                    hote = urllib.parse.urlparse(origine).netloc
                    if hote and hote != request.headers.get("host"):
                        return Response("Requete refusee (origine differente).", status_code=403)
            rep = await call_next(request)
            rep.headers.setdefault("X-Content-Type-Options", "nosniff")
            rep.headers.setdefault("X-Frame-Options", "DENY")
            rep.headers.setdefault("Referrer-Policy", "same-origin")
            rep.headers.setdefault("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
            rep.headers.setdefault("Content-Security-Policy",
                                   "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                   "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'")
            rep.headers.setdefault("Cache-Control", "no-store")
            return rep

    app.add_middleware(Securite)


def verrouillage(login):
    """Vrai si 5 echecs de connexion ou plus en 15 minutes pour cet identifiant."""
    limite = (datetime.datetime.now() - datetime.timedelta(minutes=15)).isoformat(timespec="seconds")
    return (db.valeur("SELECT COUNT(*) FROM connexions_echecs WHERE login=? AND date>=?", login, limite) or 0) >= 5


def echec_connexion(login):
    db.executer("INSERT INTO connexions_echecs(login, date) VALUES (?,?)", login, db.maintenant())


def reussite_connexion(login):
    db.executer("DELETE FROM connexions_echecs WHERE login=?", login)

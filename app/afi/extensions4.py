"""Routes de l'espace des commissions : missions par procedure, avancement declare, depot des livrables."""
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from . import acces, auth, db
from . import suivi_commissions as sc


def installer(app, page, exiger, retour):

    def charger_tache(u, tid):
        try:
            t = sc.tache(tid)
        except (sc.Refus, StopIteration):
            raise HTTPException(404, "Mission introuvable")
        if not acces.peut_voir(u, "procedure", t["procedure_id"]):
            raise HTTPException(403, "Procédure hors de votre périmètre.")
        return t

    @app.get("/espace-commissions", response_class=HTMLResponse)
    def espace_commissions(request: Request):
        u = exiger(request)
        vis = acces.visibles(u)
        mes_ids = sc.commissions_du_membre(u["login"])
        toutes = sc.taches(vis=vis)
        mes = [t for t in toutes if t["commission_id"] in mes_ids]
        groupes = sc.par_commission(toutes)
        return page(request, "espace_commissions.html", _u=u, mes=mes, mes_ids=mes_ids, groupes=groupes,
                    global_=sc.indicateurs(toutes), attention=[t for t in toutes if t["etat"]["code"] in ("en_retard", "bloque")],
                    membres_lies=bool(mes_ids))

    @app.get("/commissions/taches/{tid}", response_class=HTMLResponse)
    def tache_page(request: Request, tid: int):
        u = exiger(request)
        t = charger_tache(u, tid)
        return page(request, "commission_tache.html", _u=u, tc=t, historique=sc.historique(t["id"]),
                    peut_agir=sc.peut_agir(u, t), AVIS=sc.AVIS, ETATS=sc.ETATS,
                    autres=[x for x in sc.taches(procedure_id=t["procedure_id"]) if x["id"] != t["id"]])

    @app.post("/commissions/taches/{tid}/avancement")
    async def tache_avancement(request: Request, tid: int):
        u = exiger(request)
        t = charger_tache(u, tid)
        if not sc.peut_agir(u, t):
            raise HTTPException(403, "Réservé aux membres de la commission et au service des marchés.")
        f = await request.form()
        try:
            sc.declarer(t["id"], u["login"], f.get("statut"), f.get("avancement_pct"), f.get("blocage", ""),
                        f.get("fin_prevue") or None, f.get("commentaire", ""))
        except sc.Refus as e:
            return retour(request, "/commissions/taches/%d" % t["id"], "Refusé : %s" % e)
        return retour(request, "/commissions/taches/%d" % t["id"], "Avancement enregistré.")

    @app.post("/commissions/taches/{tid}/livrable")
    async def tache_livrable(request: Request, tid: int):
        u = exiger(request)
        t = charger_tache(u, tid)
        if not sc.peut_agir(u, t):
            raise HTTPException(403, "Réservé aux membres de la commission et au service des marchés.")
        f = await request.form()
        fichier = f.get("fichier")
        if not fichier or not getattr(fichier, "filename", ""):
            return retour(request, "/commissions/taches/%d" % t["id"], "Choisissez le document signé.")
        conf = bool(f.get("confidentiel")) or t["mission"] == "evaluation"
        if conf and not auth.peut(u, "voir_confidentiel"):
            raise HTTPException(403, "Seul un rôle habilité peut déposer une pièce confidentielle.")
        try:
            sc.deposer(t["id"], u["login"], fichier.filename, await fichier.read(), f.get("date_livrable"),
                       f.get("avis", ""), conf)
        except sc.Refus as e:
            return retour(request, "/commissions/taches/%d" % t["id"], "Refusé : %s" % e)
        return retour(request, "/commissions/taches/%d" % t["id"],
                      "Livrable remis : date reportée dans la fiche de la procédure, échéances recalculées.")

    @app.get("/procedures/{pid}/commissions", response_class=HTMLResponse)
    def procedure_commissions(request: Request, pid: int):
        u = exiger(request)
        p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
        if not p:
            raise HTTPException(404, "Procédure introuvable")
        if not acces.peut_voir(u, "procedure", pid):
            raise HTTPException(403, "Procédure hors de votre périmètre.")
        existantes = {t["mission"]: t for t in sc.taches(procedure_id=pid)}
        coms = db.lignes("SELECT * FROM commissions ORDER BY id")
        lignes = [{"mission": m, "info": sc.MISSIONS[m], "tache": existantes.get(m),
                   "choix": [c for c in coms if c["type"] in sc.MISSIONS[m]["types"]]} for m in sc.missions_pour(p)]
        return page(request, "procedure_commissions.html", _u=u, p=p, lignes=lignes, proposition=sc.proposer(p))

    @app.post("/procedures/{pid}/commissions")
    async def procedure_commissions_post(request: Request, pid: int):
        u = exiger(request, "saisir_passation")
        f = await request.form()
        try:
            if f.get("action") == "proposer":
                n = sc.affecter_proposition(pid, u["login"])
                msg = "%d mission(s) rattachée(s) selon la proposition." % n
            else:
                for m in sc.MISSIONS:
                    if f.get("commission_" + m):
                        sc.affecter(pid, m, int(f["commission_" + m]), u["login"])
                msg = "Commissions chargées enregistrées."
        except sc.Refus as e:
            return retour(request, "/procedures/%d/commissions" % pid, "Refusé : %s" % e)
        return retour(request, "/procedures/%d/commissions" % pid, msg)

    @app.post("/commissions/{cid}/membres/{mid}/compte")
    async def membre_compte(request: Request, cid: int, mid: int):
        u = exiger(request, "saisir_passation")
        f = await request.form()
        login = (f.get("login") or "").strip()
        if login and not db.ligne("SELECT id FROM utilisateurs WHERE login=?", login):
            return retour(request, "/commissions/%d#membres" % cid, "Compte inconnu.")
        m = db.ligne("SELECT * FROM membres_commission WHERE id=? AND commission_id=?", mid, cid)
        if not m:
            raise HTTPException(404)
        db.modifier("membres_commission", mid, {"login": login}, u["login"])
        return retour(request, "/commissions/%d#membres" % cid, "Compte du membre enregistré (alertes de la commission).")

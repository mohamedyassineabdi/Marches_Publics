"""Base de donnees SQLite : schema, acces et journal d'audit."""
import datetime
import json
import sqlite3
import threading

from . import config

SCHEMA = r"""
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS utilisateurs (
    id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, nom TEXT NOT NULL, role TEXT NOT NULL,
    direction TEXT DEFAULT '', mot_de_passe TEXT NOT NULL, langue TEXT DEFAULT 'fr', actif INTEGER DEFAULT 1,
    cree_le TEXT DEFAULT CURRENT_TIMESTAMP);

-- Journal d'audit : ecriture seule depuis l'application (aucune route ne le modifie).
CREATE TABLE IF NOT EXISTS journal (
    id INTEGER PRIMARY KEY, date TEXT NOT NULL, utilisateur TEXT, action TEXT NOT NULL,
    objet TEXT, objet_id TEXT, details TEXT);
CREATE TRIGGER IF NOT EXISTS journal_immuable_maj BEFORE UPDATE ON journal
BEGIN SELECT RAISE(ABORT, 'journal non modifiable'); END;
CREATE TRIGGER IF NOT EXISTS journal_immuable_sup BEFORE DELETE ON journal
BEGIN SELECT RAISE(ABORT, 'journal non modifiable'); END;

CREATE TABLE IF NOT EXISTS parametres (cle TEXT PRIMARY KEY, valeur TEXT, libelle TEXT);

CREATE TABLE IF NOT EXISTS projets (
    id INTEGER PRIMARY KEY, nom TEXT UNIQUE NOT NULL, gouvernorat TEXT DEFAULT '', notes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS plan_lignes (
    id INTEGER PRIMARY KEY, annee INTEGER, type TEXT, numero INTEGER, objet TEXT, estimation_kdt REAL,
    delai_jours INTEGER, mode TEXT, procedure TEXT, financement TEXT,
    d_cahier TEXT, d_annonce TEXT, d_ouverture TEXT, d_commission_achats TEXT, d_transmission_cm TEXT,
    d_reponse_cm TEXT, d_publication TEXT, d_notification TEXT, d_demarrage TEXT,
    projet_id INTEGER REFERENCES projets(id), source TEXT, UNIQUE(annee, type, numero));

CREATE TABLE IF NOT EXISTS procedures (
    id INTEGER PRIMARY KEY, reference TEXT, numero INTEGER, annee INTEGER, objet TEXT NOT NULL,
    nature TEXT DEFAULT '', type_procedure TEXT DEFAULT '', forme TEXT DEFAULT '',
    estimation_ttc REAL, delai_execution_jours INTEGER, validite_offres_jours INTEGER DEFAULT 120,
    plan_ligne_id INTEGER REFERENCES plan_lignes(id), non_programme INTEGER DEFAULT 0,
    projet_id INTEGER REFERENCES projets(id),
    date_plan TEXT, date_cahier TEXT, date_insertion_tuneps TEXT, date_limite_offres TEXT, date_ouverture TEXT,
    date_envoi_evaluation TEXT, date_rapport_evaluation TEXT,
    commission_controle TEXT DEFAULT '', num_commission TEXT, date_soumission_commission TEXT,
    date_dossier_complet TEXT, date_avis_commission TEXT, avis_commission TEXT,
    num_ca TEXT, date_ca TEXT, avis_ca TEXT, date_publication_resultats TEXT,
    statut TEXT DEFAULT 'preparation', progression TEXT DEFAULT '', notes TEXT DEFAULT '',
    source TEXT DEFAULT '', cree_le TEXT DEFAULT CURRENT_TIMESTAMP, modifie_le TEXT);

CREATE TABLE IF NOT EXISTS lots (
    id INTEGER PRIMARY KEY, procedure_id INTEGER NOT NULL REFERENCES procedures(id) ON DELETE CASCADE,
    numero INTEGER DEFAULT 1, intitule TEXT DEFAULT '', titulaire TEXT DEFAULT '', montant_ttc REAL,
    infructueux INTEGER DEFAULT 0, date_soumission_commission TEXT, avis_commission TEXT,
    date_signature TEXT, date_enregistrement TEXT, date_notification TEXT, source TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS soumissionnaires (
    id INTEGER PRIMARY KEY, nom TEXT UNIQUE NOT NULL, identifiant_fiscal TEXT DEFAULT '', adresse TEXT DEFAULT '',
    type TEXT DEFAULT '', notes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS offres (
    id INTEGER PRIMARY KEY, procedure_id INTEGER NOT NULL REFERENCES procedures(id) ON DELETE CASCADE,
    lot_numero INTEGER DEFAULT 1, soumissionnaire TEXT NOT NULL, mode_depot TEXT DEFAULT 'tuneps',
    date_depot TEXT, montant_lu REAL, montant_corrige REAL, note_technique REAL,
    pieces_manquantes TEXT DEFAULT '', observations TEXT DEFAULT '', confidentiel INTEGER DEFAULT 1);

CREATE TABLE IF NOT EXISTS criteres (
    id INTEGER PRIMARY KEY, procedure_id INTEGER NOT NULL REFERENCES procedures(id) ON DELETE CASCADE,
    libelle TEXT NOT NULL, type TEXT DEFAULT 'conformite', ponderation REAL, seuil REAL,
    cree_le TEXT DEFAULT CURRENT_TIMESTAMP, cree_par TEXT);

CREATE TABLE IF NOT EXISTS evenements (
    id INTEGER PRIMARY KEY, procedure_id INTEGER REFERENCES procedures(id) ON DELETE CASCADE,
    marche_id INTEGER REFERENCES marches(id) ON DELETE CASCADE,
    type TEXT NOT NULL, date TEXT NOT NULL, piece TEXT DEFAULT '', commentaire TEXT DEFAULT '',
    saisi_par TEXT, saisi_le TEXT DEFAULT CURRENT_TIMESTAMP, valide_par TEXT, valide_le TEXT);

CREATE TABLE IF NOT EXISTS commissions (
    id INTEGER PRIMARY KEY, nom TEXT NOT NULL, type TEXT NOT NULL, fondement TEXT DEFAULT '',
    decision_creation TEXT DEFAULT '', membres TEXT DEFAULT '', notes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS seances (
    id INTEGER PRIMARY KEY, commission_id INTEGER REFERENCES commissions(id), procedure_id INTEGER REFERENCES procedures(id),
    date TEXT NOT NULL, objet TEXT DEFAULT '', convocation_le TEXT, quorum_atteint INTEGER,
    president_present INTEGER, pv TEXT DEFAULT '', notes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS marches (
    id INTEGER PRIMARY KEY, reference TEXT NOT NULL, objet TEXT NOT NULL, procedure_id INTEGER REFERENCES procedures(id),
    lot_id INTEGER REFERENCES lots(id), titulaire TEXT DEFAULT '', nature TEXT DEFAULT '',
    montant_ht REAL, montant_ttc REAL, delai_jours INTEGER, ccag TEXT DEFAULT '',
    penalite_fraction INTEGER, penalite_plafond_pct REAL DEFAULT 5, penalite_base TEXT DEFAULT 'montant final HT',
    date_signature TEXT, date_enregistrement TEXT, date_notification TEXT,
    date_reception_provisoire TEXT, date_reception_definitive TEXT,
    date_depot_reglement TEXT, date_dossier_reglement_complet TEXT, date_reglement_definitif TEXT,
    avancement_physique REAL, statut TEXT DEFAULT 'en cours', projet_id INTEGER REFERENCES projets(id),
    notes TEXT DEFAULT '', cree_le TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS ordres_service (
    id INTEGER PRIMARY KEY, marche_id INTEGER NOT NULL REFERENCES marches(id) ON DELETE CASCADE,
    numero TEXT DEFAULT '', type TEXT NOT NULL, date TEXT NOT NULL, objet TEXT DEFAULT '', piece TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS decomptes (
    id INTEGER PRIMARY KEY, marche_id INTEGER NOT NULL REFERENCES marches(id) ON DELETE CASCADE,
    numero TEXT DEFAULT '', type TEXT DEFAULT 'provisoire', date_depot TEXT, date_constatation TEXT,
    montant REAL, penalites_indiquees REAL, date_motifs TEXT, date_mandatement TEXT, date_ordre_paiement TEXT,
    date_paiement TEXT, statut TEXT DEFAULT 'depose', notes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS avenants (
    id INTEGER PRIMARY KEY, marche_id INTEGER NOT NULL REFERENCES marches(id) ON DELETE CASCADE,
    numero TEXT DEFAULT '', objet TEXT DEFAULT '', montant REAL, delai_supplementaire_jours INTEGER,
    avis_requis INTEGER DEFAULT 1, date_avis TEXT, avis TEXT DEFAULT '', date_signature TEXT, notes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS garanties (
    id INTEGER PRIMARY KEY, marche_id INTEGER REFERENCES marches(id) ON DELETE CASCADE,
    procedure_id INTEGER REFERENCES procedures(id) ON DELETE CASCADE,
    type TEXT NOT NULL, montant REAL, banque TEXT DEFAULT '', reference TEXT DEFAULT '',
    date_emission TEXT, date_echeance TEXT, date_mainlevee TEXT, statut TEXT DEFAULT 'en cours', notes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS avancements (
    id INTEGER PRIMARY KEY, marche_id INTEGER NOT NULL REFERENCES marches(id) ON DELETE CASCADE,
    date TEXT NOT NULL, physique_pct REAL, financier_pct REAL, prevu_pct REAL, commentaire TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS intervenants (
    id INTEGER PRIMARY KEY, marche_id INTEGER REFERENCES marches(id) ON DELETE CASCADE,
    nom TEXT NOT NULL, role TEXT DEFAULT 'entreprise', contact TEXT DEFAULT '', notes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS correspondances (
    id INTEGER PRIMARY KEY, marche_id INTEGER REFERENCES marches(id) ON DELETE CASCADE,
    procedure_id INTEGER REFERENCES procedures(id) ON DELETE CASCADE,
    date TEXT NOT NULL, sens TEXT DEFAULT 'sortant', correspondant TEXT DEFAULT '', objet TEXT DEFAULT '',
    reponse_attendue_le TEXT, repondu_le TEXT, piece TEXT DEFAULT '');

-- Referentiel des delais et regles (annexe 2 du cahier des charges)
CREATE TABLE IF NOT EXISTS regles (
    code TEXT PRIMARY KEY, libelle TEXT NOT NULL, libelle_ar TEXT DEFAULT '', phase TEXT DEFAULT '',
    categorie TEXT NOT NULL, source TEXT DEFAULT '', article TEXT DEFAULT '', version TEXT DEFAULT '',
    declencheur TEXT DEFAULT '', piece TEXT DEFAULT '', duree INTEGER, unite TEXT DEFAULT 'calendaires',
    sens TEXT DEFAULT 'apres', report_ferie INTEGER DEFAULT 0, responsable TEXT DEFAULT '',
    rappel_jours INTEGER DEFAULT 5, escalade TEXT DEFAULT '', date_effet TEXT DEFAULT '',
    statut TEXT DEFAULT 'non validee', actif INTEGER DEFAULT 1, valide_par TEXT, valide_le TEXT,
    commentaire TEXT DEFAULT '', modifie_le TEXT);
CREATE TABLE IF NOT EXISTS regles_historique (
    id INTEGER PRIMARY KEY, code TEXT, date TEXT, utilisateur TEXT, avant TEXT, apres TEXT, motif TEXT);

CREATE TABLE IF NOT EXISTS seuils (
    id INTEGER PRIMARY KEY, type TEXT NOT NULL, nature TEXT NOT NULL, libelle TEXT, minimum REAL, maximum REAL,
    organe TEXT DEFAULT '', source TEXT, article TEXT, statut TEXT DEFAULT 'non validee', date_effet TEXT DEFAULT '2014-03-13');

CREATE TABLE IF NOT EXISTS jours_feries (date TEXT PRIMARY KEY, libelle TEXT, statut TEXT DEFAULT 'a confirmer');

CREATE TABLE IF NOT EXISTS echeances_historique (
    id INTEGER PRIMARY KEY, objet TEXT, objet_id INTEGER, code TEXT, ancienne TEXT, nouvelle TEXT,
    motif TEXT, date TEXT, utilisateur TEXT);

CREATE TABLE IF NOT EXISTS notes_internes (
    id INTEGER PRIMARY KEY, reference TEXT, date TEXT, auteur TEXT DEFAULT 'Direction Generale', objet TEXT,
    texte TEXT DEFAULT '', regles_liees TEXT DEFAULT '', statut TEXT DEFAULT 'a valider', valide_par TEXT, valide_le TEXT);

CREATE TABLE IF NOT EXISTS anomalies (
    id INTEGER PRIMARY KEY, import_id INTEGER, fichier TEXT, feuille TEXT, ligne INTEGER, colonne TEXT,
    gravite TEXT, message TEXT, valeur TEXT, traite INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY, date TEXT, utilisateur TEXT, fichier TEXT, sha256 TEXT, resume TEXT);

-- Referentiel documentaire
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY, titre TEXT, categorie TEXT, nature TEXT, rang INTEGER, langue TEXT, url TEXT,
    editeur TEXT, fichier TEXT, sha256 TEXT, date_collecte TEXT, date_verification TEXT, statut TEXT DEFAULT 'non confirme',
    validation TEXT DEFAULT 'non validee', reference TEXT DEFAULT '', date_texte TEXT DEFAULT '',
    date_effet TEXT DEFAULT '', remplace_par TEXT DEFAULT '', modifie_par TEXT DEFAULT '', notes TEXT DEFAULT '',
    qualite_texte TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS passages (
    id INTEGER PRIMARY KEY, document_id TEXT REFERENCES documents(id) ON DELETE CASCADE,
    page INTEGER, article TEXT, texte TEXT, origine TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS passages_fts USING fts5(
    contenu, content='', tokenize='unicode61 remove_diacritics 2');

CREATE TABLE IF NOT EXISTS questions_onmp (
    id INTEGER PRIMARY KEY, question TEXT NOT NULL, faits TEXT DEFAULT '', theme TEXT DEFAULT '',
    procedure_concernee TEXT DEFAULT '', reference TEXT DEFAULT '', date_depot TEXT, preuve_depot TEXT DEFAULT '',
    statut TEXT DEFAULT 'en preparation', reponse TEXT DEFAULT '', date_reponse TEXT, portee TEXT DEFAULT '',
    source TEXT DEFAULT 'AFI', lien TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS assistant_journal (
    id INTEGER PRIMARY KEY, date TEXT, utilisateur TEXT, question TEXT, reponse TEXT, sources TEXT,
    outils TEXT, modele TEXT, duree REAL);
CREATE TABLE IF NOT EXISTS signalements (
    id INTEGER PRIMARY KEY, date TEXT, utilisateur TEXT, assistant_id INTEGER, commentaire TEXT,
    statut TEXT DEFAULT 'ouvert', correction TEXT DEFAULT '', traite_par TEXT, traite_le TEXT);

CREATE TABLE IF NOT EXISTS veille_sources (
    id INTEGER PRIMARY KEY, nom TEXT, url TEXT UNIQUE, rubrique TEXT, empreinte TEXT, liens TEXT DEFAULT '[]',
    derniere_verification TEXT, statut TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS veille_releves (
    id INTEGER PRIMARY KEY, date TEXT, resume TEXT, details TEXT, declenche_par TEXT);
CREATE TABLE IF NOT EXISTS veille_nouveautes (
    id INTEGER PRIMARY KEY, releve_id INTEGER, source TEXT, titre TEXT, url TEXT, detecte_le TEXT,
    categorie TEXT DEFAULT '', resume TEXT DEFAULT '', incidence TEXT DEFAULT '',
    statut TEXT DEFAULT 'a examiner', decision TEXT DEFAULT '', motif TEXT DEFAULT '', traite_par TEXT, traite_le TEXT);

CREATE TABLE IF NOT EXISTS projets_documents (
    id INTEGER PRIMARY KEY, procedure_id INTEGER, marche_id INTEGER, type TEXT, titre TEXT, contenu TEXT,
    cree_par TEXT, cree_le TEXT, statut TEXT DEFAULT 'projet a valider');

-- Pieces jointes (fichiers chiffres au repos ; les pieces confidentielles exigent une habilitation)
CREATE TABLE IF NOT EXISTS pieces (
    id INTEGER PRIMARY KEY, objet TEXT NOT NULL, objet_id INTEGER NOT NULL, type_piece TEXT DEFAULT 'autre',
    nom TEXT, mime TEXT, taille INTEGER, sha256 TEXT, confidentiel INTEGER DEFAULT 0, fichier TEXT,
    depose_par TEXT, depose_le TEXT, notes TEXT DEFAULT '');

-- Membres des commissions (art. 51, 58, 63) et parcours par type de procedure (manuel art. 51 parametrable)
CREATE TABLE IF NOT EXISTS membres_commission (
    id INTEGER PRIMARY KEY, commission_id INTEGER NOT NULL REFERENCES commissions(id) ON DELETE CASCADE,
    nom TEXT NOT NULL, qualite TEXT DEFAULT 'membre', fonction TEXT DEFAULT '', suppleant INTEGER DEFAULT 0,
    decision TEXT DEFAULT '', actif INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS etapes_parcours (
    code TEXT PRIMARY KEY, type_procedure TEXT NOT NULL, ordre INTEGER, libelle TEXT NOT NULL, libelle_ar TEXT DEFAULT '',
    categorie TEXT DEFAULT 'reglementaire', source TEXT DEFAULT '', article TEXT DEFAULT '', piece TEXT DEFAULT '',
    controle TEXT DEFAULT '', statut TEXT DEFAULT 'non validee', actif INTEGER DEFAULT 1, valide_par TEXT, valide_le TEXT);
CREATE TABLE IF NOT EXISTS suivi_etapes (
    id INTEGER PRIMARY KEY, procedure_id INTEGER NOT NULL REFERENCES procedures(id) ON DELETE CASCADE,
    etape_code TEXT NOT NULL, fait_le TEXT, piece TEXT DEFAULT '', conforme INTEGER, commentaire TEXT DEFAULT '',
    saisi_par TEXT, saisi_le TEXT, UNIQUE(procedure_id, etape_code));

-- Notifications (alertes par courriel et dans l'application) : chaque envoi est conserve
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY, date TEXT, destinataire TEXT, adresse TEXT, canal TEXT, sujet TEXT, contenu TEXT,
    nb_alertes INTEGER, statut TEXT, erreur TEXT DEFAULT '');
-- Acces nominatifs aux dossiers pour les comptes a acces restreint (en plus de leur direction)
CREATE TABLE IF NOT EXISTS acces_objets (
    utilisateur TEXT NOT NULL, objet TEXT NOT NULL, objet_id INTEGER NOT NULL, accorde_par TEXT, accorde_le TEXT,
    PRIMARY KEY (utilisateur, objet, objet_id));
-- Notifications de la cloche deja lues (une ligne par utilisateur et par echeance a un niveau donne)
CREATE TABLE IF NOT EXISTS notifications_lues (
    utilisateur TEXT NOT NULL, cle TEXT NOT NULL, lu_le TEXT, PRIMARY KEY (utilisateur, cle));

-- Scenarios de la Direction Generale (hypotheses affichees)
CREATE TABLE IF NOT EXISTS scenarios (
    id INTEGER PRIMARY KEY, titre TEXT, type TEXT, procedure_id INTEGER, marche_id INTEGER, projet_id INTEGER,
    hypotheses TEXT, resultat TEXT, cree_par TEXT, cree_le TEXT);

-- Rapprochement avec les donnees financieres (import)
CREATE TABLE IF NOT EXISTS finance_lignes (
    id INTEGER PRIMARY KEY, import_id INTEGER, reference TEXT, libelle TEXT DEFAULT '', engage REAL, paye REAL,
    date TEXT, marche_id INTEGER);

-- Versions des articles (texte applicable a la date des faits)
CREATE TABLE IF NOT EXISTS versions_articles (
    id INTEGER PRIMARY KEY, texte TEXT NOT NULL, article TEXT NOT NULL, paragraphe TEXT DEFAULT '',
    document_id TEXT, date_debut TEXT, date_fin TEXT, resume TEXT DEFAULT '', extrait TEXT DEFAULT '',
    source TEXT DEFAULT '', statut TEXT DEFAULT 'non validee', UNIQUE(texte, article, paragraphe, date_debut));

-- Echecs de connexion (verrouillage temporaire)
CREATE TABLE IF NOT EXISTS connexions_echecs (login TEXT, date TEXT);

-- Donnees recues de TUNEPS ou d'autres outils (jamais appliquees sans validation)
CREATE TABLE IF NOT EXISTS propositions_externes (
    id INTEGER PRIMARY KEY, source TEXT, date TEXT, procedure_id INTEGER, champ TEXT, valeur_actuelle TEXT,
    valeur_proposee TEXT, reference TEXT, statut TEXT DEFAULT 'a examiner', traite_par TEXT, traite_le TEXT);

-- Saisies de la commission d'evaluation par offre et par critere (trace des calculs, EV-05)
CREATE TABLE IF NOT EXISTS saisies_evaluation (
    id INTEGER PRIMARY KEY, offre_id INTEGER NOT NULL REFERENCES offres(id) ON DELETE CASCADE,
    critere_id INTEGER NOT NULL REFERENCES criteres(id) ON DELETE CASCADE, valeur REAL, appreciation TEXT DEFAULT '',
    observation TEXT DEFAULT '', saisi_par TEXT, saisi_le TEXT, UNIQUE(offre_id, critere_id));

-- Points a confirmer par l'AFI (registre T0.4) et relecture des transcriptions (T1.1)
CREATE TABLE IF NOT EXISTS points_a_confirmer (
    code TEXT PRIMARY KEY, sujet TEXT NOT NULL, question TEXT, impact TEXT, responsable TEXT, etat TEXT DEFAULT 'ouvert',
    reponse TEXT DEFAULT '', piece TEXT DEFAULT '', traite_par TEXT, traite_le TEXT);
CREATE TABLE IF NOT EXISTS relectures (
    id INTEGER PRIMARY KEY, document_id TEXT, page INTEGER, etat TEXT, corrections TEXT DEFAULT '', relu_par TEXT, relu_le TEXT,
    UNIQUE(document_id, page));

-- Besoins exprimes (aide a la programmation, T6.1)
CREATE TABLE IF NOT EXISTS besoins (
    id INTEGER PRIMARY KEY, objet TEXT NOT NULL, service TEXT DEFAULT '', nature TEXT, estimation_ttc REAL, lots INTEGER DEFAULT 1,
    date_besoin TEXT, delai_execution_jours INTEGER, justification TEXT DEFAULT '', proposition TEXT DEFAULT '',
    statut TEXT DEFAULT 'exprime', plan_ligne_id INTEGER, procedure_id INTEGER, cree_par TEXT, cree_le TEXT);

-- Espace des commissions : mission de chaque commission sur une procedure, livrable attendu, avancement declare.
CREATE TABLE IF NOT EXISTS commission_taches (id INTEGER PRIMARY KEY, procedure_id INTEGER NOT NULL REFERENCES procedures(id)
    ON DELETE CASCADE, commission_id INTEGER NOT NULL REFERENCES commissions(id), mission TEXT NOT NULL,
    statut TEXT DEFAULT 'a_faire', avancement_pct INTEGER DEFAULT 0, blocage TEXT DEFAULT '', fin_prevue TEXT,
    piece_id INTEGER, date_livrable TEXT, depose_par TEXT, depose_le TEXT, cree_par TEXT, cree_le TEXT,
    UNIQUE(procedure_id, mission));
CREATE TABLE IF NOT EXISTS commission_avancements (id INTEGER PRIMARY KEY, tache_id INTEGER NOT NULL
    REFERENCES commission_taches(id) ON DELETE CASCADE, date TEXT, utilisateur TEXT, statut TEXT, avancement_pct INTEGER,
    blocage TEXT DEFAULT '', fin_prevue TEXT, commentaire TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS i_taches_com ON commission_taches(commission_id);

-- Simulation TUNEPS : donnees fictives, isolees des procedures reelles (aucune lecture par le moteur d'alertes,
-- le tableau de bord, l'API ni les notifications).
CREATE TABLE IF NOT EXISTS sim_procedures (id INTEGER PRIMARY KEY, cree_par TEXT, cree_le TEXT, objet TEXT, nature TEXT,
    quantite INTEGER, prix_unitaire_ttc REAL, estimation_ttc REAL, lots INTEGER DEFAULT 1, type_procedure TEXT,
    urgence INTEGER DEFAULT 0, motif_urgence TEXT DEFAULT '', caution_provisoire REAL, validite_jours INTEGER DEFAULT 60,
    date_simulee TEXT, date_publication TEXT, date_limite TEXT, date_convocation TEXT, nb_membres INTEGER,
    membres_presents INTEGER, president_present INTEGER, date_ouverture TEXT, date_rapport TEXT,
    date_avis_commission TEXT, avis_commission TEXT DEFAULT '', date_publication_resultat TEXT, date_signature TEXT,
    date_notification TEXT, attributaire_id INTEGER, etape TEXT DEFAULT 'publiee', graine INTEGER);
CREATE TABLE IF NOT EXISTS sim_offres (id INTEGER PRIMARY KEY, sim_id INTEGER NOT NULL, lot INTEGER DEFAULT 1,
    soumissionnaire TEXT, identifiant TEXT, mode_depot TEXT DEFAULT 'TUNEPS (en ligne)', arrivee TEXT, montant_lu REAL,
    montant_corrige REAL, validite_offre INTEGER, caution TEXT, couverture TEXT DEFAULT 'totale',
    cahier_signe TEXT DEFAULT 'oui', pieces TEXT DEFAULT '{}', anomalie_prevue TEXT DEFAULT '', precisions TEXT DEFAULT '',
    decision TEXT DEFAULT '', motif_decision TEXT DEFAULT '', genere INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sim_evenements (id INTEGER PRIMARY KEY, sim_id INTEGER NOT NULL, date_simulee TEXT,
    etape TEXT, texte TEXT, article TEXT DEFAULT '', etat TEXT DEFAULT 'info', utilisateur TEXT, cree_le TEXT);
CREATE INDEX IF NOT EXISTS i_sim_offres ON sim_offres(sim_id);
CREATE INDEX IF NOT EXISTS i_sim_evt ON sim_evenements(sim_id);

CREATE INDEX IF NOT EXISTS i_pieces_objet ON pieces(objet, objet_id);
CREATE INDEX IF NOT EXISTS i_passages_doc ON passages(document_id);
CREATE INDEX IF NOT EXISTS i_evt_proc ON evenements(procedure_id);
CREATE INDEX IF NOT EXISTS i_lots_proc ON lots(procedure_id);
"""

_local = threading.local()


def connexion():
    c = getattr(_local, "c", None)
    if c is None:
        config.DONNEES.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(config.BASE, check_same_thread=False, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("PRAGMA journal_mode = WAL")
        _local.c = c
    return c


def fermer():
    c = getattr(_local, "c", None)
    if c is not None:
        c.close()
        _local.c = None


# Colonnes ajoutees apres la V1 : appliquees automatiquement aux bases existantes.
MIGRATIONS = [
    ("utilisateurs", "email", "TEXT DEFAULT ''"),
    ("utilisateurs", "recevoir_alertes", "INTEGER DEFAULT 1"),
    ("seances", "type", "TEXT DEFAULT ''"),
    ("seances", "nb_membres", "INTEGER"),
    ("seances", "membres_presents", "INTEGER"),
    ("seances", "presents", "TEXT DEFAULT ''"),
    ("seances", "heure", "TEXT DEFAULT ''"),
    ("procedures", "urgence", "INTEGER DEFAULT 0"),
    ("procedures", "cautionnement_provisoire", "REAL"),
    ("procedures", "date_publication_presse", "TEXT"),
    ("regles", "regle_superieure", "TEXT DEFAULT ''"),
    ("notes_internes", "duree_proposee", "INTEGER"),
    ("notes_internes", "unite", "TEXT DEFAULT 'calendaires'"),
    ("notes_internes", "conflit", "TEXT DEFAULT ''"),
    ("documents", "date_fin", "TEXT DEFAULT ''"),
    ("documents", "depose_par", "TEXT DEFAULT ''"),
    ("offres", "pieces_admin", "TEXT DEFAULT '{}'"),
    ("offres", "conformite_technique", "TEXT DEFAULT ''"),
    ("offres", "motif_technique", "TEXT DEFAULT ''"),
    ("offres", "decision", "TEXT DEFAULT ''"),
    ("offres", "motif_decision", "TEXT DEFAULT ''"),
    ("offres", "decision_par", "TEXT DEFAULT ''"),
    ("documents", "relecture", "TEXT DEFAULT ''"),
    ("procedures", "methodologie_publiee", "INTEGER DEFAULT 0"),
    ("assistant_journal", "envoi_filtre", "TEXT DEFAULT ''"),
    ("assistant_journal", "fil", "TEXT DEFAULT ''"),
    ("procedures", "validite_confirmee", "INTEGER DEFAULT 0"),
    ("marches", "mod_batiment_civil", "INTEGER DEFAULT 0"),
    ("marches", "limite_variation_pct", "REAL"),
    ("marches", "regime_garantie", "TEXT DEFAULT ''"),
    ("marches", "direction", "TEXT DEFAULT ''"),
    ("procedures", "direction", "TEXT DEFAULT ''"),
    ("decomptes", "date_regularisation", "TEXT"),
    ("avenants", "changement_nature", "INTEGER DEFAULT 0"),
    ("evenements", "date_limite", "TEXT"),
    ("utilisateurs", "acces_restreint", "INTEGER DEFAULT 0"),
    ("membres_commission", "login", "TEXT DEFAULT ''"),
]


def initialiser():
    c = connexion()
    c.executescript(SCHEMA)
    for table, col, decl in MIGRATIONS:
        if col not in colonnes(table):
            c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, decl))
    c.commit()


def lignes(sql, *args):
    return [dict(r) for r in connexion().execute(sql, args).fetchall()]


def ligne(sql, *args):
    r = connexion().execute(sql, args).fetchone()
    return dict(r) if r else None


def valeur(sql, *args):
    r = connexion().execute(sql, args).fetchone()
    return r[0] if r else None


def executer(sql, *args):
    c = connexion()
    try:
        cur = c.execute(sql, args)
        c.commit()
    except Exception:
        c.rollback()  # ne jamais laisser une transaction ouverte (verrou sur la base)
        raise
    return cur.lastrowid


def maintenant():
    return datetime.datetime.now().isoformat(timespec="seconds")


def journaliser(utilisateur, action, objet="", objet_id="", donnees=None, **details):
    if donnees:
        details = dict(donnees, **details)
    executer("INSERT INTO journal(date, utilisateur, action, objet, objet_id, details) VALUES (?,?,?,?,?,?)",
             maintenant(), utilisateur or "systeme", action, objet, str(objet_id),
             json.dumps(details, ensure_ascii=False, default=str))


def colonnes(table):
    return [r[1] for r in connexion().execute("PRAGMA table_info(%s)" % table).fetchall()]


def inserer(table, donnees, utilisateur=None):
    cols = [c for c in donnees if c in colonnes(table)]
    i = executer("INSERT INTO %s(%s) VALUES (%s)" % (table, ",".join(cols), ",".join("?" * len(cols))),
                 *[donnees[c] for c in cols])
    if utilisateur is not None:
        journaliser(utilisateur, "creation", table, i, donnees={c: donnees[c] for c in cols})
    return i


def modifier(table, ident, donnees, utilisateur=None, cle="id"):
    avant = ligne("SELECT * FROM %s WHERE %s=?" % (table, cle), ident) or {}
    cols = [c for c in donnees if c in colonnes(table) and c != cle]
    if not cols:
        return
    executer("UPDATE %s SET %s WHERE %s=?" % (table, ",".join("%s=?" % c for c in cols), cle),
             *[donnees[c] for c in cols], ident)
    changes = {c: [avant.get(c), donnees[c]] for c in cols if str(avant.get(c) or "") != str(donnees[c] or "")}
    if utilisateur is not None and changes:
        journaliser(utilisateur, "modification", table, ident, donnees=changes)
    return changes


def supprimer(table, ident, utilisateur):
    avant = ligne("SELECT * FROM %s WHERE id=?" % table, ident)
    executer("DELETE FROM %s WHERE id=?" % table, ident)
    journaliser(utilisateur, "suppression", table, ident, avant=avant)


def parametre(cle, defaut=None):
    v = valeur("SELECT valeur FROM parametres WHERE cle=?", cle)
    return defaut if v is None else v

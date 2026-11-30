# Support de formation : Agent IA des marchés publics de l'AFI

Durée conseillée : une demi-journée par profil, sur l'**environnement de formation** (données anonymisées, aucune alerte envoyée).

## Préparer la séance (administrateur technique)

1. `python -I outils\anonymiser.py formation` : copie anonymisée de la base.
2. `Lancer l'application.bat --env formation` : application sur http://localhost:8001, bandeau « ENVIRONNEMENT DE FORMATION ».
3. Créer un compte par participant (page Utilisateurs) avec le rôle qu'il aura en production.

## Tronc commun (30 minutes)

- Connexion, changement du mot de passe, langue arabe ou française, adresse pour les alertes (Mon compte).
- Règle d'or : l'application calcule et signale ; **elle ne décide rien**. Toute décision est saisie par une personne habilitée et tracée.
- Lire une échéance : règle, catégorie (réglementaire, contractuelle, interne, indicative), source et article, statut de validation, détail du calcul.
- Assistant : poser une question en arabe, en français ou en dialecte ; vérifier les sources [S1]… ; signaler une erreur. Ne jamais y saisir d'information confidentielle.

## Service des marchés et secrétariat des commissions

| Exercice | Où | Résultat attendu |
|---|---|---|
| Créer une procédure depuis une ligne du plan | Plan annuel → « créer » | Fiche avec contrôle du seuil et organes compétents |
| Saisir publication TUNEPS, presse et date limite | Fiche procédure | Échéance « Publication de l'avis » (art. 53) respectée ou en retard |
| Déposer le CCAP puis lancer le contrôle des clauses | Fiche → Pièces jointes ; Contrôle du dossier | Liste des mentions de l'art. 30 présentes ou absentes, avec source |
| Saisir la séance d'ouverture avec une convocation tardive | Contrôle du dossier → Séances | Anomalie « Convocation trois jours ouvrables avant » (art. 58) |
| Saisir une offre confidentielle | Fiche → Offres | Visible par les seuls rôles habilités |
| Suivre les étapes de la procédure simplifiée | Contrôle du dossier → Parcours | Étapes de l'art. 51, écarts signalés |
| Importer un export TUNEPS et traiter les propositions | Connecteurs | Rien n'est modifié avant acceptation |
| Rattacher une procédure à ses commissions, lier un membre à son compte, déclarer un blocage puis remettre le rapport signé | Fiche procédure → Commissions chargées ; Commissions ; Espace des commissions | Mission « bloquée » puis « livrable remis » ; date reportée dans la fiche, échéance de l'avis (20 jours, art. 72) calculée |
| Demander à l'assistant « j'ai besoin d'acheter 40 ordinateurs », donner le prix unitaire, puis cliquer « Simuler la publication sur TUNEPS » | Assistant → Simulation TUNEPS | Procédure simplifiée, date limite, cautionnement ; repérer les 6 offres fictives anormales et conduire la passation jusqu'à la notification |

## Administrateur juridique

| Exercice | Où | Résultat attendu |
|---|---|---|
| Valider une règle, puis la modifier | Règles et délais | La modification repasse la règle à « modifiée, à revalider » |
| Saisir une note DG fixant 30 jours pour l'avis de la commission | Notes internes | Note **bloquée** : contraire à l'art. 72 (test de contradiction) |
| Activer le délai interne de 15 jours sans note validée | Règles et délais | Activation refusée |
| Chercher la version de l'art. 53 applicable en 2016 et en 2026 | Cohérence et versions | Texte initial en 2016 ; décret 2018-416 en 2026 |
| Déposer une note interne, la qualifier, la valider | Référentiel | Inactive pour l'assistant tant qu'elle n'est pas validée |
| Traiter une nouveauté de veille et un signalement | Veille ; Signalements | Décision motivée et tracée |
| Ajouter une étape du manuel AFI | Parcours et manuel art. 51 | Étape « non validée », visible dans le contrôle des dossiers |

## Direction technique et direction financière

- Fiche marché : ordre de service de commencement, arrêt et reprise, avenant signé avec avis : la fin contractuelle est recalculée et l'ancienne date reste dans l'historique.
- Décomptes : dépôt, constatation, mandatement, paiement (art. 101 à 103) ; motifs si le paiement est bloqué.
- Garanties : échéances ; la mainlevée reste une décision humaine.
- Pénalités : calcul affiché avec la formule et le plafond, à valider.
- Rapprochement financier : importer un export, lire les écarts.

## Direction Générale

- Tableau de bord : chaque chiffre ouvre la liste qui le compose.
- Scénarios : retard de 30 jours sur une procédure (marge avant l'expiration des offres), glissement d'un marché (pénalités exposées), relance après infructuosité. Lire les hypothèses et leur origine.
- Historique : situation des alertes à une date passée.
- Alertes par courriel : récapitulatif quotidien des escalades et dépassements.

## Évaluation de fin de séance

Chaque participant refait un exercice de son profil sans aide. Les difficultés sont notées dans le registre des anomalies (`registre_anomalies.csv`) ou dans les signalements.

## Accompagnement au démarrage

- Première semaine : application utilisée en parallèle du fichier Excel (pilote, T4.9) ; écarts notés.
- Point hebdomadaire avec le service des marchés et le référent juridique pendant un mois.
- Guide complet : `app/GUIDE.md` ; manuel des procédures : `MANUEL_PROCEDURES.md`.

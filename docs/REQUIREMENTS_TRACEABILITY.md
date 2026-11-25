# Requirements traceability — Phase 1 baseline

Source: working AFI specification of 13 November 2026, sections cited below. These are paraphrased requirements and proposed verification criteria, not implemented features or validated legal rules. BF07 desirable; all other BF mandatory. Assistant allocation is proposed. All acceptance tests below are pending implementation unless explicitly inventory-related.

| ID | Requirement | Priority / source type | Owner | Planned acceptance evidence |
|---|---|---|---|---|
| BF01 | Reply in FR, AR, TN | Mandatory, functionality | All | Trilingual equivalent questions; RTL UI later |
| BF02 | Cite exact legal text, article, applicable version and link | Mandatory, regulatory evidence | All | No unsupported legal answers; temporal citations |
| BF03 | Distinguish legal, contractual, internal and recommendation | Mandatory, mixed | All | Source labels, conflict tests |
| BF04 | Check nature, TTC estimate and simplified procedure eligibility | Mandatory, regulatory | Passation | Four Art. 50 categories, both boundaries and exceptions after legal verification |
| BF05 | Identify competent commission and basis | Mandatory, regulatory/internal | Passation | Distinguish specific purchasing, opening, evaluation and control committees; unknown role blocked |
| BF06 | Check dossier pieces and clauses | Mandatory, regulatory/contractual | Passation | Missing or incompatible documents flagged with cited Art. 29/30, applicable CCAG |
| BF07 | Draft notices, letters, PVs, reports | Desirable, proposed functionality | Passation/Exécution | Draft marker, no signature or dispatch |
| BF08 | Track publication, receipt, opening, evaluation, award | Mandatory, functionality | Passation | Event journal, evidence and timestamps |
| BF09 | Check published evaluation methodology | Mandatory, regulatory/contractual | Passation | No new criteria after publication; arithmetic and discrepancies only |
| BF10 | Track committee transmissions, incomplete dossiers, reserves, opinions | Mandatory, functionality | Passation | Versioned event and evidence history |
| BF11 | Track approval, signature, notification and guarantees | Mandatory, contractual/regulatory | Passation | Verify documentary proof; no autonomous action |
| BF12 | Physical/financial progress, statements and payments | Mandatory, functionality | Exécution | Reconcile authorized source database; unknown values not zero |
| BF13 | Track amendments, variations and required prior opinions | Mandatory, regulatory/contractual | Exécution | Art. 83–87 checks; alert before required approvals |
| BF14 | Calculate penalties using actual contract and CCAG | Mandatory, contractual | Exécution | Decimal arithmetic, formula, cap, exceptions, human validation |
| BF15 | Track receptions and final settlement | Mandatory, regulatory | Exécution | Art. 104 separate 90/20-day triggers (candidate until verified) |
| BF16 | Verifiable executive dashboard | Mandatory, functionality | Direction générale | Traceable indicator definition, facts vs alerts, access scope |
| BF17 | Manage texts, versions, dates, repeal/amendment | Mandatory, regulatory evidence | Shared | Version selection, audit and authorized approval |
| BF18 | Block autonomous award, rejection, approval, signing, notification and payment | Mandatory, governance | All | Negative authorization/action tests |

## Nine lifecycle stages (section V)

| ID | Phase | Candidate data and source evidence | Proposed verification |
|---|---|---|---|
| LC01 | Programmation | Need, annual plan, TTC estimates, category | Detect possible splitting; plan date evidence |
| LC02 | Définition/préparation | Specifications, allotment, criteria, Art. 16/29/30, CCAG | Checklist by verified category |
| LC03 | Choix procédure/organe | Estimate, Art. 50/51, competent bodies | Threshold boundaries, no unsupported commission |
| LC04 | Publicité | Notice, support, clarification, extension; Art. 51/53 | Event triggers, applicable minimum and exceptions |
| LC05 | Réception/ouverture | Receipt, TUNEPS event, commission invitation, PV, supplements; Art. 59/60 | Evidence and exact dates; distinguish procedure types |
| LC06 | Évaluation | Published methodology, offers, arithmetic, report; Art. 63–67/51 | No post-publication criteria or automated elimination |
| LC07 | Contrôle/attribution/publication | Completeness, reserves, opinions, decisions; Art. 70–73/163 | Completeness validated, history, no automated decision |
| LC08 | Signature/approbation/notification | Visas, guarantees, approval, signature and notification | Evidence-linked events and approvals |
| LC09 | Exécution/réception/règlement | OS, progress, statements, payments, penalties, amendments, guarantees, receptions; Art. 83–104 | Contract-specific triggers and final settlement tests |

## Fourteen use cases (section X)

| ID | Use case | Main actor | Expected data / acceptance |
|---|---|---|---|
| UC01 | Legal question | Authorized agent | Exact versioned evidence and abstention |
| UC02 | Simplified threshold check | Procurement service/buyer | TTC, category, date and verified boundaries |
| UC03 | Identify commission | Procurement service | Competence source, amount and procedure |
| UC04 | Prepare/check dossier | Procurement/technical service | Required-document checklist and source |
| UC05 | Publication and clarification | Procurement service | Publication, query, response, extension events |
| UC06 | Opening session | Competent commission/secretariat | Invitation, receipt and opening PV evidence |
| UC07 | Evaluation comparison | Evaluation or purchasing commission | Published criteria, objective calculations, draft only |
| UC08 | Report/control opinion tracking | Procurement/secretariat | Complete dossier, reservations and opinions history |
| UC09 | Award/approval/signature/notification | Buyer/procurement | Authorized decision and documentary dates |
| UC10 | Execution, OS, statements and amendments | Technical/procurement | Contract and event lineage |
| UC11 | Payment deadlines and guarantees | Finance/authorized service | Validated trigger, calculation and evidence |
| UC12 | Reception and settlement | Technical/procurement | Separate provisional/final events, settlement triggers |
| UC13 | Portfolio dashboard | Direction générale | Defined, reconciled and access-scoped indicators |
| UC14 | Update reference corpus and deadlines | Authorized legal administrator | Candidate diff, approval, history and rollback |

## Annexes and cross-cutting requirements

| ID | Section | Required data / requirement | Future acceptance |
|---|---|---|---|
| A1.1 | Annex 1 §1.1 | Legal texts, all relevant official portal sections, Q&A, internal sources and contract documents | Coverage inventory by source, source authority and gaps |
| A1.2 | Annex 1 §1.2 | PDF/Word/Excel/web, Arabic/French OCR, article/theme/version indexing, original URL/hash/time | Reproducible extraction, page/art evidence, no historical practice elevated to rule |
| A1.3 | Annex 1 §1.3 | Daily weekday and on-demand monitoring, additions/removals/diffs, no-change report, potential impact | Synthetic change detection, review workflow before activation |
| A1.4 | Annex 1 §1.4 | Paired question/response, case context and submitted/pending/responded states | Unanswered question never treated as official answer |
| A2.1 | Annex 2 §2.1 | Four deadline classes: regulatory/internal/contractual/indicative | Source category mandatory; internal never labeled statutory |
| A2.2 | Annex 2 §2.2 | Trigger, proof, duration/unit, computation, responsible actor, history | Required fields; block missing computation semantics |
| A2.3 | Annex 2 §2.3 | DG instructions, 15-working-day report example conditional on note | Missing note prevents activation |
| A2.4 | Annex 2 §2.4 | Deadline matrix from plan through guarantee release | Separate triggers for every phase; no invented uniform duration |
| A2.5 | Annex 2 §2.5 | Deterministic calculation, validated completeness and pauses/extensions, alerts and retroactive audit | Calendar/working day/holiday tests, historical recalculation |
| A3.1 | Annex 3 | Hierarchy, temporal version, conflict, watch, FAQ, internal/regulatory deadlines, calendar, audit | Tests with authorized gold scenarios; no unsupported answer |
| A3.2 | Annex 3 §3.1 | Internal notes, manual, models, CCAG, Q&A, reviewers and access | Required documents accounted for; gaps blocked |
| A3.3 | Annex 3 §3.2 | Official portal seed URLs, evolving discovery | Source registry plus coverage, no unauthorized collection |
| X01 | §XI | Internal role/direction/market/confidentiality permissions, audit, human control, injection defense | Negative access and external action tests |
| X02 | §XII | Responsive trilingual/RTL web, AFI read-only integrations subject to study, article retrieval, deterministic rules, environment separation, encryption/backup | Authorized integration and security/recovery tests |
| X03 | §XIII | Architecture, assistants, validated corpus, deadline registry, digital procedures, connectors, tests, docs, acceptance and training | Final delivery checklist and AFI review |
| X04 | §XIV | Pilot owner, commission organization, manual, consolidated law, DG note, signature circuits, CCAG, data sources, provider authorization | Explicit AFI confirmations; no assumed answers |

All legal article numbers are pointers from the working specification, not independently verified current law. All rows in this matrix are requirements captured, not implementation acceptance passed.

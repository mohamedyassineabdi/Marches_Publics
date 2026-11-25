# Excel data dictionary (candidate mapping)

Workbook template: sheet `آجال الصفقات`, header bands rows 6–7; sheet `لوحة القيادة` has a small dashboard. Use coordinates and source hash, not ordinal alone as identity. Rows with numeric cached B and populated D are parent candidates; continuations derive from merged B spans, not arbitrary forward-fill. Other content rows are separate review candidates. These rules are template-specific and do not establish legal procurement identity. Preserve original Excel value, formula text or shared formula reference, cached type, style, epoch and cell reference; never overwrite source. Cached formula values may be stale.

| Columns | Candidate field mapping | Data caution |
|---|---|---|
| B,C,D | ordinal, AO/CS reference, subject | missing reference is unknown; stable surrogate; retain lot labels |
| E,F,G,H–K | validity deadline, procedure type, duration, progress | procedure labels observed; duration units from header; progress requires semantics review |
| L,M | planned insertion, variance | Excel date vs derived difference; negative/text outputs |
| N,O,P | actual TUNEPS insertion, opening, elapsed | date/time text mixed with serials; no time zone assumption |
| Q,R,S,T,U | evaluation transfer, derived deadline, report receipt, duration, DG authorization | R adds calendar days in formula; internal rule not verified; T may depend on TODAY |
| V–Z | offer validity base and J60/J90/J120, advance reminder | formula outputs only; tender clauses and trigger need verification |
| AA–AD | commission reference, submission date, observations, contractor/bidder field | distinguish commissions; confidential |
| AE–AG | board reference, date, observations | board decision not inferred from row |
| AH–AL | signature, registration, contract amount, reference, subject | dates absent in observed candidate rows; amount text must be parsed with explicit locale and scale; never coerce status to zero |

Source references and detailed formulas, errors, formatting profiles, repeated candidate groups and unmapped rows are recorded in ignored `reports/inventory.json`. Shared-formula followers are represented with OOXML attributes, not expanded or evaluated. Conditional formatting does not establish legal requirements. Full cleaning and typed date/amount conversion belong to Phase 2, after ambiguity review.

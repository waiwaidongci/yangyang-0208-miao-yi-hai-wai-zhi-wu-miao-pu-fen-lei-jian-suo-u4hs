"""Expose the business operations through the CLI and authenticated JSON transport."""
from domain import taxa, proofs, lexicon, lookup, manifests

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

OPERATIONS = {
    'register-taxon': (taxa.create, TEAM),
    'revise-taxon': (taxa.revise, ADMIN),
    'inspect-taxon': (taxa.inspect, ALL),
    'taxon-revisions': (taxa.trace, TEAM),
    'genus-candidates': (taxa.browse, ALL),
    'compare-taxon': (taxa.compare, TEAM),
    'file-name-proof': (proofs.propose, TEAM),
    'adjudicate-name': (proofs.decide, ADMIN),
    'name-proof-history': (proofs.trace, TEAM),
    'alias-collision': (proofs.collision, TEAM),
    'translation-review': (proofs.review_queue, TEAM),
    'compile-lexicon': (lexicon.build, TEAM),
    'sign-lexicon': (lexicon.promote, ADMIN),
    'lexicon-status': (lexicon.overview, ALL),
    'lexicon-delta': (lexicon.diff, TEAM),
    'identify-plant': (lookup.identify, ALL),
    'lookup-quality': (lookup.telemetry, TEAM),
    'suggest-plant-alias': (lookup.related, ALL),
    'open-identification-sheet': (manifests.begin, TEAM),
    'add-specimen': (manifests.attach, TEAM),
    'inspect-identification-sheet': (manifests.view, TEAM),
    'sign-identification-sheet': (manifests.seal, ADMIN),
    'remove-specimen': (manifests.drop, TEAM),
    'taxon-export-impact': (taxa.impact, TEAM),
    'translation-source-status': (proofs.source_report, TEAM),
    'taxon-proofs': (proofs.evidence_for_taxon, TEAM),
    'lexicon-diagnostics': (lexicon.explain_gaps, TEAM),
    'refresh-identification-sheet': (manifests.rebase, TEAM),
}

NO_REPLAY = frozenset(OPERATIONS)

worker_once = manifests.abandon_expired

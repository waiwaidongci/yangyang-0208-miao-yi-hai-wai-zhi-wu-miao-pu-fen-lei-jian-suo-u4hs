CREATE TABLE translation_proofs (
    proof TEXT PRIMARY KEY,
    taxon TEXT NOT NULL REFERENCES nursery_taxa(code),
    locale TEXT NOT NULL CHECK(locale IN ('zh','en','es','ja')),
    display TEXT NOT NULL,
    normalized TEXT NOT NULL,
    reference TEXT NOT NULL,
    source_kind TEXT NOT NULL CHECK(source_kind IN ('registry','catalogue','grower')),
    stance TEXT NOT NULL CHECK(stance IN ('proposed','approved','rejected','withdrawn')),
    revision INTEGER NOT NULL CHECK(revision>0),
    UNIQUE(taxon,locale,normalized,reference)
);
CREATE TABLE proof_decisions (
    proof TEXT NOT NULL REFERENCES translation_proofs(proof),
    revision INTEGER NOT NULL,
    stance TEXT NOT NULL CHECK(stance IN ('approved','rejected','withdrawn')),
    adjudicated INTEGER NOT NULL,
    explanation TEXT NOT NULL,
    PRIMARY KEY(proof,revision)
);
CREATE INDEX proof_locale_name ON translation_proofs(locale,normalized,stance);

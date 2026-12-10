CREATE TABLE identification_sheets (
    sheet TEXT PRIMARY KEY,
    target TEXT NOT NULL,
    edition INTEGER NOT NULL REFERENCES language_editions(version),
    opened INTEGER NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN ('draft','signed','cancelled')),
    sealed INTEGER
);
CREATE TABLE sheet_specimens (
    sheet TEXT NOT NULL REFERENCES identification_sheets(sheet),
    taxon TEXT NOT NULL REFERENCES nursery_taxa(code),
    target_proof TEXT NOT NULL REFERENCES translation_proofs(proof),
    proof_revision INTEGER NOT NULL,
    taxon_revision INTEGER NOT NULL,
    accepted_name TEXT NOT NULL,
    display TEXT NOT NULL,
    units INTEGER NOT NULL CHECK(units BETWEEN 1 AND 10000),
    PRIMARY KEY(sheet,taxon)
);

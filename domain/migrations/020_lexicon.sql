CREATE TABLE language_editions (
    version INTEGER PRIMARY KEY,
    parent INTEGER REFERENCES language_editions(version),
    stage TEXT NOT NULL CHECK(stage IN ('draft','active','superseded')),
    built INTEGER NOT NULL,
    released INTEGER CHECK(released>=built)
);
CREATE UNIQUE INDEX language_active ON language_editions(stage) WHERE stage='active';
CREATE TABLE language_entries (
    version INTEGER NOT NULL REFERENCES language_editions(version),
    proof TEXT NOT NULL REFERENCES translation_proofs(proof),
    taxon TEXT NOT NULL REFERENCES nursery_taxa(code),
    proof_revision INTEGER NOT NULL,
    taxon_revision INTEGER NOT NULL,
    locale TEXT NOT NULL,
    normalized TEXT NOT NULL,
    PRIMARY KEY(version,proof)
);
CREATE INDEX compiled_names ON language_entries(version,locale,normalized);

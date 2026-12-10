CREATE TABLE nursery_taxa (
    code TEXT PRIMARY KEY,
    scientific TEXT NOT NULL COLLATE NOCASE UNIQUE,
    genus TEXT NOT NULL,
    family TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('active','hold','retired')),
    revision INTEGER NOT NULL CHECK(revision>0),
    changed INTEGER NOT NULL
);
CREATE TABLE taxon_changes (
    code TEXT NOT NULL REFERENCES nursery_taxa(code),
    revision INTEGER NOT NULL,
    scientific TEXT NOT NULL,
    family TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('active','hold','retired')),
    actor TEXT NOT NULL,
    changed INTEGER NOT NULL,
    PRIMARY KEY(code,revision)
);
CREATE INDEX nursery_taxa_by_genus ON nursery_taxa(genus,state,code);

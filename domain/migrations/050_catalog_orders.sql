-- English supply catalogue provenance and the buyer's proofing identification orders.
-- The catalogue holds 256 approved source entries: 254 "fullmoon maple",
-- one "garden maple" and one "bigleaf hydrangea". Entries are aggregated by
-- English name and, crucially, by nursery taxon code (种号).

CREATE TABLE catalog_listings (
    listing_id TEXT PRIMARY KEY,
    catalog TEXT NOT NULL,
    seq INTEGER NOT NULL,
    name TEXT NOT NULL,
    normalized TEXT NOT NULL,
    taxon TEXT NOT NULL REFERENCES nursery_taxa(code),
    reference TEXT NOT NULL,
    source_kind TEXT NOT NULL DEFAULT 'catalogue'
        CHECK(source_kind IN ('registry','catalogue','grower')),
    stance TEXT NOT NULL DEFAULT 'approved'
        CHECK(stance IN ('approved','rejected','withdrawn')),
    approved_at INTEGER NOT NULL,
    UNIQUE(catalog, seq)
);
CREATE INDEX catalog_listings_name ON catalog_listings(catalog, normalized, taxon);
CREATE INDEX catalog_listings_taxon ON catalog_listings(taxon, stance);

-- One proofing procurement identification order per business order number.
-- The opening counts are frozen: a later stock stop must not rewrite history.
CREATE TABLE proof_orders (
    order_no TEXT PRIMARY KEY,
    catalog TEXT NOT NULL,
    opened INTEGER NOT NULL,
    stage TEXT NOT NULL DEFAULT 'issued' CHECK(stage IN ('issued','cancelled')),
    reported_name_count INTEGER NOT NULL CHECK(reported_name_count >= 0),
    species_count INTEGER NOT NULL CHECK(species_count >= 0),
    selection_policy TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);

-- Frozen source-query groups as they were when the order was opened:
-- every distinct English name reported, its 种号 and its catalogue出处.
CREATE TABLE proof_order_groups (
    order_no TEXT NOT NULL REFERENCES proof_orders(order_no),
    position INTEGER NOT NULL,
    name TEXT NOT NULL,
    normalized TEXT NOT NULL,
    taxon TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    reference TEXT NOT NULL,
    entry_count INTEGER NOT NULL CHECK(entry_count >= 1),
    state_at_open TEXT NOT NULL DEFAULT 'active'
        CHECK(state_at_open IN ('active','hold','retired')),
    PRIMARY KEY(order_no, name)
);

-- Exactly two print slots; the two selected distinct English names are the
-- authoritative print decision recorded on this identification sheet.
CREATE TABLE proof_order_labels (
    order_no TEXT NOT NULL REFERENCES proof_orders(order_no),
    slot INTEGER NOT NULL CHECK(slot BETWEEN 1 AND 2),
    name TEXT NOT NULL,
    normalized TEXT NOT NULL,
    taxon TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    reference TEXT NOT NULL,
    entry_count INTEGER NOT NULL CHECK(entry_count >= 1),
    PRIMARY KEY(order_no, slot),
    UNIQUE(order_no, name)
);

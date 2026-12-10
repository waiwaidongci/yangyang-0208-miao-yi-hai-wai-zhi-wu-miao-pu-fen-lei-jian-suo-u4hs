CREATE TABLE identification_queries (
    query_token TEXT PRIMARY KEY,
    requested INTEGER NOT NULL,
    locale TEXT NOT NULL,
    target TEXT NOT NULL,
    edition INTEGER REFERENCES language_editions(version),
    result TEXT NOT NULL CHECK(result IN ('unreadable','unmatched','ambiguous','resolved','needs_confirmation'))
);
CREATE INDEX query_locale_results ON identification_queries(locale,requested,result);

CREATE TABLE IF NOT EXISTS scheme (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS variant (
    amfi_code TEXT PRIMARY KEY, scheme_id TEXT NOT NULL REFERENCES scheme,
    plan TEXT NOT NULL, option TEXT NOT NULL, observed_on TEXT NOT NULL,
    isin_growth_or_payout TEXT, isin_reinvestment TEXT
);
-- ISO year, year-month or calendar date preserves the disclosure's published precision.
CREATE TABLE IF NOT EXISTS source_version (
    id INTEGER PRIMARY KEY, url TEXT NOT NULL, content_hash TEXT NOT NULL,
    published_on TEXT, effective_on TEXT, reporting_period TEXT, last_verified_on TEXT NOT NULL,
    UNIQUE(url, content_hash)
);
CREATE TABLE IF NOT EXISTS evidence_block (
    version_id INTEGER NOT NULL REFERENCES source_version, block_id TEXT NOT NULL,
    scheme_id TEXT REFERENCES scheme, section_or_page TEXT NOT NULL, eligible_text TEXT NOT NULL,
    PRIMARY KEY(version_id, block_id)
);
CREATE TABLE IF NOT EXISTS refresh_run (
    id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
    status TEXT NOT NULL CHECK(status IN ('staging','healthy','failed'))
);
CREATE TABLE IF NOT EXISTS index_release (
    id INTEGER PRIMARY KEY REFERENCES refresh_run, collection TEXT NOT NULL UNIQUE,
    embedding_model TEXT NOT NULL, embedding_revision TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS active_index (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), release_id INTEGER NOT NULL REFERENCES index_release
);
CREATE TABLE IF NOT EXISTS field_verification (
    id INTEGER PRIMARY KEY, scheme_id TEXT NOT NULL REFERENCES scheme,
    variant_code TEXT REFERENCES variant, field TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('verified','officially_inapplicable','unverified')),
    reason TEXT, version_id INTEGER, block_id TEXT,
    CHECK((status='unverified' AND reason IS NOT NULL) OR (version_id IS NOT NULL AND block_id IS NOT NULL)),
    FOREIGN KEY(version_id,block_id) REFERENCES evidence_block(version_id,block_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS field_scope ON field_verification(scheme_id,IFNULL(variant_code,''),field);
CREATE TABLE IF NOT EXISTS service_count (
    outcome TEXT PRIMARY KEY CHECK(outcome IN ('invalid','clarification','insufficient_evidence','refusal')),
    total INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS disclosure_metadata (
    version_id INTEGER NOT NULL, block_id TEXT NOT NULL, metadata_json TEXT NOT NULL,
    PRIMARY KEY(version_id, block_id),
    FOREIGN KEY(version_id, block_id) REFERENCES evidence_block(version_id, block_id)
);
CREATE TABLE IF NOT EXISTS chunk_parent_block (
    parent_id TEXT NOT NULL, ordinal INTEGER NOT NULL, version_id INTEGER NOT NULL, block_id TEXT NOT NULL,
    PRIMARY KEY(parent_id, ordinal),
    FOREIGN KEY(version_id,block_id) REFERENCES evidence_block(version_id,block_id)
);
CREATE TABLE IF NOT EXISTS index_chunk (
    collection TEXT NOT NULL, chunk_id TEXT NOT NULL, parent_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
    token_count INTEGER NOT NULL CHECK(token_count BETWEEN 1 AND 512),
    PRIMARY KEY(collection,chunk_id)
);
CREATE TABLE IF NOT EXISTS retrieval_count (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), total INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS published_snapshot (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    current_id TEXT NOT NULL, previous_id TEXT
);
CREATE TABLE IF NOT EXISTS groww_index (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), collection TEXT NOT NULL, fingerprint TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS safety_index (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), collection TEXT NOT NULL, fingerprint TEXT NOT NULL
);

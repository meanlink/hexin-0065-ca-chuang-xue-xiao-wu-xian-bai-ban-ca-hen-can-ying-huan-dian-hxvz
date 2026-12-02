CREATE TABLE wipe_scans (
    ref text PRIMARY KEY,
    head_code text NOT NULL,
    revision smallint NOT NULL,
    light_profile text NOT NULL,
    grid jsonb NOT NULL CHECK (jsonb_array_length(grid)=8),
    mode text NOT NULL CHECK (mode IN ('initial','verification')),
    FOREIGN KEY (head_code,revision) REFERENCES wipe_pads(head_code,revision),
    UNIQUE (ref,head_code,revision)
);
CREATE TABLE texture_examples (
    ref text PRIMARY KEY,
    pattern text NOT NULL CHECK (pattern IN ('clear','horizontal','spots')),
    grid jsonb NOT NULL CHECK (jsonb_array_length(grid)=8)
);
CREATE TABLE ghost_findings (
    scan_ref text PRIMARY KEY REFERENCES wipe_scans(ref),
    pattern text NOT NULL CHECK (pattern IN ('clear','horizontal','spots','uncertain')),
    posterior numeric(8,7) NOT NULL CHECK (posterior BETWEEN 0 AND 1),
    patches jsonb NOT NULL,
    library_count smallint NOT NULL CHECK (library_count >= 12),
    fingerprint char(64) NOT NULL
);

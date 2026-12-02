CREATE TABLE pad_swaps (
    ref text PRIMARY KEY,
    origin_scan text NOT NULL UNIQUE REFERENCES ghost_findings(scan_ref),
    head_code text NOT NULL,
    old_revision smallint NOT NULL,
    new_revision smallint NOT NULL,
    changed_by text NOT NULL REFERENCES users(username),
    FOREIGN KEY (origin_scan,head_code,old_revision) REFERENCES wipe_scans(ref,head_code,revision),
    FOREIGN KEY (head_code,new_revision) REFERENCES wipe_pads(head_code,revision),
    UNIQUE (head_code,new_revision),
    UNIQUE (ref,head_code,new_revision),
    CHECK (new_revision=old_revision+1)
);
CREATE TABLE pad_check_receipts (
    swap_ref text PRIMARY KEY,
    head_code text NOT NULL,
    revision smallint NOT NULL,
    scan_ref text NOT NULL UNIQUE REFERENCES ghost_findings(scan_ref),
    checked_by text NOT NULL REFERENCES users(username),
    FOREIGN KEY (swap_ref,head_code,revision) REFERENCES pad_swaps(ref,head_code,new_revision),
    FOREIGN KEY (scan_ref,head_code,revision) REFERENCES wipe_scans(ref,head_code,revision)
);

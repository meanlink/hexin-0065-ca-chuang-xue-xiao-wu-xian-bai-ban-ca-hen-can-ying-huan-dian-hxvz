-- 040_pad_pairs.sql
-- 双图转向配对：同一板面、同一扫光、同一擦垫的“原向 + 转九十度”两张擦痕图。
-- 横纹必须跟着擦垫转向（原向 horizontal、转向后 vertical）才允许换垫；
-- 补拍只替换配对中的一张并使旧配对失效；补拍与换垫按入账顺序裁决。

ALTER TABLE wipe_scans
    ADD COLUMN IF NOT EXISTS orientation text
        CHECK (orientation IN ('original', 'turned'));

ALTER TABLE ghost_findings
    ADD COLUMN IF NOT EXISTS direction text
        CHECK (direction IN ('horizontal', 'vertical', 'none')),
    ADD COLUMN IF NOT EXISTS training_run char(64);

CREATE TABLE scan_pairs (
    ref text PRIMARY KEY,
    head_code text NOT NULL REFERENCES wiper_heads(code),
    revision smallint NOT NULL,
    light_profile text NOT NULL,
    original_scan_ref text NOT NULL UNIQUE REFERENCES wipe_scans(ref),
    turned_scan_ref text NOT NULL UNIQUE REFERENCES wipe_scans(ref),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'judging', 'eligible', 'ineligible',
                          'uncertain', 'failed', 'consumed')),
    verdict text CHECK (verdict IN ('eligible', 'ineligible', 'uncertain', 'failed')),
    reason text,
    training_fingerprint char(64),
    replaced_slot text CHECK (replaced_slot IN ('original', 'turned')),
    created_by text NOT NULL REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    judged_at timestamptz,
    FOREIGN KEY (head_code, revision) REFERENCES wipe_pads(head_code, revision)
);

-- 每次配对构成的不可变版本：补拍只换一张，旧版本仍可被换垫单“用原配对重试”。
CREATE TABLE scan_pair_versions (
    pair_ref text NOT NULL REFERENCES scan_pairs(ref),
    version integer NOT NULL CHECK (version >= 1),
    original_scan_ref text NOT NULL REFERENCES wipe_scans(ref),
    turned_scan_ref text NOT NULL REFERENCES wipe_scans(ref),
    change_kind text NOT NULL CHECK (change_kind IN ('created', 'supplement')),
    replaced_slot text CHECK (replaced_slot IN ('original', 'turned')),
    changed_by text NOT NULL REFERENCES users(username),
    changed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (pair_ref, version)
);

ALTER TABLE pad_swaps
    ADD COLUMN IF NOT EXISTS pair_ref text REFERENCES scan_pairs(ref),
    ADD COLUMN IF NOT EXISTS pair_version integer,
    ADD COLUMN IF NOT EXISTS turned_scan text REFERENCES wipe_scans(ref),
    ADD COLUMN IF NOT EXISTS label text,
    ADD COLUMN IF NOT EXISTS state text NOT NULL DEFAULT 'issued'
        CHECK (state IN ('issued', 'awaiting_judgment', 'judgment_failed', 'rejected')),
    ADD COLUMN IF NOT EXISTS message text;

-- 换垫单可先入账为“待新判”，领垫（新擦垫版本）延后到配对判定合格后一次完成；
-- 因此 new_revision 不再要求 wipe_pads 中已存在该行。应用层仍保证只领一次垫。
ALTER TABLE pad_swaps DROP CONSTRAINT IF EXISTS pad_swaps_head_code_new_revision_fkey;

-- 旧约束要求 origin_scan 已有 ghost_findings；待判换垫单入账时新配对可能尚未判纹，
-- 改为只要求扫描本身存在（(origin_scan,head_code,old_revision) 复合外键仍在）。
ALTER TABLE pad_swaps DROP CONSTRAINT IF EXISTS pad_swaps_origin_scan_fkey;
ALTER TABLE pad_swaps
    ADD CONSTRAINT pad_swaps_origin_scan_scan_fkey
    FOREIGN KEY (origin_scan) REFERENCES wipe_scans(ref);

CREATE INDEX IF NOT EXISTS scan_pairs_head_revision_idx
    ON scan_pairs (head_code, revision);
CREATE INDEX IF NOT EXISTS pad_swaps_pair_idx ON pad_swaps (pair_ref);
CREATE INDEX IF NOT EXISTS scan_pair_versions_scan_idx
    ON scan_pair_versions (original_scan_ref, turned_scan_ref);

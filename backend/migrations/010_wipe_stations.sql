CREATE TABLE board_bays (
    code text PRIMARY KEY,
    room text NOT NULL,
    light_profile text NOT NULL
);
CREATE TABLE wiper_heads (
    code text PRIMARY KEY,
    bay_code text NOT NULL REFERENCES board_bays(code)
);
CREATE TABLE wipe_pads (
    head_code text NOT NULL REFERENCES wiper_heads(code),
    revision smallint NOT NULL CHECK (revision >= 1),
    label text NOT NULL UNIQUE,
    PRIMARY KEY (head_code,revision)
);

from psycopg.types.json import Jsonb

from domain.training import examples


def seed(conn):
    conn.execute(
        """INSERT INTO board_bays (code,room,light_profile) VALUES ('BAY-R4','West Teaching Room','LIGHT-GRAZE')
           ON CONFLICT (code) DO NOTHING""",
    )
    conn.execute(
        """INSERT INTO wiper_heads (code,bay_code) VALUES ('HEAD-X02','BAY-R4')
           ON CONFLICT (code) DO NOTHING""",
    )
    conn.execute(
        """INSERT INTO wipe_pads (head_code,revision,label) VALUES ('HEAD-X02',1,'PAD-STOCK02')
           ON CONFLICT (head_code,revision) DO NOTHING""",
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO texture_examples (ref,pattern,grid) VALUES (%s,%s,%s)
               ON CONFLICT (ref) DO NOTHING""", [(code, label, Jsonb(grid)) for code, label, grid in examples()],
        )

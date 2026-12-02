from random import Random

LABELS = ("clear", "horizontal", "spots")


def examples():
    rng = Random(22405)
    for kind in LABELS:
        for index in range(10):
            values = [[rng.randint(223, 252) for _ in range(8)] for _ in range(8)]
            if kind == "horizontal":
                selected = 1 + index % 6
                for column in range(8):
                    values[selected][column] = rng.randint(75, 115)
            if kind == "spots":
                for row, column in [(1, index % 5 + 1), (3, (index + 2) % 5 + 1), (5, 6), (6, 2)]:
                    values[row][column] = rng.randint(65, 120)
            yield f"IMG-{kind.upper()}-{index+1:02d}", kind, values

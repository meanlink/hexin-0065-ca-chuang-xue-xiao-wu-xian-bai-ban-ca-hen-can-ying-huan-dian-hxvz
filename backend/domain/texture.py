"""Fixed-light intensity, directional gradients and dark-row concentration."""
from typing import Annotated

import numpy as np
from pydantic import Field, StrictInt

Pixel = Annotated[StrictInt, Field(ge=0, le=255)]
Row = Annotated[list[Pixel], Field(min_length=8, max_length=8)]
Grid = Annotated[list[Row], Field(min_length=8, max_length=8)]


def patches(grid):
    gray = np.asarray(grid, dtype=float) / 255
    darkness = 1 - gray
    gradient_horizontal = float(np.abs(np.diff(gray, axis=1)).mean())
    gradient_vertical = float(np.abs(np.diff(gray, axis=0)).mean())
    return {
        "average_darkness": round(float(darkness.mean()), 6),
        "row_gradients": round(gradient_vertical, 6),
        "column_gradients": round(gradient_horizontal, 6),
        "dark_row_fraction": round(float((darkness > 0.30).mean(axis=1).max()), 6),
        "dark_column_fraction": round(float((darkness > 0.30).mean(axis=0).max()), 6),
        "patch_deviation": round(float(gray.std()), 6),
    }

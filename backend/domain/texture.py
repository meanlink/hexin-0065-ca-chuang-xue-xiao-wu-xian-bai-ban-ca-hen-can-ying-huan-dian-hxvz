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


def grain_direction(metrics: dict) -> str:
    """Direction of the dominant stripe structure in the fixed scan frame.

    A horizontal (transverse) strip is a dark band running across columns: it
    maximises ``dark_row_fraction`` and the row-to-row gradient.  Rotating the
    pad (or the captured grid) by 90 degrees swaps the two axes.  Grids without
    a decisive band (clear or spot-only textures) report ``none``.
    """
    dark_row = float(metrics["dark_row_fraction"])
    dark_column = float(metrics["dark_column_fraction"])
    if max(dark_row, dark_column) >= 0.5 and abs(dark_row - dark_column) > 1e-9:
        return "horizontal" if dark_row > dark_column else "vertical"
    row_gradient = float(metrics["row_gradients"])
    column_gradient = float(metrics["column_gradients"])
    if max(row_gradient, column_gradient) >= 0.10 and abs(row_gradient - column_gradient) > 1e-9:
        return "horizontal" if row_gradient > column_gradient else "vertical"
    return "none"

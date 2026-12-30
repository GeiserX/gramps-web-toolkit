"""tile_transform: the turn and the mirror an archive declares, applied to the pixels it sent.

Some servers hold a page turned — a register filmed on its side, a plan filmed upside down — and say so in the
descriptor or the info.json: the tile they serve is the page as it lies in the vault, not as a person reads it. Read
without turning it, the crop comes out sideways, and the text in it is not read, or worse is read as another word.
The declared turn and mirror are applied here, once, to the pixels that arrived, and the record of what was done
goes back to the caller so it can travel beside the crop.
"""
from __future__ import annotations

ROTATIONS = (0, 90, 180, 270)
TRUE = ("true", "yes", "y", "1", "si", "sí")
FALSE = ("false", "no", "n", "0", "")


def rotation(value) -> int:
    """A declared turn in degrees, one of a quarter turn's four steps: anything else is a typo, not a small turn."""
    if isinstance(value, bool):
        raise ValueError(f"a declared rotation is a number of degrees, not {value!r}")
    try:
        degrees = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"a declared rotation is a number of degrees, not {value!r}") from None
    if degrees not in ROTATIONS:
        raise ValueError(f"a declared rotation is one of {', '.join(str(step) for step in ROTATIONS)}, not {degrees}")
    return degrees


def flag(value) -> bool:
    """A declared mirror as a yes or a no: a descriptor may write it as a boolean or as a word."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in TRUE:
        return True
    if text in FALSE:
        return False
    raise ValueError(f"a declared mirror is true or false, not {value!r}")


def declared(info: dict | None) -> tuple[int, bool]:
    """(turn, mirror) as an info.json or a descriptor declares them.

    A deep zoom writes `Rotation` and `Mirror` in its descriptor, a IIIF info.json may add `rotation` and `mirror`;
    both spellings are read, and nothing declared means the page arrives upright."""
    info = info or {}
    turn = info.get("rotation", info.get("Rotation", 0))
    mirror = info.get("mirror", info.get("mirrored", info.get("Mirror", False)))
    return rotation(turn), flag(mirror)


def upright(image, turn: int = 0, mirror: bool = False):
    """The page as a reader sees it: the declared mirror flipped back, then the declared clockwise turn undone.

    A declared turn says how far the page was turned clockwise when it was filmed; undoing it turns the pixels the
    other way, which is the direction Pillow's positive angles go."""
    from PIL import Image

    turn, mirror = rotation(turn), flag(mirror)
    if mirror:
        image = image.transpose(Image.FLIP_LEFT_RIGHT)
    if turn:
        image = image.rotate(turn, expand=True)
    return image


def apply(image, info: dict | None) -> tuple[object, dict]:
    """The image upright, and the record of what was done to it — empty when the page arrived upright.

    The record is what makes a crop reproducible: a reader who repeats this work from the same tile has to apply the
    same turn, and a note beside the file says which one it was."""
    turn, mirror = declared(info)
    if not turn and not mirror:
        return image, {}
    return upright(image, turn, mirror), {"rotation": turn, "mirror": mirror}

"""Numbers as the film tools write them: ASCII digits only.

`str.isdigit` is true for characters `int` refuses (a superscript two) and for digits of other scripts, which
`int` accepts but which are never what an image number, a view number or a collection id holds. One helper, so
the check cannot be right in one tool and missing in the next.
"""


def ascii_digits(text: object) -> bool:
    """True when the whole value is one or more ASCII digits, the only thing `int` should be given."""
    if not isinstance(text, str) or not text:
        return False
    return all('0' <= char <= '9' for char in text)

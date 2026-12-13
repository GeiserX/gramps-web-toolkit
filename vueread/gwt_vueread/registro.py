"""Registro: transcription log for parish acts, with doubt discipline.

Rules encoded from the workflow:
- "lo dudoso queda dudoso": an uncertain word keeps its "(?)" and a doubtful act
  keeps its DUDOSO note; nothing is silently resolved.
- "tachados no son dato": crossed-out text is recorded (for the trace) but never
  counts as data.
- every act cites its page (vue half, e.g. "R137") so the crop can be pulled again.

Fields line up with locator.Locator (image=vue, reading, doubts) so an Acta can be
handed to the locator module without translation. Stdlib only.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

KINDS = ("B", "M", "S", "N")  # baptême, mariage, sépulture, nota
DOUBT_MARK = "(?)"


@dataclass
class Acta:
    date: str                      # 'YYYY-MM-DD', or partial 'YYYY-MM' / 'YYYY'
    kind: str                      # one of KINDS
    page: str                      # e.g. "R137" (right page of vue 137)
    summary: str                   # one-line description; "( ?)" stays in
    persons: List[Tuple[str, str, bool]] = field(default_factory=list)  # (role, name, doubt?)
    doubts: List[str] = field(default_factory=list)                     # free doubt notes
    crossed_out: bool = False      # tachado: kept for trace, never data

    def __post_init__(self):
        if not self.page.strip():
            raise ValueError("missing page reference")
        if self.kind not in KINDS:
            raise ValueError("kind must be one of %s" % (KINDS,))

    def has_doubts(self) -> bool:
        return bool(self.doubts) or any(p[2] for p in self.persons) or DOUBT_MARK.replace(" ", "") in self.summary.replace(" ", "")

    def line(self) -> str:
        ppl = "; ".join("%s %s%s" % (r, n, " (?)" if d else "") for r, n, d in self.persons)
        out = "%s | %s | %s | %s" % (self.date, self.kind, self.page, self.summary)
        if ppl:
            out += " | " + ppl
        if self.doubts:
            out += " | DUDAS: " + "; ".join(self.doubts)
        if self.crossed_out:
            out += " | [TACHADO: no es dato]"
        return out

    def locator_kwargs(self, parish: str, book: str, vue: Optional[int] = None) -> dict:
        """Kwargs compatible with locator.Locator (image=vue, doubts, reading)."""
        year = None
        if self.date[:4].isdigit():
            year = int(self.date[:4])
        return {"parish": parish, "book": book, "image": vue,
                "year": year, "reading": "one_image_reading",
                "doubts": list(self.doubts)}


class Registro:
    """Ordered acts of one register (parish + book + ark)."""

    def __init__(self, parish: str, book: str, ark: str = ""):
        self.parish, self.book, self.ark = parish, book, ark
        self.actas: List[Acta] = []

    def add(self, acta: Acta) -> Acta:
        self.actas.append(acta)
        return acta

    def data_records(self) -> List[Acta]:
        """Acts that count as data: crossed-out text never does."""
        return [a for a in self.actas if not a.crossed_out]

    def with_doubts(self) -> List[Acta]:
        return [a for a in self.data_records() if a.has_doubts()]

    def by_kind(self, kind: str) -> List[Acta]:
        return [a for a in self.data_records() if a.kind == kind]

    def render(self) -> str:
        head = "# %s - %s%s" % (self.parish, self.book,
                                " - ark %s" % self.ark if self.ark else "")
        lines = [a.line() for a in self.actas]
        nd = len(self.with_doubts())
        tail = "(%d actas, %d con dudas marcadas)" % (len(self.data_records()), nd)
        return "\n".join([head] + lines + [tail])

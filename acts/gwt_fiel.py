#!/usr/bin/env python3
"""gwt-fiel: check a reading against its OCR window, field by field, offline, standard library only.

Check the words of each --card field against the OCR window, ignoring accents and case.
Declare deductions, such as a date computed from "the day before", with --deducido.
They are printed separately as DEDUCIDO. A match cannot establish who a word refers to.

  gwt-fiel --win window.txt \
      --card "nombre=Josefa Exemple Quarnel" --card "padre=Juan" --card "madre=Nicolasa" \
      --deducido "fecha=2 agosto 1911 (dia del acta; fallecio el dia anterior)"

A field needs a word of more than two characters. Each such word must occur in the window.
Exit 0 when every --card field is supported, 1 when any is not, 2 on unusable input.
Offline: it reads the window file and nothing else, and writes nothing.
"""
import argparse
import re
import sys
from pathlib import Path

try:
    from gwt_folding import upper_spaces as norm
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
    from gwt_folding import upper_spaces as norm


def soportado(valor, ventana):
    v = norm(valor)
    palabras = [p for p in re.findall(r'\w+', v) if len(p) > 2]
    tokens = set(re.findall(r'\w+', ventana))
    return bool(palabras) and all(p in tokens for p in palabras)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gwt-fiel")
    ap.add_argument("--card", action="append", default=[], help="campo=valor the OCR must support")
    ap.add_argument("--deducido", action="append", default=[], help="campo=valor declared as a deduction")
    ap.add_argument("--win", required=True, help="OCR window file the reading came from")
    args = ap.parse_args(argv)
    try:
        with open(args.win, encoding="utf-8") as fh:
            w = norm(fh.read())
    except (OSError, UnicodeError) as e:
        print(f"gwt-fiel: cannot read {args.win}: {e}", file=sys.stderr)
        return 2
    if not args.card and not args.deducido:
        print("gwt-fiel: nothing to check (pass --card or --deducido)", file=sys.stderr)
        return 2
    for par in args.card + args.deducido:
        campo, _, valor = par.partition("=")
        if not campo.strip() or not valor.strip():
            print("gwt-fiel: each field needs a name and value (campo=valor)", file=sys.stderr)
            return 2
    fallos = 0
    for par in args.card:
        campo, _, valor = par.partition("=")
        ok = soportado(valor, w)
        print(f"{'SOPORTADO   ' if ok else 'NO-SOPORTADO'}  {campo} = {valor}")
        fallos += 0 if ok else 1
    for par in args.deducido:
        campo, _, valor = par.partition("=")
        print(f"DEDUCIDO      {campo} = {valor}")
    print(f"\n{len(args.card)} campos contra OCR: {len(args.card) - fallos} soportados, "
          f"{fallos} sin soporte; {len(args.deducido)} deducidos declarados")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())

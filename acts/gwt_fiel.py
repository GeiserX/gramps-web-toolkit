#!/usr/bin/env python3
"""gwt-fiel: check a reading against its OCR window, field by field, offline, standard library only.

A reading of an act (whoever made it) is a claim about a text. gwt-fiel is the gate that keeps the claim
honest before it travels: every field passed with --card must be literally supported by the OCR window the
reading came from, accents and case folded. A field that is a deduction (a date computed from "the day
before", a surname carried from another act) is declared with --deducido and printed as DEDUCIDO, never
mixed into the supported ones. One unsupported field fails the card (exit 1), so a reading with invented
data cannot pass unnoticed.

  gwt-fiel --win window.txt \
      --card "nombre=Josefa Exemple Quarnel" --card "padre=Juan" --card "madre=Nicolasa" \
      --deducido "fecha=2 agosto 1911 (dia del acta; fallecio el dia anterior)"

A field survives when its whole value appears in the window or, reordered, when every word of more than
two letters does. Exit 0 when every --card field is supported, 1 when any is not, 2 on unusable input.
Offline: it reads the window file and nothing else, and writes nothing.
"""
import argparse
import re
import sys
import unicodedata


def norm(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip().upper()


def soportado(valor, ventana):
    v = norm(valor)
    if len(v) > 2 and v in ventana:
        return True
    palabras = [p for p in v.split() if len(p) > 2]
    return bool(palabras) and all(p in ventana for p in palabras)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gwt-fiel")
    ap.add_argument("--card", action="append", default=[], help="campo=valor the OCR must support")
    ap.add_argument("--deducido", action="append", default=[], help="campo=valor declared as a deduction")
    ap.add_argument("--win", required=True, help="OCR window file the reading came from")
    args = ap.parse_args(argv)
    try:
        with open(args.win, encoding="utf-8") as fh:
            w = norm(fh.read())
    except OSError as e:
        print(f"gwt-fiel: cannot read {args.win}: {e}", file=sys.stderr)
        return 2
    if not args.card and not args.deducido:
        print("gwt-fiel: nothing to check (pass --card or --deducido)", file=sys.stderr)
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

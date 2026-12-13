#!/usr/bin/env python3
"""gwt-trios: pull person-parents-spouse trios out of parish burial OCR, offline, standard library only.

A saved full-text search contains hits whose OCR window still has to be read by
hand before gwt-acts check or gwt-fsindex can use it. gwt-trios drafts that step: it reads OCR windows of
Spanish parish burial registers and prints one TSV row per trio it can see, in the index format of
gwt-fsindex (given, surname, father, mother, date_iso, type, place, ref) plus spouse, patron (the pattern
that fired) and en_gramps when a GEDCOM is given to cross against. date_iso is YYYY-MM-DD when the window
holds one day-month-year date, else its year; a parent named by one word gives the child no surname.

  gwt-trios --json-in hits.json [--gedcom tree.ged] [--lugar Villaejemplo]
  gwt-trios --win window1.txt [window2.txt ...] [--ark ARK] [--lugar Villaejemplo]

--json-in reads a list of {"ark", "date", "type", "win"} objects, the shape a trimmed full-text answer
takes. --win reads plain text windows instead; pass --ark to stamp them.

Patterns recognised, over accent- and case-folded text: the act body "...al cadaver de X, hijo/a de F y M,
que falle...", index lines "Parvulo/a N de F y M", "X consorte de Y" and "X viudo/a de Y". Index labels
(Adta, Avto, Numero, D/Da, month names) glued to a name are dropped.

Every row is a lead, never evidence: the image rules over the OCR, and a row says nothing until someone
reads the act. Offline: it reads the given files and nothing else, and writes nothing.
"""
import argparse
import datetime
import json
from pathlib import Path
import re
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
from gwt_core.rules import load_locale

MESES = {word: f"{int(n):02d}" for n, words in load_locale("es")["months"].items() for word in words}

ETIQUETAS_INDICE = {"ADTA", "AVTO", "NUMERO", "D", "DA", "DNA", "DN",
                    *(word.upper() for word in MESES if len(word) > 4)}

NOMBRE = r"[A-Za-záéíóúñÁÉÍÓÚÑü]+"
# A name never starts with a connector: in "X y Maria Sample consorte de ..." the name is Maria Sample.
PALABRAS_1_3 = r"(?!(?:y|e|de|del)\b)" + NOMBRE + r"(?:\s+" + NOMBRE + r"){0,2}"
ANIO = r"(1[5-9]\d\d|20\d\d)"


def norm(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip().upper()


def quita_etiqueta(nombre):
    partes = nombre.split()
    while partes and norm(partes[0]) in ETIQUETAS_INDICE:
        partes.pop(0)
    return " ".join(partes)


def split_nombre(s):
    """'Julia Sample Example' -> ('Julia', 'Sample Example'); the given name is the first word."""
    partes = norm(s).title().split()
    if not partes:
        return "", ""
    return partes[0], " ".join(partes[1:])


def _fila(persona, padre, madre, consorte, patron):
    return {"persona": quita_etiqueta(persona), "padre": padre, "madre": madre,
            "consorte": consorte, "patron": patron}


def trios_de_ventana(win, ark, rango_fecha, lugar):
    out = []
    w = re.sub(r"\s+", " ", unicodedata.normalize("NFC", win))
    for m in re.finditer(r"(?i)cadaver\s+de\s+(.+?),\s*hij[oa]\s+de\s+(.+?)\s+y\s+(.+?),\s*que", norm(w)):
        out.append(_fila(m.group(1).title(), m.group(2).title(), m.group(3).title(), "",
                         "cadaver-hijo-de"))
    for m in re.finditer(r"(?i)p[aá]rvul[oa]\s+(" + NOMBRE + r")\s+de\s+(" + NOMBRE + r"(?:\s+" + NOMBRE + r")?)\s+y\s+(" + NOMBRE + r"(?:\s+" + NOMBRE + r")?)", w):
        given, padre, madre = m.group(1), m.group(2), m.group(3)
        # a one-word parent is a given name with no surname: the child's surnames stay unknown
        apellidos = [p.split()[-1] for p in (padre, madre) if len(p.split()) > 1] if len(padre.split()) > 1 else []
        fila = _fila(" ".join([given] + apellidos), padre, madre, "", "indice-parvulo")
        if not any(norm(fila["persona"]) == norm(o["persona"]) for o in out):
            out.append(fila)
    for m in re.finditer(r"(?i)(" + PALABRAS_1_3 + r")\s+consorte\s+de\s+(" + NOMBRE + r"(?:\s+" + NOMBRE + r")?)", w):
        out.append(_fila(m.group(1), "", "", m.group(2), "consorte"))
    for m in re.finditer(r"(?i)(" + PALABRAS_1_3 + r")\s+viud[oa]\s+de\s+(" + NOMBRE + r"(?:\s+" + NOMBRE + r")?)", w):
        out.append(_fila(m.group(1), "", "", m.group(2) + " (difunto)", "viudedad"))
    fecha = fecha_de(w)
    for f in out:
        f.update({"ark": ark, "fecha": fecha or rango_fecha, "lugar": lugar})
    return out


def fecha_de(w):
    """YYYY-MM-DD or YYYY, the precisions gwt-fsindex reads; a month without a day gives only its year.

    Day, month and year come from one date expression ("2 de marzo de 1720"). When the window holds
    dates of different years, it gives "" rather than mix them; with no date expression, the first year."""
    fechas = set()
    for d, mes, anio in re.findall(r"(?i)(?:\b(\d{1,2})\s+)?de\s+(" + "|".join(MESES) + r")\s+de\s+" + ANIO + r"\b", w):
        try:
            fechas.add(datetime.date(int(anio), int(MESES[mes.lower()]), int(d)).isoformat() if d else anio)
        except ValueError:  # 30 de febrero: keep only the year
            fechas.add(anio)
    if len(fechas) == 1:
        return fechas.pop()
    if fechas:
        anios = {f[:4] for f in fechas}
        return anios.pop() if len(anios) == 1 else ""
    ma = re.search(r"\b" + ANIO + r"\b", w)
    return ma.group(1) if ma else ""


def gedcom_nombres(path):
    nombres = set()
    with open(path, encoding="utf-8-sig") as fh:
        individual = False
        for line in fh:
            if line.startswith("0 "):
                individual = line.strip().endswith(" INDI")
            m = re.match(r"1 NAME (.+)", line.strip())
            if individual and m:
                name = norm(m.group(1).replace("/", " "))
                if name:
                    nombres.add(name)
    if not nombres:
        raise ValueError("GEDCOM has no individual names")
    return nombres


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gwt-trios")
    ap.add_argument("--json-in", help="JSON list of {ark, date, type, win}")
    ap.add_argument("--win", nargs="*", help="plain OCR window files")
    ap.add_argument("--ark", default="", help="ark to stamp on --win windows")
    ap.add_argument("--lugar", default="", help="place written to every row")
    ap.add_argument("--gedcom", help="GEDCOM to cross against (en_gramps column)")
    args = ap.parse_args(argv)
    try:
        return extract(args)
    except (OSError, ValueError) as exc:
        print(f"gwt-trios: {exc}", file=sys.stderr)
        return 2


def extract(args):
    entradas = []
    if args.json_in:
        try:
            with open(args.json_in, encoding="utf-8") as fh:
                datos = json.load(fh)
        except (OSError, ValueError) as exc:
            print(f"gwt-trios: {args.json_in}: {exc}", file=sys.stderr)
            return 2
        if not isinstance(datos, list) or not all(isinstance(e, dict) and isinstance(e.get("win"), str)
                and all(isinstance(e.get(k, ""), str) for k in ("ark", "date")) for e in datos):
            print("gwt-trios: --json-in must be a JSON list of {ark, date, type, win} objects with a text win", file=sys.stderr)
            return 2
        entradas += datos
    for f in args.win or []:
        with open(f, encoding="utf-8") as fh:
            entradas.append({"ark": args.ark, "date": "", "type": "", "win": fh.read()})
    if not entradas:
        print("gwt-trios: nothing to read (pass --json-in or --win)", file=sys.stderr)
        return 2
    en_arbol = gedcom_nombres(args.gedcom) if args.gedcom else set()
    print("given\tsurname\tfather\tmother\tspouse\tdate_iso\ttype\tplace\tref\tpatron\ten_gramps")
    n = 0
    for e in entradas:
        for t in trios_de_ventana(e["win"], e.get("ark", ""), e.get("date", ""), args.lugar):
            g, s = split_nombre(t["persona"])
            marca = "?"
            if en_arbol:
                marca = "EN-GRAMPS" if norm(t["persona"]) in en_arbol else "NUEVO"
            cells = [g, s, t["padre"], t["madre"], t["consorte"], t["fecha"],
                     "burial", t["lugar"], t["ark"], t["patron"], marca]
            print("\t".join(re.sub(r"[\t\r\n]+", " ", value) for value in cells))
            n += 1
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main())

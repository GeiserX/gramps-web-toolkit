#!/usr/bin/env python3
"""gwt-ruta: route an archive or parish request from a user-held table, offline, standard library only.

Which archive or parish a request goes to, whether it may go out now or has to wait, and which
destinations are off-limits is user policy, so it stays outside the repository: gwt-ruta reads a routing
table TSV and applies it. The tool never sends anything; it prints the routing decision and, for a
sendable route, the draft fields to hand to gwt-mailcheck check/render.

  gwt-ruta --tabla routes.tsv --lugar villaejemplo --tipo defuncion --nombre "Fulano Exemple" \
      [--fecha "c. 1890"] [--ref "ark 3:1:XXXX-XXX"]

routes.tsv has a header and the columns:
  lugar   key matched case- and accent-folded (one row per destination)
  dest    who the request goes to (a parish, an archive)
  via     parroquia | archivo | registro | otro
  accion  enviar | acumular | revisar | prohibido
  nota    free text shown with the route
  from    sender identity for the draft (optional, per row)
  cc      copy address for the draft (optional, per row)

accion drives the exit and the output:
  enviar     draft fields printed (From/CC only when the row sets them), exit 0
  acumular   a one-line summary to append to the user's pending list, exit 0
  revisar    the request needs the owner's decision first, exit 0
  prohibido  the destination is blocked by a standing rule, exit 3
An unknown --lugar exits 2: research the destination before writing anything.
Offline: it reads the table and nothing else, and writes nothing.
"""
import argparse
import csv
import sys
from pathlib import Path

try:
    from gwt_folding import upper_spaces as norm
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
    from gwt_folding import upper_spaces as norm


def carga_tabla(path):
    rutas = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t", strict=True)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or not {"lugar", "accion", "dest"} <= set(fields):
            raise ValueError("expected unique columns including lugar, accion and dest")
        for row in reader:
            key = norm(row["lugar"])
            if not key or key in rutas:
                raise ValueError(f"line {reader.line_num}: empty or duplicate lugar")
            if None in row or not norm(row["dest"]):
                raise ValueError(f"line {reader.line_num}: invalid row or empty dest")
            rutas[key] = row
    return rutas


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gwt-ruta")
    ap.add_argument("--tabla", required=True, help="routing table TSV (stays outside the repository)")
    ap.add_argument("--lugar", required=True)
    ap.add_argument("--tipo", default="defuncion")
    ap.add_argument("--nombre", required=True)
    ap.add_argument("--fecha", default="")
    ap.add_argument("--ref", default="", help="ark / film / acta number")
    args = ap.parse_args(argv)
    try:
        rutas = carga_tabla(args.tabla)
    except (OSError, ValueError, csv.Error) as e:
        print(f"gwt-ruta: cannot read {args.tabla}: {e}", file=sys.stderr)
        return 2
    ruta = rutas.get(norm(args.lugar))
    if not ruta:
        print(f"SIN-RUTA: '{args.lugar}' no esta en la tabla; hay que investigar el destino antes de escribir")
        return 2
    dest, via = ruta.get("dest", ""), ruta.get("via", "")
    accion, nota = norm(ruta.get("accion", "")).lower(), ruta.get("nota", "")
    print(f"RUTA: {args.lugar} -> {dest} ({via})")
    if nota:
        print(f"NOTA: {nota}")
    if accion == "prohibido":
        print("BLOQUEADO: una regla permanente del usuario prohíbe escribir a este destino")
        return 3
    if accion == "acumular":
        print(f"ACUMULAR (no enviar): {args.nombre} | {args.tipo} | {args.fecha} | {args.ref}")
        return 0
    if accion == "revisar":
        print("REVISAR: el usuario decide antes de redactar (conlleva coste u otra condicion)")
        return 0
    if accion != "enviar":
        print(f"gwt-ruta: accion desconocida '{ruta.get('accion', '')}' en la tabla", file=sys.stderr)
        return 2
    print("\nBorrador listo para gwt-mailcheck check + render:")
    if ruta.get("from"):
        print(f"  From: {ruta['from']}")
    if ruta.get("cc"):
        print(f"  CC:   {ruta['cc']}")
    print(f"  Para: {dest}")
    print(f"  Asunto: Solicitud de partida de {args.tipo} - {args.nombre} ({args.fecha})")
    print(f"  Datos: nombre={args.nombre} tipo={args.tipo} fecha={args.fecha} ref={args.ref}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

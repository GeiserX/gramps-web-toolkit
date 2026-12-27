---
title: "Decide which archive gets a record request: gwt-ruta"
description: "Look up a place in your own routing table and see whether to send the request now, hold it, ask first or never send it. It sends nothing itself."
---

# gwt-ruta: route an archive or parish request from a user-held table

Which archive or parish a request goes to, whether it may go out now or has to wait, and which destinations are off-limits is user policy, so it stays outside the repository: gwt-ruta reads a routing table TSV and applies it. The tool never sends anything; it prints the routing decision and, for a sendable route, the draft fields to hand to `gwt-mailcheck check`/`render`.

```bash
gwt-ruta --tabla routes.tsv --lugar villaejemplo --tipo defuncion --nombre "Fulano Exemple" \
    [--fecha "c. 1890"] [--ref "ark 3:1:XXXX-XXX"]
```

`routes.tsv` has a header and the columns `lugar`, `dest`, `via`, `accion`, `nota`, `from`, `cc`. Each place must have a unique key after case and accent folding. An empty destination or duplicate key exits 2 before drafting. `accion` drives the output and the exit:

- `enviar` prints the draft fields (From/CC only when the row sets them), exit 0.
- `acumular` prints a one-line summary to append to the user's pending list (a destination waiting on an earlier answer gets no new mail), exit 0.
- `revisar` marks the request as the owner's decision first (a cost or another condition), exit 0.
- `prohibido` blocks the destination under a standing rule, exit 3.

An unknown `--lugar` exits 2: research the destination before writing anything. A row with an `accion` outside the four also exits 2, so a typo in the table cannot turn into a sendable draft.

```
RUTA: villaejemplo -> Parroquia del Ejemplo (parroquia)
NOTA: verificar el destinatario

Borrador listo para gwt-mailcheck check + render:
  From: remitente@example.com
  CC:   copia@example.com
  Para: Parroquia del Ejemplo
  Asunto: Solicitud de partida de defuncion - Fulano Exemple (c. 1890)
  Datos: nombre=Fulano Exemple tipo=defuncion fecha=c. 1890 ref=ark 3:1:XXXX-XXX
```

Keep the table outside the repository, next to the mail templates `gwt-mailcheck render` fills. Offline: it reads the table and nothing else, and writes nothing.

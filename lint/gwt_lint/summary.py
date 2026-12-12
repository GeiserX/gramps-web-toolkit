"""--summary: what a change list does, in a few plain lines, before anyone applies it."""
from __future__ import annotations

# noun: (English singular, English plural, Spanish singular, Spanish plural)
NOUNS = {
    "person": ("person", "people", "persona", "personas"),
    "family": ("family", "families", "familia", "familias"),
    "event": ("event", "events", "evento", "eventos"),
    "place": ("place", "places", "lugar", "lugares"),
    "source": ("source", "sources", "fuente", "fuentes"),
    "citation": ("citation", "citations", "cita", "citas"),
    "note": ("note", "notes", "nota", "notas"),
    "media": ("media item", "media items", "imagen", "imágenes"),
    "repository": ("repository", "repositories", "archivo", "archivos"),
    "transcription": ("transcription", "transcriptions", "transcripción", "transcripciones"),
    "spouse": ("spouse", "spouses", "cónyuge", "cónyuges"),
    "child": ("child", "children", "hijo", "hijos"),
    "object": ("object", "objects", "objeto", "objetos"),
    "tag": ("tag", "tags", "etiqueta", "etiquetas"),
    "association": ("association", "associations", "asociación", "asociaciones"),
    "alternate_name": ("alternate name", "alternate names", "nombre alternativo", "nombres alternativos"),
}
WORDS = {
    "en": {"add": "Adds", "update": "Changes", "merge": "Merges", "link": "Links", "remove": "Removes",
           "other": "Other", "none": "Nothing to do.", "total": "{n} ops.", "merged": "{a} into {b}",
           "warn": "Check the removals and merges before applying: they are the hard ones to undo.",
           "pairs": "Merged", "gone": "Removed", "of": "of"},
    "es": {"add": "Añade", "update": "Cambia", "merge": "Une", "link": "Enlaza", "remove": "Quita",
           "other": "Otros", "none": "No hay nada que hacer.", "total": "{n} operaciones.", "merged": "{a} dentro de {b}",
           "warn": "Revisa las uniones y lo que se quita antes de aplicar: es lo difícil de deshacer.",
           "pairs": "Uniones", "gone": "Se quita", "of": "de"},
}


def _kind(op):
    name = op.get("op", "")
    if name.startswith("add_"):
        return "add", name[4:]
    if name.startswith("update_"):
        return "update", name[7:]
    if name.startswith("merge_"):
        return "merge", name[6:]
    if name == "attach_existing":  # the noun is what it attaches: {"note": "N1"} links a note
        obj = op.get("object")
        return "link", next(iter(obj)) if isinstance(obj, dict) and len(obj) == 1 else "object"
    if name in ("link_event", "link_child", "link_repository"):
        return "link", name.split("_", 1)[1] if "_" in name else name
    if name.startswith(("unlink_", "remove_", "delete_")) or name in ("delete", "detach"):
        return "remove", name.split("_", 1)[1] if "_" in name else "object"
    return "other", name


def _phrase(noun, n, lang):
    forms = NOUNS.get(noun)
    if not forms:
        return f"{n} {noun.replace('_', ' ')}"
    i = 0 if lang == "en" else 2
    return f"{n} {forms[i + (n != 1)]}"


def summarize(ops, lang="en"):
    """Lines of plain text for the ops of a change list. Reads only the list."""
    w = WORDS[lang]
    groups, order, merges, removals = {}, [], [], []
    for op in ops:
        kind, noun = _kind(op)
        if (kind, noun) not in groups:
            groups[(kind, noun)] = 0
            order.append((kind, noun))
        groups[(kind, noun)] += 1
        if kind == "merge":
            merges.append(w["merged"].format(a=op.get("loser", "?"), b=op.get("winner", "?")))
        if kind == "remove":
            refs = [str(op[k]) for k in ("object", "target", "id", "place", "child", "spouse", "family",
                                         "event", "from", "repository", "source") if op.get(k)]
            removals.append(" ".join([op["op"], *refs]))
    if not ops:
        return [w["none"]]
    by_kind = {}
    for key in order:
        by_kind.setdefault(key[0], []).append(_phrase(key[1], groups[key], lang))
    lines = []
    for kind in ("add", "update", "link", "merge", "remove", "other"):
        if kind in by_kind:
            lines.append(f"{w[kind]}: {', '.join(by_kind[kind])}.")
    if merges:
        lines.append(f"{w['pairs']}: {'; '.join(merges[:10])}" + (" ..." if len(merges) > 10 else "") + ".")
    if removals:
        lines.append(f"{w['gone']}: {'; '.join(removals[:10])}" + (" ..." if len(removals) > 10 else "") + ".")
    lines.append(w["total"].format(n=len(ops)))
    if merges or removals:
        lines.append(w["warn"])
    return lines

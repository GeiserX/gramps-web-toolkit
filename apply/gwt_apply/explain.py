"""Explain a change list in plain words, offline.

`gwt-apply lista.json --explain` reads only the list (no server, no snapshot) and
prints what applying it would do: a one-line summary with the counts by kind of
change, then one numbered line per op, then a warning when the list deletes or
merges something that already exists. Spanish by default, `--lang en` for
English. It writes nothing and never touches the tree.

References to objects the list itself creates (`key:<key>`) are narrated with the
name of the op that creates them, so the reader sees "Ana Example", not "p-ana".
"""

GROUPS = (  # (summary word es, en, op prefixes), in matching order
    ("fusiona", "merges", ("merge_",)),
    ("borra", "deletes", ("delete",)),
    ("desvincula", "unlinks", ("unlink_", "detach", "fix_ref", "remove_")),
    ("vincula", "links", ("link_", "attach_")),
    ("cambia", "changes", ("update_", "set_", "move_", "reorder_", "repair_", "dedupe_")),
    ("crea", "creates", ("add_",)),
)
DELICATE = ("merge_", "delete")

WORDS = {
    "es": {"person": "la persona", "family": "la familia", "event": "el evento",
           "citation": "la cita", "source": "la fuente", "media": "el archivo",
           "place": "el lugar", "repository": "el repositorio", "note": "la nota",
           "child_ref": "el vínculo de hijo", "association": "la asociación",
           "header": "La lista tiene {} cambios: {}",
           "delicate": "OJO: toca lo que ya existe: {}",
           "children": "con {} hijos", "one_child": "con 1 hijo",
           "reason": " (razón: {})", "woman": " (mujer)", "man": " (hombre)",
           "page": "página", "of_family": "de la familia", "unlinked": "sin vincular",
           "stays": "se queda {}", "deletes_n": ("{} borrado", "{} borrados"), "merges_n": ("{} fusión", "{} fusiones")},
    "en": {"person": "person", "family": "family", "event": "event",
           "citation": "citation", "source": "source", "media": "media object",
           "place": "place", "repository": "repository", "note": "note",
           "child_ref": "child link", "association": "association",
           "header": "The list has {} changes: {}",
           "delicate": "CAREFUL, it touches what already exists: {}",
           "children": "with {} children", "one_child": "with 1 child",
           "reason": " (reason: {})", "woman": " (female)", "man": " (male)",
           "page": "page", "of_family": "of family", "unlinked": "not linked",
           "stays": "{} stays", "deletes_n": ("{} delete", "{} deletes"), "merges_n": ("{} merge", "{} merges")},
}

EVENT_ES = {"Birth": "nacimiento", "Death": "defunción", "Marriage": "matrimonio",
            "Baptism": "bautismo", "Burial": "entierro", "Census": "censo",
            "Residence": "residencia", "Occupation": "oficio"}
GENDER = {"F": "woman", "M": "man"}
SHORT = 70


def _fields(op):
    return ", ".join(sorted((op.get("set") or {}).keys())) or "?"


class Ctx:
    def __init__(self, labels, lang):
        self.labels = labels
        self.lang = lang
        self.w = WORDS[lang]

    def ref(self, ref):
        if isinstance(ref, str) and ref.startswith("key:"):
            return self.labels.get(ref[4:], ref[4:])
        return str(ref)

    def tgt(self, spec):
        """An attach/target value: one dict or a list of them, {"person": ref}."""
        if isinstance(spec, list):
            return ", ".join(self.tgt(one) for one in spec)
        kind, ref = next(iter(spec.items()))
        if kind == "child_ref":
            return (f"{self.w['child_ref']} {self.ref(ref['child'])} "
                    f"{self.w['of_family']} {self.ref(ref['family'])}")
        if kind == "association":
            return f"{self.w['association']} {self.ref(ref['person'])} - {self.ref(ref['target'])}"
        return f"{self.w[kind]} {self.ref(ref)}"

    def event(self, op):
        kind = op.get("type") or "?"
        return EVENT_ES.get(kind, kind) if self.lang == "es" else kind


def _name(op):
    return " ".join(p for p in (op.get("first_name") or "", op.get("surname") or "") if p).strip()


def _alt_name(op):
    parts = op.get("surnames") or []
    if isinstance(parts, str):
        parts = [parts]
    return " ".join([op.get("first_name") or ""] + [p.get("surname", "") if isinstance(p, dict) else str(p)
                                                     for p in parts]).strip()


def _label_named(op, labels):
    kind = op.get("op")
    if kind == "add_person":
        labels[op.get("key")] = _name(op) or op.get("key")
    elif kind == "add_place":
        labels[op.get("key")] = op.get("name") or op.get("key")
    elif kind == "add_source":
        labels[op.get("key")] = op.get("title") or op.get("key")


def _label_linked(op, labels, lang):
    kind = op.get("op")
    if kind == "add_family":
        joiner = " y " if lang == "es" else " and "
        refs = [(op.get(p) or "") for p in ("father", "mother") if op.get(p)]
        refs = [r[4:] if r.startswith("key:") else r for r in refs]  # a raw Gramps ID is used as it is
        parents = joiner.join(labels.get(r, r) for r in refs)
        labels[op.get("key")] = parents or op.get("key")
    elif kind == "add_event":
        when = f" {op['date']}" if op.get("date") else ""
        word = EVENT_ES.get(op.get('type'), op.get('type')) if lang == "es" else op.get("type")
        labels[op.get("key")] = f"{word}{when}"


def _labels(ops, lang="es"):
    """key -> readable name, for the objects the list itself creates. Two passes:
    people, places and sources first, then families and events, which name them."""
    labels = {}
    for op in ops:
        _label_named(op, labels)
    for op in ops:
        _label_linked(op, labels, lang)
    return labels


def _short(text):
    text = " ".join(str(text).split())
    return text if len(text) <= SHORT else text[:SHORT] + "..."


def _reason(op, c):
    return c.w["reason"].format(_short(op["reason"])) if op.get("reason") else ""


def _merge(kind):
    def show(op, c):
        return (f"{'Fusiona' if c.lang == 'es' else 'Merges'} {c.w[kind]} {c.ref(op['loser'])} "
                f"{'en' if c.lang == 'es' else 'into'} {c.ref(op['winner'])} "
                f"({c.w['stays'].format(c.ref(op['winner']))}){_reason(op, c)}")
    return show


def _update(kind):
    def show(op, c):
        return (f"{'Cambia' if c.lang == 'es' else 'Changes'} {c.w[kind]} "
                f"{c.ref(op[kind])}: {_fields(op)}")
    return show


def _add_person(op, c):
    gender = c.w.get(GENDER.get(op.get("gender"), ""), "")
    return f"{'Crea a' if c.lang == 'es' else 'Creates'} {_name(op)}{gender}"


def _add_event(op, c):
    when = ", ".join(p for p in (op.get("date") or "", op.get("place") and c.ref(op["place"])) if p)
    when = f" ({when})" if when else ""
    if op.get("person"):
        who = f" {'a' if c.lang == 'es' else 'to'} {c.w['person']} {c.ref(op['person'])}"
    elif op.get("family"):
        who = f" {'a' if c.lang == 'es' else 'to'} {c.w['family']} {c.ref(op['family'])}"
    else:
        who = f" ({c.w['unlinked']})"
    return f"{'Añade un evento' if c.lang == 'es' else 'Adds an event'} {c.event(op)}{when}{who}"


def _add_family(op, c):
    parents = (" y " if c.lang == "es" else " and ").join(c.ref(op[p]) for p in ("father", "mother") if op.get(p)) or "?"
    n = len(op.get("children") or [])
    kids = " " + (c.w["one_child"] if n == 1 else c.w["children"].format(n)) if n else ""
    return (f"{'Crea la familia de' if c.lang == 'es' else 'Creates the family of'} "
            f"{parents}{kids}")


def _add_citation(op, c):
    on = 'en' if c.lang == 'es' else 'on'
    return (f"{'Cita' if c.lang == 'es' else 'Cites'} {c.w['source']} {c.ref(op['source'])}, "
            f"{c.w['page']} \"{_short(op.get('page') or '')}\", {on} {c.tgt(op['attach'])}")


def _add_note(op, c):
    kind = f" ({op['type']})" if op.get("type") else ""
    return (f"{'Añade una nota' if c.lang == 'es' else 'Adds a note'}{kind} "
            f"{'a' if c.lang == 'es' else 'to'} {c.tgt(op['attach'])}: \"{_short(op.get('text') or '')}\"")


def _link_child(op, c):
    probable = " (probable)" if op.get("probable") else ""
    return (f"{'Vincula a' if c.lang == 'es' else 'Links'} {c.ref(op['child'])} "
            f"{'como hijo/a' if c.lang == 'es' else 'as a child'} {c.w['of_family']} "
            f"{c.ref(op['family'])}{probable}")


def _media(op, c):
    what = op.get("desc") or op.get("path") or op.get("file") or "?"
    return (f"{'Adjunta el archivo' if c.lang == 'es' else 'Attaches the file'} "
            f"{_short(what)} {'a' if c.lang == 'es' else 'to'} {c.tgt(op['attach'])}")


DESCRIBERS = {
    "add_person": _add_person,
    "add_event": _add_event,
    "add_family": _add_family,
    "add_citation": _add_citation,
    "add_note": _add_note,
    "add_media": _media,
    "link_child": _link_child,
    "add_place": lambda op, c: f"{'Crea el lugar' if c.lang == 'es' else 'Creates the place'} {op.get('name')} ({op.get('type')})",
    "add_source": lambda op, c: f"{'Crea la fuente' if c.lang == 'es' else 'Creates the source'} \"{_short(op.get('title'))}\"",
    "add_repository": lambda op, c: f"{'Crea el repositorio' if c.lang == 'es' else 'Creates the repository'} {op.get('name')} ({op.get('type')})",
    "add_transcription": lambda op, c: f"{'Añade la transcripción del acta a' if c.lang == 'es' else 'Adds the act transcription to'} {c.tgt(op['attach'])}",
    "attach_existing": lambda op, c: f"{'Adjunta' if c.lang == 'es' else 'Attaches'} {c.tgt(op['object'])} {'ya existente a' if c.lang == 'es' else '(existing) to'} {c.tgt(op['attach'])}",
    "add_association": lambda op, c: f"{'Relaciona a' if c.lang == 'es' else 'Relates'} {c.ref(op['person'])} {'con' if c.lang == 'es' else 'with'} {c.ref(op['target'])} ({op.get('relation')})",
    "add_alternate_name": lambda op, c: f"{'Añade el nombre alternativo' if c.lang == 'es' else 'Adds the alternate name'} {_alt_name(op)} {'a' if c.lang == 'es' else 'to'} {c.tgt(op['target'])}",
    "add_tag": lambda op, c: f"{'Pone la etiqueta' if c.lang == 'es' else 'Puts the tag'} {op.get('name')} {'a' if c.lang == 'es' else 'on'} {c.tgt(op['target'])}",
    "update_person": _update("person"),
    "update_event": _update("event"),
    "update_place": _update("place"),
    "update_note": _update("note"),
    "update_citation": _update("citation"),
    "update_source": _update("source"),
    "update_family": _update("family"),
    "update_media": _update("media"),
    "update_repository": _update("repository"),
    "update_child_ref": lambda op, c: f"{'Cambia' if c.lang == 'es' else 'Changes'} {c.w['child_ref']} {c.ref(op['child'])} {c.w['of_family']} {c.ref(op['family'])}: {_fields(op)}",
    "set_attribute": lambda op, c: f"{'Pone el atributo' if c.lang == 'es' else 'Sets the attribute'} {op.get('type')}={_short(op.get('value'))} {'a' if c.lang == 'es' else 'on'} {c.tgt(op['target'])}",
    "set_external_id": lambda op, c: f"{'Anota el id' if c.lang == 'es' else 'Records the'} {op.get('system')} {op.get('id')} {'de' if c.lang == 'es' else 'id of'} {c.tgt(op['target'])}",
    "move_event": lambda op, c: f"{'Mueve' if c.lang == 'es' else 'Moves'} {c.w['event']} {c.ref(op['event'])} {'de' if c.lang == 'es' else 'from'} {c.tgt(op['from'])} {'a' if c.lang == 'es' else 'to'} {c.tgt(op['to'])}",
    "unlink_event": lambda op, c: f"{'Desvincula' if c.lang == 'es' else 'Unlinks'} {c.w['event']} {c.ref(op['event'])} {'de' if c.lang == 'es' else 'from'} {c.tgt(op['from'])}",
    "reorder_refs": lambda op, c: f"{'Reordena' if c.lang == 'es' else 'Reorders'} {c.ref(op['ref'])} {'a la posición' if c.lang == 'es' else 'to position'} {op.get('position')} {'en' if c.lang == 'es' else 'in'} {op.get('list')} {'de' if c.lang == 'es' else 'of'} {c.tgt(op['target'])}",
    "dedupe_list": lambda op, c: f"{'Quita duplicados de' if c.lang == 'es' else 'Deduplicates'} {op.get('list')} {'de' if c.lang == 'es' else 'of'} {c.tgt(op['target'])}",
    "repair_child_backlink": lambda op, c: f"{'Repara' if c.lang == 'es' else 'Repairs'} {c.w['child_ref']} {c.ref(op['child'])} {c.w['of_family']} {c.ref(op['family'])}",
    "estimated_date": lambda op, c: f"{'Estima' if c.lang == 'es' else 'Estimates'} {op['vital']} {'de' if c.lang == 'es' else 'of'} {c.ref(op['person'])}: {op['way']} {op['year']} ({op['rule']})",
    "fix_ref": lambda op, c: f"{'Quita la referencia colgante' if c.lang == 'es' else 'Drops the dangling reference'} {op['handle']} {'de' if c.lang == 'es' else 'from'} {c.tgt(op['target'])}",
    "set_vital_pointer": lambda op, c: f"{'Apunta' if c.lang == 'es' else 'Points'} {op['vital']} {'de' if c.lang == 'es' else 'of'} {c.tgt(op['person'])} {'a' if c.lang == 'es' else 'at'} {c.tgt(op['event'])}",
    "detach": lambda op, c: f"{'Desvincula' if c.lang == 'es' else 'Detaches'} {c.tgt(op['object'])} {'de' if c.lang == 'es' else 'from'} {c.tgt(op['target'])}",
    "unlink_child": lambda op, c: f"{'Quita a' if c.lang == 'es' else 'Unlinks'} {c.ref(op['child'])} {c.w['of_family']} {c.ref(op['family'])}{_reason(op, c)}",
    "unlink_spouse": lambda op, c: f"{'Quita a' if c.lang == 'es' else 'Unlinks'} {c.ref(op['spouse'])} {c.w['of_family']} {c.ref(op['family'])}{_reason(op, c)}",
    "unlink_repository": lambda op, c: f"{'Desvincula' if c.lang == 'es' else 'Unlinks'} {c.w['source']} {c.ref(op['source'])} {'de' if c.lang == 'es' else 'from'} {c.w['repository']} {c.ref(op['repository'])}",
    "remove_tag": lambda op, c: f"{'Quita la etiqueta' if c.lang == 'es' else 'Removes the tag'} {op.get('name')} {'de' if c.lang == 'es' else 'from'} {c.tgt(op['target'])}",
    "remove_alternate_name": lambda op, c: f"{'Quita el nombre alternativo' if c.lang == 'es' else 'Removes the alternate name'} {_alt_name(op)} {'de' if c.lang == 'es' else 'from'} {c.tgt(op['target'])}",
    "link_event": lambda op, c: f"{'Vincula' if c.lang == 'es' else 'Links'} {c.w['event']} {c.ref(op['event'])} {'a' if c.lang == 'es' else 'to'} {c.w['person']} {c.ref(op['person'])} ({op.get('role')})",
    "adopt_event": lambda op, c: f"{'Adopta' if c.lang == 'es' else 'Adopts'} {c.w['event']} {c.ref(op['event'])} {'en' if c.lang == 'es' else 'into'} {c.w['person' if op.get('person') else 'family']} {c.ref(op.get('person') or op.get('family'))}",
    "link_repository": lambda op, c: f"{'Vincula' if c.lang == 'es' else 'Links'} {c.w['source']} {c.ref(op['source'])} {'a' if c.lang == 'es' else 'to'} {c.w['repository']} {c.ref(op['repository'])}",
    "merge_person": _merge("person"),
    "merge_family": _merge("family"),
    "merge_event": _merge("event"),
    "merge_place": _merge("place"),
    "merge_source": _merge("source"),
    "merge_citation": _merge("citation"),
    "merge_repository": _merge("repository"),
    "delete_tag": lambda op, c: f"{'Borra la etiqueta' if c.lang == 'es' else 'Deletes the tag'} {op.get('name')}",
    "delete": lambda op, c: f"{'Borra' if c.lang == 'es' else 'Deletes'} {c.tgt(op['object'])}",
    "delete_place": lambda op, c: f"{'Borra' if c.lang == 'es' else 'Deletes'} {c.w['place']} {c.ref(op['place'])}{_reason(op, c)}",
}


def _counts(ops, lang):
    counts = {es: 0 for es, _, _ in GROUPS}
    for op in ops:
        for es, _, prefixes in GROUPS:
            if op["op"].startswith(tuple(prefixes)):
                counts[es] += 1
                break
    pos = 0 if lang == "es" else 1
    return ", ".join(f"{g[pos]} {counts[g[0]]}" for g in GROUPS if counts[g[0]])


def _delicate_line(ops, c):
    delicate = [op for op in ops if op["op"].startswith(DELICATE)]
    if not delicate:
        return None
    merges = sum(op["op"].startswith("merge_") for op in delicate)
    deletes = len(delicate) - merges
    both = ", ".join((p[0] if n == 1 else p[1]).format(n)
                     for p, n in ((c.w["deletes_n"], deletes), (c.w["merges_n"], merges)) if n)
    return c.w["delicate"].format(both)


def run(ops, lang="es"):
    c = Ctx(_labels(ops, lang), lang)
    lines = [c.w["header"].format(len(ops), _counts(ops, lang))]
    for i, op in enumerate(ops, 1):
        describe = DESCRIBERS.get(op["op"])
        line = describe(op, c) if describe else f"{op['op']} {op.get('key')}"
        lines.append(f"{i}. {line}")
    warning = _delicate_line(ops, c)
    if warning:
        lines.append(warning)
    print("\n".join(lines))
    return 0

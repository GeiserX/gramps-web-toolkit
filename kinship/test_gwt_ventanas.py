"""gwt-ventanas on an invented tree.
ROOT (living) <- I10 (father, Death 1901 "Delmor Quarvan, 66, tejedor") and I11 (mother).
I10 <- I12 (father, no birth date) and I14. I12 <- I20 (contradictory mentions) and I21.
I11 <- I40 (living) and I41. I22 is another child of I20: his birth act ages I20.
I50 is a dead child of I10 and I11: his birth act ages I11 (the living root's act does not)."""
import contextlib, io, json, os, tempfile, unittest
from unittest import mock
import gwt_ventanas as V


def ev(handle, kind, year, desc=None):
    out = {'handle': handle, 'type': kind, 'date': {'year': year, 'dateval': [1, 1, year, False]}}
    if desc:
        out['description'] = desc
    return out


def person(n, refs, first, surname, parents=(), families=()):
    return {'gramps_id': n, 'handle': f'h{n}', 'event_ref_list': [{'ref': r} for r in refs],
            'parent_family_list': list(parents), 'family_list': list(families),
            'primary_name': {'first_name': first, 'surname_list': [{'surname': surname}]}}


def fam(handle, father, mother, kids):
    return {'handle': handle, 'father_handle': f'h{father}' if father else None,
            'mother_handle': f'h{mother}' if mother else None,
            'child_ref_list': [{'ref': f'h{k}'} for k in kids], 'event_ref_list': []}


def dump():
    people = [
        person('ROOT', ['b-root', 'x-root'], 'Rosa', 'Quarvan', parents=['fr']),
        person('I10', ['b10', 'd10'], 'Delmor', 'Quarvan', parents=['f10'], families=['fr']),
        person('I11', ['b11', 'd11'], 'Vexa', 'Nerid', parents=['f40'], families=['fr']),
        person('I12', ['d12'], 'Harlo', 'Quarvan', parents=['f20'], families=['f10']),
        person('I14', ['d14'], 'Maria', 'Brenta', families=['f10']),
        person('I20', ['d20'], 'Zorvel', 'Quarvan', families=['f20']),
        person('I21', ['d21'], 'Elena', 'Harlo', families=['f20']),
        person('I22', ['b22'], 'Jorge', 'Quarvan', parents=['f20']),
        person('I40', ['b40'], 'Miguel', 'Harlo', families=['f40']),
        person('I41', ['d41'], 'Rosa', 'Vexa', families=['f40']),
        person('I50', ['b50', 'd50', 'x50'], 'Tomas', 'Quarvan', parents=['fr']),
    ]
    events = [
        ev('b-root', 'Birth', 1990, 'hijo de Quarvan Delmor y Vexa Nerid, 25 anos'),
        ev('x-root', 'Census', 1991, 'hijo de Vexa Nerid, 99 anos'),
        ev('b10', 'Birth', 1835, 'hijo de Harlo Quarvan 41 ans'),
        ev('d10', 'Death', 1901, 'Delmor Quarvan, 66, tejedor'),
        ev('b11', 'Birth', 1965, 'hija de Miguel Harlo 40 anos'),
        ev('d11', 'Death', 2020),
        ev('d12', 'Death', 1860),
        ev('d14', 'Death', 1870),
        ev('d20', 'Death', 1800, 'Zorvel Quarvan, 30, tejedor'),
        ev('d21', 'Death', 1805),
        ev('b22', 'Birth', 1794, 'hijo de Zorvel Quarvan, 50 ans'),
        ev('b40', 'Birth', 1930),
        ev('d41', 'Death', 1999),
        ev('b50', 'Birth', 1985, 'hijo de Vexa Nerid, 20 anos'),
        ev('x50', 'Census', 1986, 'hijo de Vexa Nerid, 99 anos'),
        ev('d50', 'Death', 2010),
    ]
    families = [fam('fr', 'I10', 'I11', ['ROOT', 'I50']), fam('f10', 'I12', 'I14', ['I10']),
                fam('f20', 'I20', 'I21', ['I12', 'I22']), fam('f40', 'I40', 'I41', ['I11'])]
    return {'objects': {'people': people, 'families': families, 'events': events, 'places': []}}


# Death acts of I10 (Delmor Quarvan, dead in 1901): the ages that are his (want), the ages main read before #315 (main)
# and the ages read now (now). 70 is his own age (window 1830-1831); any other number belongs to a witness, godparent,
# declarant or relative, and so does a 70 that "want" leaves out. "now" is always a subset of "main": the party rule
# only removes ages. A row where they differ ends with its label: 'fix', it drops an age that is not his, or 'limit',
# a listed shape where it drops his own (docs/ventanas.md).
CORPUS = (
    # the deceased's own age in common phrasings
    ('Delmor Quarvan, labrador, edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, natural de Teruel, edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, viudo de María Ruiz, de edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, casado con María Ruiz, edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, hijo de Juan Quarvan y de María Ruiz, edad 70 años', [70], [70], [70]),
    ('falleció ayer en esta villa Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('En esta parroquia se dio sepultura a Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Acte de décès de Delmor Quarvan, âgé de 70 ans', [70], [70], [70]),
    ('Le maire déclare que Delmor Quarvan, âgé de 70 ans, est décédé', [70], [70], [70]),
    ('Sont comparus Jean Valnor et Pierre Torma, témoins, lesquels ont déclaré que Delmor Quarvan, âgé de 70 ans, est décédé', [70], [70], [70]),
    ('Le 3 mars est décédé Delmor Quarvan, âgé de 70 ans', [70], [70], [70]),
    ("L'officier de l'état civil constate le décès de Delmor Quarvan, âgé de 70 ans", [70], [70], [70]),
    ("Le 3 mars, devant nous officier de l'état civil, Delmor Quarvan, âgé de 70 ans, est décédé", [70], [70], [70]),
    ('Certifico y declaro que Delmor Quarvan, edad 70 años, falleció', [70], [70], [70]),
    ('Delmor Quarvan, officier en retraite, âgé de 70 ans, est décédé', [70], [70], [70]),
    ('Testigos Juan y Pedro. Delmor Quarvan, de 70 años', [70], [], []),
    ('Juan Ruiz, testigo, labrador, Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, notario, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, cura de esta parroquia, edad 70 años', [70], [70], [70]),
    ('Décédé Delmor Quarvan, juge, âgé de 70 ans', [70], [70], [70]),
    ('Testigo Juan Gil. Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('testigo Juan Ruiz, en el hospital falleció Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('compareció Juan Ruiz y reconoció el cadáver de Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Ante el testigo Juan Ruiz se dio sepultura a Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('comparecio Tomas Brenta, testigo, edad 40 anos, fallecio Delmor Quarvan, de edad de 70 anos', [70], [40, 70], [40, 70]),
    ('delmor quarvan, labrador, edad 70 anos', [70], [70], [70]),
    # an age that belongs to someone else in the act
    ('murió Delmor Quarvan, ante el juez Juan Ruiz, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, ante el juez Juan Ruiz, labrador, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, ante el cura Juan Ruiz, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, ante el cura Juan Ruiz, labrador, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, albacea Juan Ruiz, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, albacea Juan Ruiz, labrador, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, su hijo Juan Quarvan, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, su hijo Juan Quarvan, labrador, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, presentes Juan Ruiz y Pedro Gil, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, presentes Juan Ruiz y Pedro Gil, labradores, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, asistentes Juan Ruiz y Pedro Gil, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, asistentes Juan Ruiz y Pedro Gil, labradores, edad 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, testigo Juan Ruiz, hijo del difunto, edad 40 años', [], [40], [40]),
    ('fallecio Delmor Quarvan, testigo Tomas Brenta, hijo del ya difunto Delmor Quarvan de edad 40 anos', [], [], []),
    ('fallecio Delmor Quarvan, Juan Delmor Quarvan 40 anos', [], [], []),
    ('murió Delmor Quarvan, testigo D. Juan Ruiz, labrador, edad 40 años', [], [40], [], 'fix'),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, amortajador, edad 40 años', [], [40], [], 'fix'),  # the witness's trade, not «amortajado»
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, amortajado, edad 70 años', [70], [70], [70]),
    ('murió Delmor Quarvan, ante el notario Juan Ruiz, labrador, edad 40 años', [], [40], [40]),
    ('fallecio Delmor Quarvan, testigo Tomas Brenta, hijo del difunto Delmor Quarvan de edad 40 anos', [], [], []),
    ('murió Delmor Quarvan; el declarante, hijo del finado, de edad de 40 años', [], [40], [40]),
    ('murió Delmor Quarvan, madrinas Rosa Ruiz y Ana Gil, labradoras, edad 40 años', [], [40], [40]),
    ('décédé Delmor Quarvan, déclarant Jean Valnor, cultivateur, âgé de 40 ans', [], [40], [], 'fix'),
    ('décédé Delmor Quarvan, parrains Jean Valnor et Pierre Torma, cultivateurs, âgé de 40 ans', [], [40], [40]),
    ('murio delmor quarvan, tomas brenta, edad 40 anos', [], [40], [40]),
    # honorifics, descriptions, trades, a priest or notary as the deceased, a stop after a number, upper case
    ('Falleció D. Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció D. Delmor Quarvan, de edad de 70 años', [70], [70], [70]),
    ('Falleció Sr. Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Acte de décès de M. Delmor Quarvan, âgé de 70 ans', [70], [70], [70]),
    ('Falleció Pbro. Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, hijo legítimo de Juan Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, hijo natural de María Quarvan, edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, natural y vecino de Teruel, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, viudo en segundas nupcias de María Ruiz, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, marido que fue de María Ruiz, edad 70 años', [70], [70], [70]),
    ('D. Delmor Quarvan, Presbítero, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, Labrador, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, Jornalero, de edad de 70 años', [70], [70], [70]),
    ('Delmor Quarvan, Soltero, edad 70 años', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, Cultivateur, âgé de 70 ans', [70], [70], [70]),
    ('Falleció el presbítero D. Delmor Quarvan, de edad 70 años', [70], [70], [70]),
    ('Falleció el cura Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Murió el notario Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Est décédé le notaire Delmor Quarvan, âgé de 70 ans', [70], [70], [70]),
    ('Testigo D. Juan Ruiz. Notario Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Testigo Juan Ruiz en 1890. Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('FALLECIO DELMOR QUARVAN, DE ESTA VILLA, EDAD 70 ANOS', [70], [70], [70]),
    ('FALLECIO DELMOR QUARVAN, DE OFICIO LABRADOR, EDAD 70 ANOS', [70], [70], [70]),
    # a name before «a la edad de» that is not the deceased's
    ('Falleció Delmor Quarvan, Juan Ruiz a la edad de 40 años', [], [], []),
    # a party word several comma parts back, «sur la déclaration de», «ante D.», a part opened by «D.»
    ('Falleció Delmor Quarvan, siendo testigos Juan Ruiz, labrador, edad 40 años, y Pedro Gil, labrador, edad 50 años', [], [40, 50], [50], 'fix'),
    ('Falleció Delmor Quarvan, y por testigos Juan Ruiz, edad 40 años, y Pedro Gil, labrador, edad 50 años', [], [40, 50], [50], 'fix'),
    ('Décédé Delmor Quarvan, témoins Jean Valnor, 40 ans, et Pierre Torma, cultivateur, âgé de 50 ans', [], [50], [50]),
    ('Falleció Delmor Quarvan, testigos Juan Ruiz, natural de Teruel, labrador, casado, edad 40 años', [], [40], [40]),
    ('Falleció Delmor Quarvan; testigo Juan Ruiz, casado, labrador, vecino de Teruel, edad 40 años', [], [40], [40]),
    ('Décédé Delmor Quarvan, sur la déclaration de Jean Valnor, cultivateur, âgé de 40 ans', [], [40], [40]),
    ('Falleció Delmor Quarvan, ante D. Juan Ruiz, juez, edad 40 años', [], [40], [40]),
    ('Falleció Delmor Quarvan, D. Juan Ruiz, presbítero, edad 40 años', [], [40], [40]),
    # the deceased's age next to party words that do not reach it
    ('Ante mí, el cura, se dio sepultura a Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Ante mí compareció Juan Ruiz y declaró que Delmor Quarvan, edad 70 años, falleció', [70], [70], [70]),
    ('Delmor Quarvan, padrino que fue de muchos, edad 70 años', [70], [70], [70]),
    ('Falleció D. Delmor, edad 70 años', [70], [70], [70]),
    ('Falleció Dª Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, de edad de 70 años, ante los testigos Juan Ruiz y Pedro Gil', [70], [70], [70]),
    ('En Teruel, ante mí, D. Juan Ruiz, cura, Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Ont comparu Jean Valnor et Pierre Torma, voisins du défunt Delmor Quarvan, âgé de 70 ans', [70], [70], [70]),
    ("L'an 1901, devant nous, maire, ont comparu Jean Valnor et Pierre Torma, lesquels ont déclaré que Delmor Quarvan, âgé de 70 ans, est décédé", [70], [70], [70]),
    ('Comparecieron Juan Ruiz y Pedro Gil, testigos, para dar sepultura a Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('D. Juan Ruiz, cura párroco, di sepultura a D. Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, hijo de D. Juan Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció D. Delmor Quarvan, viudo de Dña. María Ruiz, edad 70 años', [70], [70], [70]),
    ('Testigos Juan Ruiz y Pedro Gil; falleció Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, labrador, edad 70 años, testigos Juan Ruiz y Pedro Gil, edad 40 años', [70], [40, 70], [70], 'fix'),
    ('Falleció Delmor Quarvan, en presencia de su hijo, edad 70 años', [70], [70], [70]),
    ('de edad de 70 años', [70], [70], [70]),
    ('el difunto, de edad de 70 años', [70], [70], [70]),
    ('Excmo. Sr. D. Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, con asistencia de testigos, edad 70 años', [70], [70], [70]),
    ('Décédé Delmor Quarvan, en présence de son fils, âgé de 70 ans', [70], [70], [70]),
    ('fallecio Delmor Quarvan, de edad de 70 anos', [70], [70], [70]),
    ('difunto Delmor Quarvan de 70 anos', [70], [], []),
    ('fallecio Julen Dorvay; Delmor Quarvan, de 70 anos', [70], [], []),
    # an age that belongs to someone else in the act
    ('fallecio Delmor Quarvan; su viuda Rosa Quarvan de edad 70 anos', [], [], []),
    ('fallecio Delmor Quarvan, su viuda Rosa Quarvan, edad 70 anos', [], [70], [70]),
    ('fallecio Delmor Quarvan, viuda Rosa Quarvan, edad 70 anos', [], [70], [70]),
    ('fallecio Delmor Quarvan, testigo Tomas Brenta, edad 40 anos', [], [40], [], 'fix'),
    ('fallecio Delmor Quarvan, testigo Tomas Brenta, labrador, edad 40 anos', [], [40], [], 'fix'),
    ('fallecio Delmor Quarvan, padrino Pedro Almarzo, edad 45 anos', [], [45], [], 'fix'),
    ('fallecio Delmor Quarvan, madrina Lucia Nerid, de edad de 50 anos', [], [50], [], 'fix'),
    ('fallecio Delmor Quarvan, declarante Tomas Brenta, edad 38 anos', [], [38], [], 'fix'),
    ('fallecio Delmor Quarvan, compareciente Tomas Brenta, edad 38 anos', [], [38], [], 'fix'),
    ('fallecio Delmor Quarvan; testigos Tomas Brenta y Pedro Almarzo, edad 40 anos', [], [40], [], 'fix'),
    ('decede Delmor Quarvan, temoin Benoit Valnor, age de 40 ans', [], [40], [], 'fix'),
    ('decede Delmor Quarvan, parrain Benoit Valnor, age de 45 ans', [], [45], [], 'fix'),
    ('decede Delmor Quarvan, marraine Clara Torma, age de 42 ans', [], [42], [], 'fix'),
    ('decede Delmor Quarvan, declarant Benoit Valnor, age de 50 ans', [], [50], [], 'fix'),
    ('fallecio Julen Dorvay; su hijo de edad 42', [], [42], [42]),
    # the deceased's own age in common phrasings
    ('fallecio Delmor Quarvan, de edad de 70 anos, testigo Tomas Brenta, edad 40 anos', [70], [40, 70], [70], 'fix'),
    ('comparecio Tomas Brenta, testigo, edad 40 anos; fallecio Delmor Quarvan, de edad de 70 anos', [70], [40, 70], [40, 70]),
    ('comparecio Tomas Brenta, testigo, edad 40 anos; Delmor Quarvan, edad 70 anos', [70], [40, 70], [40, 70]),
    # spouses and parents before the deceased's own age
    ('Falleció Delmor Quarvan, hijo legítimo de Juan Quarvan y de su mujer María Ruiz, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, hijo de Juan Quarvan y de su esposa María Ruiz, edad 70 años', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, fils de feu Jean Quarvan et de son épouse Marie Ruiz, âgé de 70 ans', [70], [70], [70]),
    ('Falleció Delmor Quarvan, casado con su mujer María Ruiz, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, deja a su esposa María Ruiz, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, le sobrevive su mujer María Ruiz, edad 70 años', [70], [70], [70]),
    # wills, notaries, executors, declarations
    ('Falleció Delmor Quarvan, otorgó testamento ante el escribano Juan Ruiz, de edad de 70 años', [70], [70], [70]),
    ('Se dio sepultura a Delmor Quarvan, recibió los Santos Sacramentos, testó ante el notario D. Juan Ruiz, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testó ante D. Juan Ruiz, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, hizo testamento ante el notario Juan Ruiz, edad 70 años', [70], [70], [70]),
    ('FALLECIO DELMOR QUARVAN,\nOTORGO TESTAMENTO ANTE D. JUAN RUIZ,\nDE EDAD DE 70 ANOS', [70], [70], [70]),
    ('Falleció Delmor Quarvan, recibió los Santos Sacramentos, dejó por albacea a su hermano Juan Quarvan, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, dejó por albacea a Juan Ruiz, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, nombró por albaceas a Juan Ruiz y Pedro Gil, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, declaró ser pobre de solemnidad, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, declaró no tener bienes, edad 70 años', [70], [70], [70]),
    # those present
    ('Falleció Delmor Quarvan, en presencia de su hijo Juan, de edad de 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, en presencia de su mujer María Ruiz, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, con asistencia de testigos de esta villa, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, fueron presentes varios vecinos, de edad de 70 años', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, en présence de son fils Jean, âgé de 70 ans', [70], [70], [70]),
    # honorifics opening a part
    ('Falleció Delmor Quarvan, hijo de D. Juan Quarvan, Dª María Ruiz, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, hijo de Juan Quarvan, Doña María Ruiz, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, hijo legítimo de los difuntos, D. Juan Ruiz y Dª María Pérez, edad 70 años', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, fils de M. Jean Quarvan, Mme Marie Ruiz, âgé de 70 ans', [70], [70], [70]),
    ('Falleció Delmor Quarvan, vecino de Teruel, Don Benito, edad 70 años', [70], [70], [70]),
    ('Compareció Juan Ruiz, vecino, para enterrar al difunto, de edad de 70 años', [70], [70], [70]),
    # a number that is no one's age on main stays no one's
    ('Falleció Delmor Quarvan, viudo de María Ruiz, difunta, 65 años', [], [], []),
    ('Falleció Delmor Quarvan; casado con María Ruiz, fallecida, 65 años', [], [], []),
    ('Falleció Delmor Quarvan; hijo de Juan Quarvan, difunto, 85 años', [], [], []),
    ('Est décédé Delmor Quarvan; époux de Marie Ruiz, décédée, 65 ans', [], [], []),
    ('Est décédé Delmor Quarvan, fils de Jean Quarvan, décédé, 85 ans', [], [], []),
    ('Falleció Delmor Quarvan; Juan Ruiz, difunto, 40, labrador', [], [], []),
    ('Falleció Delmor Quarvan; Juan Ruiz, vecino. 40 años', [], [], []),
    ('Falleció Delmor Quarvan; Juan Ruiz, Lic. 40 años', [], [], []),
    ('Falleció Delmor Quarvan, su hijo Delmor Quarvan, de 40 años', [], [], []),
    ('Falleció Delmor Quarvan, padre de Delmor Quarvan, de 40 años', [], [], []),
    ('Falleció Delmor Quarvan, hijo Quarvan, de 40 años', [], [], []),
    # the narrow rule: a witness, godparent or declarant with a name just before a nameless age
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, edad 40 años', [], [40], [], 'fix'),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, de edad de 40 años', [], [40], [], 'fix'),
    ('Falleció Delmor Quarvan, padrino Juan Ruiz, edad 40 años', [], [40], [], 'fix'),
    ('Falleció Delmor Quarvan, declarante D. Juan Ruiz, edad 40 años', [], [40], [], 'fix'),
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, âgé de 40 ans', [], [40], [], 'fix'),
    ('Falleció Delmor Quarvan, testigos Juan Ruiz, edad 40 años', [], [40], [], 'fix'),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, labrador, edad 40 años', [], [40], [], 'fix'),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, labrador, de edad de 40 años', [], [40], [], 'fix'),
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, cultivateur, âgé de 40 ans', [], [40], [], 'fix'),
    # the rule's edges: an own age it must leave alone
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Testigo Juan Ruiz; Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigos de esta villa, edad 70 años', [70], [70], [70]),
    ('Testigo Juan Ruiz, a, b, edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, testigo de la boda, edad 70 años', [70], [70], [70]),
    ('Delmor Quarvan, padrino de Juan Ruiz, edad 70 años', [70], [70], [70]),
    # a party who speaks of the deceased, or a word for the death or the dead the tables lack: the deceased is named
    ('El declarante Juan Ruiz declaró que Delmor Quarvan, edad 70 años, falleció', [70], [70], [70]),
    ('El compareciente Juan Ruiz manifestó que Delmor Quarvan, edad 70 años, falleció', [70], [70], [70]),
    ('El testigo Juan Ruiz dijo que Delmor Quarvan, edad 70 años, falleció ayer', [70], [70], [70]),
    ('Los testigos Juan Ruiz y Pedro Gil declaran que Delmor Quarvan, edad 70 años, ha fallecido', [70], [70], [70]),
    ('Les témoins Jean Valnor et Pierre Torma ont déclaré que Delmor Quarvan, âgé de 70 ans, est décédé', [70], [70], [70]),
    ('Le déclarant Jean Valnor a déclaré que Delmor Quarvan, âgé de 70 ans, est décédé', [70], [70], [70]),
    ('Le témoin Jean Valnor déclare que Delmor Quarvan, âgé de 70 ans, est mort hier', [70], [70], [70]),
    ('El declarante Juan Ruiz reconoció el cadáver de Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('El testigo Juan Ruiz vio el cadáver de Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('El declarante Juan Ruiz afirma haber fallecido Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('El testigo Juan Ruiz afirma que ha muerto Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Ante el testigo Juan Ruiz fue enterrado Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Ante el testigo Juan Ruiz fue sepultado Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Ante el testigo Juan Ruiz se enterró a Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('El testigo Juan Ruiz acompañó a la finada Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('El testigo Juan Ruiz veló a la difunta Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('El declarante Juan Ruiz da cuenta del óbito de Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('El declarante Juan Ruiz comunica el deceso de Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Le déclarant Jean Valnor reconnaît le corps de Delmor Quarvan, âgé de 70 ans', [70], [70], [70]),
    ('Le témoin Jean Valnor assiste aux obsèques de Delmor Quarvan, âgé de 70 ans', [70], [70], [70]),
    ('Le déclarant Jean Valnor certifie le trépas de Delmor Quarvan, âgé de 70 ans', [70], [70], [70]),
    # an act in capitals: «DE», «PRESENTES» are no name
    ('FALLECIO DELMOR QUARVAN, TESTIGOS DE ESTA VILLA, EDAD 70 ANOS', [70], [70], [70]),
    ('FALLECIO DELMOR QUARVAN, CON ASISTENCIA DE TESTIGOS DE ESTA VILLA, EDAD 70 ANOS', [70], [70], [70]),
    ('DELMOR QUARVAN, PADRINO DE SU SOBRINO, EDAD 70 ANOS', [70], [70], [70]),
    ('DELMOR QUARVAN, TESTIGO DE LA BODA, EDAD 70 ANOS', [70], [70], [70]),
    ('DELMOR QUARVAN, EN PRESENCIA DEL PADRINO DE BAUTISMO, EDAD 70 ANOS', [70], [70], [70]),
    ('FALLECIO DELMOR QUARVAN, TESTIGOS PRESENTES, EDAD 70 ANOS', [70], [70], [70]),
    ('EST DECEDE DELMOR QUARVAN, TEMOINS DE CETTE COMMUNE, AGE DE 70 ANS', [70], [70], [70]),
    ('SEPULTURA DE DELMOR QUARVAN, TESTIGOS DE ESTA VILLA, EDAD 70 ANOS', [70], [70], [70]),
    # a role word inside a name, a nickname or a place, the deceased named after the party, a new line, dash or bracket
    ('Falleció Delmor Testigo Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Testigos Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Padrino Quarvan, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, alias el Padrino Viejo, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, apodo Padrino Mayor, edad 70 años', [70], [70], [70]),
    ('Est décédé Delmor Parrain Quarvan, âgé de 70 ans', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, dit Parrain Blanc, âgé de 70 ans', [70], [70], [70]),
    ('Falleció Delmor Quarvan, vecino de calle Padrino Alto, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, vecino de El Padrino Nuevo, edad 70 años', [70], [70], [70]),
    ('El declarante Juan Ruiz, vecino de esta villa y padre de Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('El testigo Juan Ruiz, quien halló a Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Testigo Juan Ruiz - Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Testigo Juan Ruiz (vecino) Delmor Quarvan, edad 70 años', [70], [70], [70]),
    ('Testigo Juan Ruiz\nDelmor Quarvan, edad 70 años', [70], [70], [70]),
    # a slash, a bar, a dash with or without spaces, or a square bracket ends the rule
    ('Falleció Delmor Quarvan, testigo Juan Ruiz / edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz—edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz–edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz — edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, [edad 70 años]', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz [Ilegible], edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz | edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan | testigo Juan Ruiz | edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan / testigo Juan Ruiz / edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz-Gil, edad 40 años', [], [40], [], 'fix'),
    # a part after the name that speaks of the deceased: an article («des»), or a word of [acts] deceased_facts
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, muni des sacrements, âgé de 70 ans', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, administré des sacrements, âgé de 70 ans', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, muni des derniers secours, âgé de 70 ans', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, recibió los sacramentos, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, sacramentado, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, comulgó, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, testó, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, no testó, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, intestado, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, pobre, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, expiró en su casa, edad 70 años', [70], [70], [70]),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, sepultado en el camposanto, edad 70 años', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, inhumé au cimetière, âgé de 70 ans', [70], [70], [70]),
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, demeurant à Paris, âgé de 40 ans', [], [40], [], 'fix'),
    ("Falleció Delmor Quarvan, testigo Juan Ruiz, vecino d'Alcoi, edad 40 años", [], [40], [], 'fix'),
    # limits: shapes where the text does not say whose age it is, or where a guard would also keep witness ages.
    # The rule drops the deceased's own 70 here; it never adds or changes an age (docs/ventanas.md)
    ('Delmor Quarvan, viudo, testigo Juan Ruiz, edad 70 años', [70], [70], [], 'limit'),
    ('Falleció Delmor Quarvan; Padrino Viejo, edad 70 años', [70], [70], [], 'limit'),
    ('Falleció Delmor Quarvan. Testigo Alto, edad 70 años', [70], [70], [], 'limit'),
    ('Est décédé Delmor Quarvan, en présence des témoins Jean Valnor et Pierre Torma, âgé de 70 ans', [70], [70], [], 'limit'),
    ('Falleció Delmor Quarvan, con asistencia de los testigos Juan Ruiz y Pedro Gil, edad 70 años', [70], [70], [], 'limit'),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, de pulmonía, edad 70 años', [70], [70], [], 'limit'),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, confesó, edad 70 años', [70], [70], [], 'limit'),
    ('Falleció Delmor Quarvan, testigo Juan Ruiz, de dicha enfermedad, edad 70 años', [70], [70], [], 'limit'),
    # an article in the part after the name keeps the age, a witness's too, as main read it
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, marchand des vins, âgé de 40 ans', [], [40], [40]),
    ('Est décédé Delmor Quarvan, témoin Jean Valnor, ledit, âgé de 70 ans', [70], [70], [], 'limit'),
)

# Birth acts of I10 read for his father I12 (Harlo Quarvan): the parent ages, read as main read them.
BIRTHS = (
    ('hijo de Harlo Quarvan 41 ans', [41]),
    ('hijo de Harlo Quarvan, 41 años, padrino Juan Ruiz, edad 40 años', [41]),
    ('hijo de Harlo Quarvan, de 41 años, testigo Juan Ruiz, labrador, edad 40 años', []),
    ('hijo de Harlo Quarvan y de María Brenta, padrino Harlo Quarvan, edad 40 años', []),
    ('hijo de Harlo Quarvan y de María Brenta, padrino Harlo Quarvan, 40 años', []),
    ('hijo de Harlo Quarvan, 41 años; testigo Harlo Quarvan, 40 años', [41]),
    ('hijo de Harlo Quarvan, 41 años, declarante Harlo Quarvan, 40 años', [41]),
    ('fils de Harlo Quarvan, 41 ans, témoin Jean Valnor, âgé de 40 ans', [41]),
    ('fils de Harlo Quarvan 41 ans, parrain Harlo Quarvan 40 ans', [41]),
    ('fils de Harlo Quarvan 41 ans, témoin Harlo Quarvan 40 ans', [41]),
    ('padrino Harlo Quarvan, edad 40 años, hijo de Harlo Quarvan, 41 años', [41]),
    ('testigo Juan Ruiz, hijo de Harlo Quarvan, 41 años', [41]),
    ('hijo de Harlo Quarvan, testigo Juan Ruiz, edad 41 años', []),
)


class Mentions(unittest.TestCase):
    def test_subyear_units_are_not_years_and_words_need_a_boundary(self):
        for text in ('edad de 20 meses', 'edad de 20 mes', 'edad de 20 días', 'edad de 20 semanas',
                     'edad de 20 horas', 'âgé de 20 mois', 'âgé de 20 jours', 'âgé de 20 semaines',
                     'âgé de 20 heures', 'edad de 20 months', 'edad de 20 weeks',
                     'edad de 20 days', 'edad de 20 hours', 'edad de 2meses'):
            with self.subTest(text=text):
                self.assertEqual(V.mentions('Nilo Zorvalo, ' + text), [])
        for text in ('edad de 30 años', 'âgé de 30 ans', 'edad 30', 'edad 30 mesonero',
                     'âgé de 30 journalier', 'edad 30 diacono', 'edad 30 semanero'):
            with self.subTest(text=text):
                self.assertEqual([m['age'] for m in V.mentions('Nilo Zorvalo, ' + text)], [30])

    def test_explicit_age_does_not_accept_a_three_digit_prefix(self):
        for text in ('edad de 1000 días', 'âgé de 1000 jours', 'edad de 1000 days',
                     'edad de 1100 años', 'âgé de 1100 ans', 'edad de 1000', 'âgé de 1000'):
            with self.subTest(text=text):
                self.assertEqual(V.mentions('Nilo Zorvalo, ' + text), [])
        for age in (100, 110):
            for text in (f'edad de {age} años', f'âgé de {age} ans', f'edad {age}'):
                with self.subTest(text=text):
                    self.assertEqual([m['age'] for m in V.mentions('Nilo Zorvalo, ' + text)], [age])

    def test_the_measured_formats(self):
        found = V.mentions('fallecio Julen Dorvay, 39, tuilier; su hijo de edad 42; el padre 37ans; age de 51')
        self.assertEqual([(m['name'], m['age']) for m in found],
                         [('fallecio julen dorvay', 39), ('', 42), ('el padre', 37), ('', 51)])

    def test_stuck_number_and_accented_unit(self):
        found = V.mentions('hijo de Harlo Quarvan 37ans')
        self.assertEqual([(m['name'], m['age']) for m in found], [('hijo de harlo quarvan', 37)])
        found = V.mentions('agé de 66')
        self.assertEqual([m['age'] for m in found], [66])

    def test_one_number_one_mention(self):
        found = V.mentions('de edad de 37 anos')
        self.assertEqual(len(found), 1)

    def test_an_impossible_age_is_dropped(self):
        self.assertEqual(V.mentions('murio a los 150 anos'), [])

    def test_the_age_belongs_to_the_nearest_name(self):
        found = V.mentions('hijo de Quarvan Delmor y Vexa Nerid, 25 anos')
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['name'], 'vexa nerid')
        self.assertEqual(found[0]['quote'], 'Vexa Nerid, 25 anos')

    def test_y_de_splits_two_names(self):
        found = V.mentions('hijo de Delmor Quarvan 40 ans y de Vexa Quarvan 35 ans')
        self.assertEqual([(m['name'], m['age']) for m in found],
                         [('hijo de delmor quarvan', 40), ('vexa quarvan', 35)])

    def test_a_spouse_age_is_not_the_ancestors(self):
        self.assertEqual(V.mentions('bautice a Maria hijo de Pedro Almarzo casado con Rita Velande 30 anos'), [])
        self.assertEqual(V.mentions('hijo de Pedro Almarzo casado con Rita Quarvan 30 anos'), [])
        self.assertEqual(V.mentions('esposo de Vexa Quarvan 35 ans'), [])

    def test_a_wife_label_drops_the_age(self):
        self.assertEqual(V.mentions('padre Pedro Almarzo mujer Rita Velande 30 anos'), [])

    def test_a_widow_age_stays_hers(self):
        self.assertEqual(V.mentions('hijo de Rita Velande viuda de Pedro Almarzo 50 anos'), [])

    def test_a_grandfather_age_stays_his(self):
        self.assertEqual(V.mentions('hijo de Pedro Almarzo abuelos paternos Juan Almarzo 70 anos'), [])
        self.assertEqual(V.mentions('nieto de Juan Almarzo 70 anos'), [])
        self.assertEqual(V.mentions('nieto de Harlo Quarvan 80 ans'), [])
        self.assertEqual(V.mentions('hija de Pedro Almarzo y Rosa Velande, nieta de Juan Almarzo 70 anos'), [])

    def test_a_doubtful_digit_is_not_an_age(self):
        self.assertEqual(V.mentions('agé de 5? ans'), [])
        self.assertEqual([(m['name'], m['age']) for m in V.mentions('Julen Dorvay, 70 anos (margen: 76)')],
                         [('julen dorvay', 70)])

    def test_a_bare_relation_word_is_not_a_nameless_age(self):
        self.assertEqual(V.mentions('Julen Dorvay, viudo, 70 anos (margen: 76)'), [])

    def test_an_office_drops_the_age(self):
        self.assertEqual(V.mentions('el maire Pierre Zelnu, 40, firma'), [])
        self.assertEqual(V.mentions('el testigo Juan Almarzo 60 anos'), [])

    def test_an_explicit_age_keeps_the_name_before_it(self):
        found = V.mentions('hijo de Harlo Quarvan age de 41 ans')
        self.assertEqual([(m['name'], m['age']) for m in found], [('hijo de harlo quarvan', 41)])
        self.assertEqual(found[0]['quote'], 'hijo de Harlo Quarvan age de 41')
        self.assertEqual([(m['name'], m['age'], m['quote']) for m in V.mentions('fallecio age de 66')], [('', 66, 'age de 66')])

    def test_an_explicit_age_after_a_relation_word_is_the_relatives(self):
        self.assertEqual(V.mentions('fallecio Delmor Quarvan; su viuda Rosa Quarvan de edad 70 anos'), [])


class PartyAge(unittest.TestCase):
    def ages(self, text):
        return [(m['name'], m['age']) for m in V.mentions(text)]

    def test_a_party_with_a_name_takes_the_nameless_age(self):
        for text in ('murio Delmor Quarvan, testigo Juan Ruiz, edad 40',
                     'murio Delmor Quarvan, padrino Juan Ruiz, edad 40',
                     'murio Delmor Quarvan, declarante Juan Ruiz, edad 40',
                     'murio Delmor Quarvan, testigo Juan Ruiz edad 40',  # in the age's own part
                     'decede Delmor Quarvan, temoin Jean Valnor, age de 40'):
            with self.subTest(text=text):
                self.assertEqual(self.ages(text), [])

    def test_articles_and_honorifics_may_stand_before_the_name(self):
        self.assertEqual(self.ages('murio Delmor, testigo D. Juan Ruiz, edad 40'), [])
        self.assertEqual(self.ages('murio Delmor, testigo el Sr. Juan Ruiz, edad 40'), [])

    def test_the_name_must_follow_the_role_word_capitalised(self):
        for text in ('murio Delmor Quarvan, testigos de esta villa, edad 70',
                     'murio Delmor Quarvan, testigo juan ruiz, edad 70',
                     'murio Delmor Quarvan, en presencia del padrino, edad 70'):
            with self.subTest(text=text):
                self.assertEqual(self.ages(text), [('', 70)])

    def test_a_stop_or_a_word_for_the_death_ends_the_party(self):
        for text in ('testigo Juan Ruiz; Delmor Quarvan, edad 70', 'testigo Juan Ruiz. Delmor Quarvan, edad 70',
                     'testigo Juan Ruiz, fallecio Delmor Quarvan, edad 70'):
            with self.subTest(text=text):
                self.assertEqual(self.ages(text), [('', 70)])

    def test_the_party_reaches_two_comma_parts_and_no_more(self):
        self.assertEqual(self.ages('murio Delmor, testigo Juan Ruiz, labrador, edad 40'), [])
        self.assertEqual(self.ages('testigo Juan Ruiz, labrador, casado, edad 70'), [('', 70)])

    def test_a_name_between_ends_the_party(self):
        self.assertEqual(self.ages('testigo Juan Ruiz, Delmor Quarvan, edad 70'), [('', 70)])

    def test_the_party_age_is_not_read_again_as_a_named_one(self):
        self.assertEqual(self.ages('murio Delmor, testigo Juan Ruiz, edad 40 anos'), [])

    def test_the_deceaseds_name_between_keeps_the_age(self):
        text = 'El testigo Juan Ruiz, hermano de Delmor Quarvan, edad 70'
        self.assertEqual(self.ages(text), [])
        self.assertEqual([m['age'] for m in V.mentions(text, frozenset({'delmor', 'quarvan'}))], [70])

    def test_own_words_are_every_name_but_the_particles(self):
        who = {'primary_name': {'first_name': 'Delmor José J', 'nick': 'Lito',
                                'surname_list': [{'surname': 'de la Quarvan'}]},
               'alternate_names': [{'first_name': '', 'call': 'Mor', 'surname_list': [{'surname': 'Brenta'}]}]}
        self.assertEqual(V.own_words(who), {'delmor', 'jose', 'lito', 'quarvan', 'mor', 'brenta'})

    def test_a_capitalised_role_word_inside_the_text_is_a_name(self):
        self.assertEqual(self.ages('Falleció Delmor Quarvan, alias el Padrino Viejo, edad 70'), [('', 70)])
        self.assertEqual(self.ages('Falleció Delmor Quarvan. Testigo Juan Ruiz, edad 40'), [])
        self.assertEqual(self.ages('Testigo Juan Ruiz, edad 40'), [])

    def test_the_name_is_capitalised_words_in_mixed_case_and_particles(self):
        for text in ('TESTIGOS DE ESTA VILLA, EDAD 70', 'murio Delmor, testigos de Teruel, edad 70',
                     'murio Delmor, testigo Juan Ruiz vio el cuerpo, edad 70'):
            with self.subTest(text=text):
                self.assertEqual(self.ages(text), [('', 70)])
        self.assertEqual(self.ages('murio Delmor, testigos Juan Ruiz y Pedro de la Vega, edad 40'), [])

    def test_a_new_line_a_dash_or_a_bracket_ends_the_party(self):
        for text in ('Testigo Juan Ruiz\nDelmor Quarvan, edad 70', 'Testigo Juan Ruiz - Delmor Quarvan, edad 70',
                     'Testigo Juan Ruiz (Delmor) Quarvan, edad 70', 'Testigo Juan Ruiz Delmor) Quarvan, edad 70'):
            with self.subTest(text=text):
                self.assertEqual(self.ages(text), [('', 70)])

    def test_a_clause_between_ends_the_party(self):
        self.assertEqual(self.ages('murio Delmor, testigo Juan Ruiz, que vio el cuerpo, edad 70'), [('', 70)])
        self.assertEqual(self.ages('murio Delmor, testigo Juan Ruiz, quien firma, edad 70'), [('', 70)])
        self.assertEqual(self.ages('murio Delmor, testigo Juan Ruiz, 1890, edad 40'), [])  # a part with no word

    def test_any_form_of_a_word_for_the_death_or_the_dead_ends_the_party(self):
        for text in ('testigo Juan Ruiz, fallecido, edad 70', 'testigo Juan Ruiz, sepultado, edad 70',
                     'testigo Juan Ruiz, cadaver, edad 70', 'temoin Jean Valnor, obseques, age de 70'):
            with self.subTest(text=text):
                self.assertEqual(self.ages(text), [('', 70)])

    def test_d_a_is_an_honorific(self):
        self.assertEqual(self.ages('murio Delmor, testigo D.ª Rosa Ruiz, edad 40'), [])

    def test_a_named_age_is_left_as_main_read_it(self):
        self.assertEqual(self.ages('padrino Juan Ruiz, Delmor Quarvan 70 anos'), [('delmor quarvan', 70)])


class Anchor(unittest.TestCase):
    def test_no_anchor(self):
        self.assertIsNone(V.tail_after_anchor('comparecio el cura de la parroquia'))

    def test_anchor_at_the_start(self):
        self.assertEqual(V.tail_after_anchor('hijo de Harlo Quarvan 41 ans'), 0)

    def test_anchor_after_other_words(self):
        pos = V.tail_after_anchor('el dia cinco nacio, hijo de Harlo Quarvan')
        self.assertEqual(pos, len('el dia cinco nacio, '))

    def test_a_parent_clause_ends_at_a_semicolon_or_a_declarant(self):
        self.assertEqual(V.parent_clauses('nacio hijo de Harlo Quarvan 41 ans; declaro Harlo Quarvan, 80, vecino'),
                         ['hijo de Harlo Quarvan 41 ans'])
        self.assertEqual(V.parent_clauses('hijo de Harlo Quarvan 41 ans declaro Harlo Quarvan, 80'),
                         ['hijo de Harlo Quarvan 41 ans '])
        self.assertEqual(V.parent_clauses('declaro el padre Harlo Quarvan, 40, vecino'), ['padre Harlo Quarvan, 40, vecino'])
        self.assertEqual(V.parent_clauses('comparecio el cura'), [])
        self.assertEqual(V.parent_clauses('vecino;hijo de Harlo Quarvan 41 ans'), ['hijo de Harlo Quarvan 41 ans'])


def who(first, surname):
    return {'primary_name': {'first_name': first, 'surname_list': [{'surname': surname}]}}


class Attribution(unittest.TestCase):
    def test_same_surname_spouse_is_not_the_ancestor(self):
        self.assertFalse(V.name_points_at('rita quarvan', who('Harlo', 'Quarvan')))

    def test_a_homonym_brother_is_not_the_ancestor(self):
        pierre = who('Pierre Philippe', 'Valnor')
        self.assertFalse(V.name_points_at('antonin valnor', pierre))
        self.assertTrue(V.name_points_at('pierre philippe valnor', pierre))

    def test_a_surname_used_as_a_given_name_is_not_the_ancestor(self):
        louis = who('Louis', 'Martin')
        self.assertFalse(V.name_points_at('martin blot', louis))
        self.assertFalse(V.name_points_at('louis blot', louis))
        self.assertTrue(V.name_points_at('louis martin', louis))

    def test_a_homonym_official_is_not_the_ancestor(self):
        self.assertFalse(V.name_points_at('michel zelnu', who('Pierre', 'Zelnu')))

    def test_a_different_given_name_is_not_the_ancestor(self):
        self.assertFalse(V.name_points_at('alexandre tornex', who('Henriette', 'Tornex')))

    def test_a_spelling_variant_of_the_given_name_counts(self):
        self.assertTrue(V.name_points_at('javiela verlaz', who('Xaviera', 'Verlaz')))
        self.assertTrue(V.name_points_at('zorvell quarvan', who('Zorvel', 'Quarvan')))

    def test_a_compound_surname_matches_whole_or_by_one_word(self):
        pedro = who('Pedro', 'Almarzo Velande')
        self.assertTrue(V.name_points_at('pedro almarzo velande', pedro))
        self.assertTrue(V.name_points_at('pedro almarzo', pedro))
        self.assertTrue(V.name_points_at('pedro velande', pedro))
        self.assertTrue(V.name_points_at('almarzo velande', pedro))
        self.assertFalse(V.name_points_at('antonin almarzo', pedro))
        self.assertFalse(V.name_points_at('pedro velande tormano', pedro))

    def test_the_surname_is_a_whole_word(self):
        self.assertFalse(V.name_points_at('pepe tormano', who('Rosa', 'Torma')))

    def test_the_surname_alone_contradicts_no_one(self):
        self.assertTrue(V.name_points_at('quarvan', who('Harlo', 'Quarvan')))

    def test_role_words_before_the_name_do_not_hide_the_given(self):
        self.assertTrue(V.name_points_at('hijo de harlo quarvan', who('Harlo', 'Quarvan')))
        self.assertTrue(V.name_points_at('fallecio delmor quarvan', who('Delmor', 'Quarvan')))


class Rows(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'dump.json')
        json.dump(dump(), open(self.path, 'w'))

    def cli(self, *extra):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = V.main(['--dump', self.path, '--root', 'ROOT', *extra])
        return code, out.getvalue(), err.getvalue()

    def rows(self):
        code, out, err = self.cli()
        assert code == 0, err
        lines = out.strip().split('\n')[1:]
        return {r.split('\t')[0]: r.split('\t') for r in lines}

    def test_a_death_age_closes_the_window(self):
        row = self.rows()['I10']
        self.assertEqual(row[2], '1835')
        self.assertEqual(row[3], '1834-1835')
        self.assertEqual(row[4], '1829-1840')
        self.assertEqual(row[6], 'ok')
        self.assertIn('Delmor Quarvan, 66,', row[7])
        self.assertIn('(Death 1901)', row[7])

    def test_subyear_unit_does_not_create_an_ancestor_search_window(self):
        for wording in ('edad de 20 meses', 'edad de 1000 días', 'âgé de 1000 jours', 'edad de 1000 days'):
            with self.subTest(wording=wording):
                data = dump()
                for e in data['objects']['events']:
                    if e['handle'] == 'd10':
                        e['description'] = 'Delmor Quarvan, ' + wording
                with open(self.path, 'w') as stream:
                    json.dump(data, stream)
                self.assertNotIn('I10', self.rows())

    def test_a_childs_birth_ages_the_parent(self):
        row = self.rows()['I11']
        self.assertEqual(row[3], '1964-1965')
        self.assertEqual(row[6], 'ok')
        self.assertIn('(Birth de un hijo 1985)', row[7])

    def test_no_birth_date_is_sin_fecha(self):
        row = self.rows()['I12']
        self.assertEqual(row[2], '')
        self.assertEqual(row[3], '1793-1794')
        self.assertEqual(row[4], '1788-1799')
        self.assertEqual(row[6], 'sin fecha')

    def test_contradictory_mentions(self):
        row = self.rows()['I20']
        self.assertEqual(row[3], '1769-1770 vs 1743-1744')
        self.assertEqual(row[4], '')
        self.assertEqual(row[6], 'contradiccion')

    def test_two_names_contradicting_is_ambigua(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd20':
                e['description'] = 'Zorvell Quarvan, 30, tejedor'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I20']
        self.assertEqual(row[3], '1769-1770 vs 1743-1744')
        self.assertEqual(row[6], 'ambigua')

    def test_living_people_are_skipped(self):
        rows = self.rows()
        self.assertNotIn('I40', rows)
        self.assertNotIn('ROOT', rows)
        self.assertEqual(sorted(rows), ['I10', 'I11', 'I12', 'I20'])

    def test_the_living_childs_act_is_not_read(self):
        data = dump()
        for f in data['objects']['families']:
            if f['handle'] == 'fr':
                f['child_ref_list'] = [{'ref': 'hROOT'}]
        json.dump(data, open(self.path, 'w'))
        self.assertNotIn('I11', self.rows())

    def test_json(self):
        code, out, err = self.cli('--json')
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(data['indicio'])
        self.assertEqual(len(data['rows']), 4)

    def test_no_mentions_exits_1(self):
        data = dump()
        for e in data['objects']['events']:
            e.pop('description', None)
        json.dump(data, open(self.path, 'w'))
        code, out, err = self.cli()
        self.assertEqual(code, 1)
        self.assertIn('# 0 ancestor(s)', err)

    def test_bad_root_exits_2(self):
        code, out, err = self.cli('--root', 'P999999')
        self.assertEqual(code, 2)
        self.assertIn('P999999 is not in the dump', err)

    def test_a_death_mention_must_name_the_deceased(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd10':
                e['description'] = 'declaro Harlo Brenta, 40, vecino; fallecio Delmor Quarvan, 66, tejedor'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I10']
        self.assertEqual(row[3], '1834-1835')
        self.assertEqual(row[5], '1')
        self.assertEqual(row[6], 'ok')

    def test_a_widow_with_the_same_surname_makes_no_contradiction(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd10':
                e['description'] = 'fallecio Delmor Quarvan, 66, tejedor; su viuda Rosa Quarvan, 70, tejedora'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I10']
        self.assertEqual(row[3], '1834-1835')
        self.assertEqual(row[5], '1')
        self.assertEqual(row[6], 'ok')

    def test_a_wrong_given_name_in_a_birth_act_is_not_read(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'b22':
                e['description'] = 'hijo de Rosa Quarvan, 50 ans'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I20']
        self.assertEqual(row[3], '1769-1770')
        self.assertEqual(row[6], 'sin fecha')

    def test_a_parent_cannot_die_under_twelve(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd10':
                e['description'] = 'Delmor Quarvan, 5, tejedor'
        json.dump(data, open(self.path, 'w'))
        self.assertNotIn('I10', self.rows())

    def test_a_nameless_death_age_counts(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd14':
                e['description'] = 'fallecio age de 66'
        json.dump(data, open(self.path, 'w'))
        rows = self.rows()
        self.assertEqual(rows['I14'][3], '1803-1804')

    def test_the_declarant_age_before_the_anchor_does_not_count(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'b10':
                e['description'] = 'presente Harlo Quarvan, 80, vecino; hijo de Harlo Quarvan 41 ans'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I12']
        self.assertEqual(row[3], '1793-1794')
        self.assertEqual(row[5], '1')

    def test_a_child_parent_age_is_dropped(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'b10':
                e['description'] = 'hijo de Harlo Quarvan 5 ans'
        json.dump(data, open(self.path, 'w'))
        self.assertNotIn('I12', self.rows())

    def test_a_birth_act_without_the_kinship_phrase_is_not_read(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'b10':
                e['description'] = 'Harlo Quarvan 41 ans'
        json.dump(data, open(self.path, 'w'))
        self.assertNotIn('I12', self.rows())

    def describe(self, **texts):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] in texts:
                e['description'] = texts[e['handle']]
        return data

    def test_a_birth_act_read_from_its_anchor(self):
        json.dump(self.describe(b10='nacio hijo de Harlo Quarvan 41 ans'), open(self.path, 'w'))
        self.assertEqual(self.rows()['I12'][3], '1793-1794')

    def test_a_named_explicit_parent_age_counts(self):
        json.dump(self.describe(b10='hijo de Harlo Quarvan age de 41 ans'), open(self.path, 'w'))
        self.assertEqual(self.rows()['I12'][3], '1793-1794')

    def test_a_declarant_after_the_parent_clause_is_not_the_parent(self):
        for text in ('hijo de Harlo Quarvan 41 ans; declaro Harlo Quarvan, 80, vecino',
                     'hijo de Harlo Quarvan 41 ans declaro Harlo Quarvan, 80, vecino'):
            json.dump(self.describe(b10=text), open(self.path, 'w'))
            row = self.rows()['I12']
            self.assertEqual((row[3], row[5], row[6]), ('1793-1794', '1', 'sin fecha'))

    def test_the_widows_explicit_age_is_not_the_deceaseds(self):
        json.dump(self.describe(d10='fallecio Delmor Quarvan; su viuda Rosa Quarvan de edad 70 anos'), open(self.path, 'w'))
        self.assertNotIn('I10', self.rows())

    def death_ages(self, text):
        json.dump(self.describe(d10=text), open(self.path, 'w'))
        tree = V.Tree(V.load_dump(self.path))
        return tree, sorted(w['edad'] for w in V.windows_for(tree, 'I10') if w['acto'] in V.DEATHS)

    def test_review_only_witness_hints_never_enter_windows_or_expose_names(self):
        for text in ('Falleció Delmor Quarvan, testigo Zorvalo Brineda, edad 40 años',
                     'Est décédé Delmor Quarvan, témoin Zorvalo Brineda, âge de 40 ans'):
            for own in ('', '. Falleció Delmor Quarvan, edad 66 años'):
                with self.subTest(text=text, own=own):
                    json.dump(self.describe(d10=text + own), open(self.path, 'w'))
                    _, before, _ = self.cli('--json')
                    ok, shown, _ = self.cli('--json', '--review-ambiguous')
                    self.assertEqual(ok, 0)
                    data = json.loads(shown)
                    self.assertEqual(data.pop('review_only'), [dict(person='I10', gen=1,
                                              reason='party_age_unattributed', mentions=1)])
                    self.assertEqual(data, json.loads(before))
                    self.assertNotIn('Zorvalo', shown)
                    self.assertNotIn('Brineda', shown)
                    row = next((r for r in data['rows'] if r['person'] == 'I10'), None)
                    if own:
                        self.assertEqual((row['implicado'], row['estado'], row['fuentes']), ('1834-1835', 'ok', 1))
                    else:
                        self.assertIsNone(row)

    def test_only_review_notices_keeps_exit_one_and_requires_json(self):
        data = dump()
        for event in data['objects']['events']:
            event.pop('description', None)
            if event['handle'] == 'd10':
                event['description'] = 'Falleció Delmor Quarvan, testigo Zorvalo Brineda, edad 40 años'
        json.dump(data, open(self.path, 'w'))
        rc, out, _ = self.cli('--json', '--review-ambiguous')
        report = json.loads(out)
        self.assertEqual((rc, report['rows'], report['review_only'][0]['mentions']), (1, [], 1))
        self.assertNotIn('40', json.dumps(report['review_only']))
        rc, out, _ = self.cli('--json')
        self.assertEqual((rc, json.loads(out)), (1, {'indicio': True, 'rows': []}))
        with self.assertRaises(SystemExit) as stopped:
            self.cli('--review-ambiguous')
        self.assertEqual(stopped.exception.code, 2)

    def test_review_counts_once_per_event_reference_and_excludes_private_or_other_roles(self):
        text = 'Falleció Delmor Quarvan, testigo Zorvalo Brineda, edad 40 años'
        data = self.describe(d10=text)
        people = {p['gramps_id']: p for p in data['objects']['people']}
        people['I10']['event_ref_list'] += [{'ref': 'd10'}, {'ref': 'test-second-death'}, {'ref': 'test-private-event'},
                                             {'ref': 'test-private-ref', 'private': True}]
        people['I11']['event_ref_list'].append({'ref': 'd10', 'role': 'Witness'})
        people['I40']['event_ref_list'].append({'ref': 'd10', 'role': 'Witness'})
        data['objects']['events'] += [ev('test-second-death', 'Burial', 1901, text),
                                      dict(ev('test-private-event', 'Death', 1900, text), private=True),
                                      ev('test-private-ref', 'Death', 1900, text)]
        json.dump(data, open(self.path, 'w'))
        _, raw, _ = self.cli('--json', '--review-ambiguous')
        notices = json.loads(raw)['review_only']
        self.assertEqual(notices, [dict(person='I10', gen=1, reason='party_age_unattributed', mentions=2)])
        self.assertNotIn('I40', raw)
        people['I10']['private'] = True
        json.dump(data, open(self.path, 'w'))
        self.assertEqual(json.loads(self.cli('--json', '--review-ambiguous')[1])['review_only'], [])

    def test_the_corpus_of_death_act_phrasings(self):
        for text, _want, _main, now, *_ in CORPUS:
            with self.subTest(text=text):
                tree, ages = self.death_ages(text)
                self.assertEqual(ages, now)
                if now in ([70], []):
                    row = next((r for r in V.rows_for(tree, 'ROOT', 30) if r['person'] == 'I10'), {})
                    self.assertEqual(row.get('implicado', ''), '1830-1831' if now else '')

    def test_a_burial_act_reads_as_a_death_act(self):
        for text in ('Ante el testigo Juan Ruiz fue sepultado Delmor Quarvan, edad 70 años',
                     'SEPULTURA DE DELMOR QUARVAN, TESTIGOS DE ESTA VILLA, EDAD 70 ANOS',
                     'Falleció Delmor Quarvan, testigo Juan Ruiz, edad 40 años'):
            with self.subTest(text=text):
                data = self.describe(d10=text)
                next(e for e in data['objects']['events'] if e['handle'] == 'd10')['type'] = 'Burial'
                json.dump(data, open(self.path, 'w'))
                tree = V.Tree(V.load_dump(self.path))
                self.assertEqual([w['edad'] for w in V.windows_for(tree, 'I10')], self.death_ages(text)[1])

    def test_without_the_party_rule_the_corpus_reads_as_main(self):
        with mock.patch.object(V, 'party_age', lambda *a: False):
            for text, _want, main, _now, *_ in CORPUS:
                with self.subTest(text=text):
                    self.assertEqual(self.death_ages(text)[1], main)

    def test_the_party_rule_only_removes_ages_and_every_difference_is_labelled(self):
        kinds = []
        for text, want, main, now, *label in CORPUS:
            with self.subTest(text=text):
                dropped = list(main)
                for age in now:
                    dropped.remove(age)  # raises when "now" reads an age main did not
                kind = 'limit' if set(dropped) & set(want) else 'fix' if dropped else None
                self.assertEqual(label, [kind] if kind else [])
                kinds.append(kind)
        self.assertGreater(kinds.count('fix'), kinds.count('limit'))
        self.assertGreater(kinds.count('limit'), 0)

    def test_birth_acts_give_the_parents_the_ages_main_gave(self):
        for text, want in BIRTHS:
            for rule in (V.party_age, lambda *a: False):
                with self.subTest(text=text, rule=rule), mock.patch.object(V, 'party_age', rule):
                    json.dump(self.describe(b10=text), open(self.path, 'w'))
                    tree = V.Tree(V.load_dump(self.path))
                    self.assertEqual(sorted(w['edad'] for w in V.windows_for(tree, 'I12') if w['acto'] not in V.DEATHS),
                                     want)

    def test_a_missing_name_is_not_a_second_name(self):
        json.dump(self.describe(d20='age de 30'), open(self.path, 'w'))
        self.assertEqual(self.rows()['I20'][6], 'contradiccion')

    def test_a_baptism_year_bounds_the_birth_from_above(self):
        for kind, year, estado in (('Baptism', 1800, 'sin fecha'), ('Baptism', 1794, 'ok'), ('Baptism', 1790, 'fuera'),
                                   ('Birth', 1800, 'fuera')):
            data = dump()
            data['objects']['events'].append(ev('x12', kind, year))
            for p in data['objects']['people']:
                if p['gramps_id'] == 'I12':
                    p['event_ref_list'].append({'ref': 'x12'})
            json.dump(data, open(self.path, 'w'))
            row = self.rows()['I12']
            self.assertEqual((row[2], row[3], row[6]), (str(year), '1793-1794', estado), kind + str(year))

    def test_a_wrapped_event_type_is_read_as_its_text(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] in ('d10', 'b10'):
                e['type'] = {'string': e['type']}
        json.dump(data, open(self.path, 'w'))
        rows = self.rows()
        self.assertIn('(Death 1901)', rows['I10'][7])
        self.assertIn('(Birth de un hijo 1835)', rows['I12'][7])

    def test_max_gen_zero_exits_2(self):
        code, out, err = self.cli('--max-gen', '0')
        self.assertEqual(code, 2)
        self.assertIn('--max-gen must be 1 or more', err)

    def test_a_missing_file_exits_2(self):
        code, out, err = contextlib.redirect_stderr(io.StringIO()), None, None
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = V.main(['--dump', os.path.join(self.dir, 'none.json'), '--root', 'ROOT'])
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()

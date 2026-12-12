"""Tests for gwt-trios. Every name here is invented."""
import json
import subprocess
import sys
from pathlib import Path

import gwt_trios

HERE = Path(__file__).resolve().parent
ACTA = ("Como Cura propio de la Parroquial de Nuestra Senora del Ejemplo en treinta de Enero de mil "
        "novecientos once, mande dar sepultura eclesiastica al cadaver de Juliana Exemple Quarnel, hija de "
        "Pablo y Martina, que fallecio el dia anterior")
INDICE = ("Parvula Juliana de Pablo Exemple y Martina Quarnel Adta Rosalia Exemple viuda de Fulgencio Jimeno "
          "Parvulo Anacleto de Rosendo Perez")


def test_cadaver_hijo_de():
    trios = gwt_trios.trios_de_ventana(ACTA, "ark1", "1901-1913", "Villaejemplo")
    assert len(trios) == 1
    t = trios[0]
    assert t["persona"] == "Juliana Exemple Quarnel"
    assert t["padre"] == "Pablo"
    assert t["madre"] == "Martina"
    assert t["patron"] == "cadaver-hijo-de"
    assert t["ark"] == "ark1"


def test_indice_parvulo_y_viudedad():
    trios = gwt_trios.trios_de_ventana(INDICE, "ark2", "", "Villaejemplo")
    juliana = [t for t in trios if t["patron"] == "indice-parvulo" and "Juliana" in t["persona"]]
    assert juliana and juliana[0]["padre"] == "Pablo Exemple"
    viuda = [t for t in trios if t["patron"] == "viudedad"]
    assert viuda and viuda[0]["persona"] == "Rosalia Exemple"
    assert viuda[0]["consorte"] == "Fulgencio Jimeno (difunto)"


def test_consorte_sin_etiqueta():
    win = "Avto Ruperto Lopezo consorte de Antonia Martineo . Agosto Anselmo Sancheo consorte de Maria Martineo ."
    trios = gwt_trios.trios_de_ventana(win, "ark3", "", "")
    personas = [t["persona"] for t in trios]
    assert "Ruperto Lopezo" in personas
    assert "Anselmo Sancheo" in personas
    assert all(t["consorte"] for t in trios)


def test_mes_no_es_nombre():
    trios = gwt_trios.trios_de_ventana("Agosto Anselmo Sancheo consorte de Maria Martineo", "", "", "")
    assert trios[0]["persona"] == "Anselmo Sancheo"


def test_fecha_anio_y_mes():
    win = ACTA + " en 1911 de enero de 1911"
    trios = gwt_trios.trios_de_ventana(win, "", "", "")
    assert trios[0]["fecha"] == "1911-01"


def test_dedup_entre_patrones():
    win = "Parvula Juliana de Pablo Exemple y Martina Quarnel " + ACTA
    trios = gwt_trios.trios_de_ventana(win, "", "", "")
    assert sum(1 for t in trios if "Juliana" in t["persona"]) == 1


def test_gedcom_marca_en_gramps(tmp_path):
    ged = tmp_path / "t.ged"
    ged.write_text("0 @I1@ INDI\n1 NAME Juliana /Exemple Quarnel/\n", encoding="utf-8")
    nombres = gwt_trios.gedcom_nombres(str(ged))
    assert gwt_trios.norm("Juliana Exemple Quarnel") in nombres
    out = tmp_path / "hits.json"
    out.write_text(json.dumps([{"ark": "ark9", "date": "1901-1913", "type": "x", "win": ACTA}]))
    r = subprocess.run([sys.executable, str(HERE / "gwt_trios.py"), "--json-in", str(out),
                        "--gedcom", str(ged), "--lugar", "Villaejemplo"],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "EN-GRAMPS" in r.stdout
    assert "NUEVO" not in r.stdout


def test_cli_sin_entrada_devuelve_2():
    r = subprocess.run([sys.executable, str(HERE / "gwt_trios.py")], capture_output=True, text=True)
    assert r.returncode == 2


def test_cli_sin_trios_devuelve_1(tmp_path):
    w = tmp_path / "w.txt"
    w.write_text("texto sin ninguna estructura aprovechable", encoding="utf-8")
    r = subprocess.run([sys.executable, str(HERE / "gwt_trios.py"), "--win", str(w)],
                       capture_output=True, text=True)
    assert r.returncode == 1


def test_cli_json_with_the_wrong_shape_or_broken_returns_2_without_a_traceback(tmp_path):
    for body in ('{"hits": [{"texto": "x"}]}', '[{"ark": "a"}]', '["texto"]', 'not json'):
        j = tmp_path / "h.json"
        j.write_text(body, encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE / "gwt_trios.py"), "--json-in", str(j)],
                           capture_output=True, text=True)
        assert r.returncode == 2, body
        assert "Traceback" not in r.stderr, body
    r = subprocess.run([sys.executable, str(HERE / "gwt_trios.py"), "--json-in", str(tmp_path / "missing.json")],
                       capture_output=True, text=True)
    assert r.returncode == 2


def test_accented_index_and_early_year():
    row = gwt_trios.trios_de_ventana("Párvula Julia de Pedro Sample y Ana Example de marzo de 1720", "", "", "")[0]
    assert row["persona"] == "Julia Sample Example"
    assert row["fecha"] == "1720-03"


def test_missing_window_or_unusable_gedcom_returns_2(tmp_path, capsys):
    path = tmp_path / "win"
    assert gwt_trios.main(["--win", str(path)]) == 2
    path.write_text(ACTA)
    ged = tmp_path / "tree.ged"
    args = ["--win", str(path), "--gedcom", str(ged)]
    assert gwt_trios.main(args) == 2
    ged.write_text("0 @S1@ SOUR\n1 NAME Library\n")
    assert gwt_trios.main(args) == 2
    ged.write_text("0 @I1@ INDI\n1 NAME //\n")
    assert gwt_trios.main(args) == 2
    assert not capsys.readouterr().out


def test_invalid_metadata_is_rejected_and_tabs_stay_in_one_cell(tmp_path, capsys):
    path = tmp_path / "hits.json"
    path.write_text(json.dumps([{"win": ACTA, "date": 1820}]))
    assert gwt_trios.main(["--json-in", str(path)]) == 2
    path.write_text(json.dumps([{"win": ACTA, "ark": "x\ty\nz"}]))
    assert gwt_trios.main(["--json-in", str(path)]) == 0
    assert [len(line.split("\t")) for line in capsys.readouterr().out.splitlines()] == [11, 11]


def test_month_abbreviation_can_be_a_given_name():
    rows = gwt_trios.trios_de_ventana("Mar Sample consorte de Luis Example de sept de 1710", "", "", "")
    assert rows[0]["persona"] == "Mar Sample"
    assert rows[0]["fecha"] == "1710-09"

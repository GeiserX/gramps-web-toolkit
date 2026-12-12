"""Tests for gwt-fiel. Every name here is invented."""
import subprocess
import sys
from pathlib import Path

import gwt_fiel

HERE = Path(__file__).resolve().parent
WIN = ("Como Cura propio de la Parroquial de Nuestra Senora del Ejemplo en treinta de Enero de mil "
       "novecientos once, mande dar sepultura eclesiastica al cadaver de Juliana Exemple Quarnel, hija de "
       "Pablo y Martina, que fallecio el dia anterior")


def _run(tmp_path, *args):
    w = tmp_path / "win.txt"
    w.write_text(WIN, encoding="utf-8")
    return subprocess.run([sys.executable, str(HERE / "gwt_fiel.py"), "--win", str(w), *args],
                          capture_output=True, text=True)


def test_norm_fold():
    assert gwt_fiel.norm("  Núñez   ágila ") == "NUNEZ AGILA"


def test_soportado_literal_y_reordenado():
    w = gwt_fiel.norm(WIN)
    assert gwt_fiel.soportado("Juliana Exemple Quarnel", w)
    assert gwt_fiel.soportado("Exemple Quarnel Juliana", w)  # reordenado: todas las palabras
    assert not gwt_fiel.soportado("Dolores Xigrel", w)


def test_palabras_cortas_no_bastan(tmp_path):
    r = _run(tmp_path, "--card", "madre=Ma")
    assert r.returncode == 1


def test_card_ok_y_deducido(tmp_path):
    r = _run(tmp_path, "--card", "nombre=Juliana Exemple Quarnel", "--card", "padre=Pablo",
             "--deducido", "fecha=30 enero 1911")
    assert r.returncode == 0
    assert "SOPORTADO" in r.stdout
    assert "DEDUCIDO" in r.stdout


def test_dato_inventado_rompe(tmp_path):
    r = _run(tmp_path, "--card", "nombre=Juliana Exemple Quarnel", "--card", "madre=Dolores Xigrel")
    assert r.returncode == 1
    assert "NO-SOPORTADO" in r.stdout


def test_sin_campos_devuelve_2(tmp_path):
    r = _run(tmp_path)
    assert r.returncode == 2


def test_whole_words_and_short_fragments():
    w = gwt_fiel.norm("Juliana, de Ma Quarnel")
    assert not gwt_fiel.soportado("Ana", w)
    assert not gwt_fiel.soportado("Ma", w)
    assert not gwt_fiel.soportado("de Ma", w)
    assert gwt_fiel.soportado("Quarnel Juliana", w)


def test_bad_deduction_is_an_input_error(tmp_path):
    assert _run(tmp_path, "--deducido", "missing-value").returncode == 2

"""Tests for gwt-ruta. Every name and address here is invented."""
import subprocess
import sys
from pathlib import Path

import gwt_ruta

HERE = Path(__file__).resolve().parent
TABLA = ("lugar\tdest\tvia\taccion\tnota\tfrom\tcc\n"
         "villaejemplo\tParroquia del Ejemplo\tparroquia\tenviar\tnota uno\tremitente@example.com\tcopia@example.com\n"
         "villaespera\tArchivo de la Espera\tarchivo\tacumular\tespera al archivero\t\t\n"
         "villacoste\tArchivo del Coste\tarchivo\trevisar\tconlleva pago\t\t\n"
         "villacerrada\tRegistro del Ejemplo\tregistro\tprohibido\tregla permanente\t\t\n")


def _run(tmp_path, *args):
    t = tmp_path / "routes.tsv"
    t.write_text(TABLA, encoding="utf-8")
    return subprocess.run([sys.executable, str(HERE / "gwt_ruta.py"), "--tabla", str(t), *args],
                          capture_output=True, text=True)


def test_norm_fold():
    assert gwt_ruta.norm("Víllaejemplo ") == "VILLAEJEMPLO"


def test_enviar_imprime_borrador(tmp_path):
    r = _run(tmp_path, "--lugar", "villaejemplo", "--nombre", "Fulano Exemple", "--fecha", "c. 1890",
             "--ref", "ark1")
    assert r.returncode == 0
    assert "Parroquia del Ejemplo" in r.stdout
    assert "remitente@example.com" in r.stdout
    assert "copia@example.com" in r.stdout
    assert "Fulano Exemple" in r.stdout


def test_acumular_no_envia(tmp_path):
    r = _run(tmp_path, "--lugar", "villaespera", "--nombre", "Fulano Exemple")
    assert r.returncode == 0
    assert "ACUMULAR" in r.stdout
    assert "Borrador" not in r.stdout


def test_revisar_pide_decision(tmp_path):
    r = _run(tmp_path, "--lugar", "villacoste", "--nombre", "Fulano Exemple")
    assert r.returncode == 0
    assert "REVISAR" in r.stdout


def test_prohibido_bloquea(tmp_path):
    r = _run(tmp_path, "--lugar", "villacerrada", "--nombre", "Fulano Exemple")
    assert r.returncode == 3
    assert "BLOQUEADO" in r.stdout


def test_lugar_desconocido(tmp_path):
    r = _run(tmp_path, "--lugar", "noloconozco", "--nombre", "Fulano Exemple")
    assert r.returncode == 2
    assert "SIN-RUTA" in r.stdout


def test_lugar_con_acentos(tmp_path):
    r = _run(tmp_path, "--lugar", "Víllaejemplo", "--nombre", "Fulano Exemple")
    assert r.returncode == 0


def test_conflicting_or_invalid_routes_never_enable_a_draft(tmp_path):
    path = tmp_path / 'routes.tsv'
    for row in ('Víllacerrada\tExample\tarchivo\tenviar', 'new\tExample\tarchivo\tenviarx',
                'new\t \tarchivo\tenviar'):
        path.write_text(TABLA + row + '\t\t\t\n', encoding='utf-8')
        place = 'villacerrada' if row.startswith('V') else 'new'
        result = subprocess.run([sys.executable, str(HERE / 'gwt_ruta.py'), '--tabla', str(path),
                                 '--lugar', place, '--nombre', 'Example'], capture_output=True, text=True)
        assert result.returncode == 2
        assert 'Borrador' not in result.stdout

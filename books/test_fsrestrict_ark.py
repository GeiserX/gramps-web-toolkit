import gwt_fsrestrict as F


def test_ark_is_noted_with_its_date_and_asked_before_opening(tmp_path, capsys):
    reg = ['--registro', str(tmp_path / 'fs.csv')]
    ark = 'ark:/61903/3:1:DEMO-AAAA'
    assert F.main(reg + ['--ark', ark]) == 0
    assert 'UNKNOWN' in capsys.readouterr().out
    assert F.main(reg + ['apuntar-ark', '--ark', ark, '--estado', 'restringido', '--comprobado-fecha', '2026-01-02']) == 0
    assert F.main(reg + ['--ark', '3:1:DEMO-AAAA']) == 1
    assert 'RESTRICTED\t2026-01-02' in capsys.readouterr().out
    assert F.main(reg + ['apuntar-ark', '--ark', ark, '--estado', 'quizas']) == 2

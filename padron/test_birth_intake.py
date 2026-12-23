import json

import pytest

from gwt_padron import main


HEADER = ('hogar', 'nombre', 'rol', 'edad', 'fecha_dia', 'fecha_mes', 'fecha_anio',
          'lugar_nacimiento', 'residencia', 'jurisdiccion')
MURCIA = ('num_familia','paraje','nombre','apellido1','apellido2','rol','edad',
          'fecha_dia','fecha_mes','fecha_anio','lugar_nacimiento','jurisdiccion')


def census(tmp_path, header, rows):
    file = tmp_path/'padron-inventado.tsv'
    file.write_text('\n'.join('\t'.join(row) for row in (header,*rows))+'\n',encoding='utf-8')
    return file


def run(tmp_path,capsys,header,rows,year='1886',flags=()):
    file=census(tmp_path,header,rows)
    before=file.read_bytes()
    rc=main([str(file),'--anio',year,'--json',*flags])
    out,err=capsys.readouterr()
    assert file.read_bytes()==before
    return rc,json.loads(out) if out else None,err


def members(result):
    return [r for home in result['hogares'] for r in home['miembros']]


@pytest.mark.parametrize('header', [HEADER,MURCIA])
def test_auto_emits_a_dated_search_at_ingestion_in_both_formats(tmp_path,capsys,header):
    row = (('1','Zorvalo Brineda','hijo','10','29','febrero','1872','Villa Quirell','Casa Almarzo','Distrito Almarzo')
           if header == HEADER else ('1','Caserío Almarzo','Zorvalo','Brineda','','hijo','10',
                                      '29','febrero','1872','Villa Quirell','Distrito Almarzo'))
    rc,data,err=run(tmp_path,capsys,header,[row]); assert (rc,err)==(0,'')
    person=members(data)[0]; plan=person['busqueda_actas']
    assert person['nacimiento']==[1871,1873]
    assert plan==dict(estado='buscar-y-cotejar',tipos=['nacimiento','bautismo'],
        aviso='fecha-y-edad-discrepan',lugar_nacimiento='Villa Quirell',cruce_local='sin-fichero-de-actas',ventanas=[
        dict(base='fecha-escrita',anios=[1871,1873],fecha='1872-02-29',precision='dia'),
        dict(base='edad-estimada',anios=[1875,1877])])


def test_only_supplied_precision_and_birthplace_are_used(tmp_path,capsys):
    rows=[('1','Quirell Zorvalo','hijo','9','','06','1877','','Casa Almarzo','Distrito Almarzo'),
          ('2','Brineda Zorvalo','hijo','','','','1860','','Casa Almarzo','Distrito Almarzo'),
          ('3','Almarzo Zorvalo','hijo','8','29','febrero','1877','','Casa Almarzo','Distrito Almarzo')]
    rc,data,err=run(tmp_path,capsys,HEADER,rows); assert (rc,err)==(0,'')
    a,b,c=[r['busqueda_actas'] for r in members(data)]
    assert a['estado']=='confirmar-lugar-de-busqueda' and 'lugar_nacimiento' not in a
    assert a['ventanas']==[dict(base='fecha-escrita',anios=[1876,1878],fecha='1877-06',precision='mes')]
    assert b['ventanas']==[dict(base='fecha-escrita',anios=[1859,1861],fecha='1860',precision='anio')]
    assert c['aviso']=='fecha-escrita-invalida' and c['ventanas']==[dict(base='edad-estimada',anios=[1877,1879])]


def test_local_cross_uses_both_windows_without_marking_the_act_done(tmp_path,capsys):
    cards=tmp_path/'actas-inventadas.tsv'
    cards.write_text('card\ttype\tgiven\tdate_iso\nA\tbautismo\tZorvalo\t1872-03-04\n'
        'B\tnacimiento\tZorvalo\t1876-01-02\nC\tnacimiento\tZorvalo\t1874-01-01\n'
        'D\tmuerte\tZorvalo\t1872-03-01\n',encoding='utf-8')
    row=('1','Zorvalo Brineda','hijo','10','29','2','1872','Villa Quirell','','')
    rc,data,err=run(tmp_path,capsys,HEADER,[row],flags=('--cards',str(cards))); assert (rc,err)==(0,'')
    person=members(data)[0]; plan=person['busqueda_actas']
    assert [x['card'] for x in person['candidatos']]==['A','B']
    assert (plan['estado'],plan['cruce_local'])==('buscar-y-cotejar','pistas-por-cotejar')
    path=census(tmp_path,HEADER,[row]); assert main([str(path),'--anio','1886','--cards',str(cards)])==0
    out,err=capsys.readouterr(); assert not err
    assert '-> fecha escrita: 1872-02-29 | ventana de búsqueda: 1871-1873' in out
    assert '-> nac. 1871-1873' not in out and 'alternativa por edad: 1875-1877' in out
    assert 'buscar y cotejar nacimiento y bautismo en Villa Quirell' in out


def test_recent_or_unnamed_rows_do_not_offer_target(tmp_path,capsys):
    row=('1','Zorvalo Brineda','hijo','3','7','julio','2019','Villa Quirell','','')
    rc,data,err=run(tmp_path,capsys,HEADER,[row],year='2022'); assert (rc,err)==(0,'')
    person=members(data)[0]; plan=person['busqueda_actas']
    assert plan=={'estado':'requiere-cotejo-previo','fecha_escrita':{'valor':'2019-07-07','precision':'dia'}}
    assert person['candidatos']==[]
    row=('1','','hijo','3','','','','Villa Quirell','','')
    rc,data,err=run(tmp_path,capsys,HEADER,[row]); assert (rc,err)==(0,'')
    assert members(data)[0]['busqueda_actas']=={'estado':'requiere-cotejo-previo'}


def test_duplicate_date_headers_stop_before_emitting_any_plan(tmp_path,capsys):
    row=('1','Zorvalo Brineda','hijo','5','','','1880','Villa Quirell','','','1879')
    assert run(tmp_path,capsys,HEADER+('fecha_anio',),[row])==(2,None,'gwt-padron: invalid TSV\n')


def test_seguir_still_considers_estimated_window_but_not_gap(tmp_path,capsys):
    row=('1','Zorvalo Brineda','hijo','10','29','2','1872','Villa Quirell','','')
    path=census(tmp_path,HEADER,[row]); args=['seguir',str(path),'--anio','1886','--nombre','Zorvalo','--nacido-esperado']
    assert main(args+['1876'])==0
    out,err=capsys.readouterr(); assert not err
    assert 'ventana compatible: 1875-1877 (base: edad estimada) | fecha escrita: 1872-02-29' in out
    assert 'ventana compatible: 1871-1873' not in out
    assert main(args+['1872'])==0
    out,err=capsys.readouterr(); assert not err
    assert 'ventana compatible: 1871-1873 (base: fecha escrita) | fecha escrita: 1872-02-29' in out
    assert main(args+['1874'])==1; assert capsys.readouterr()==('','')


def test_a_future_written_year_does_not_override_a_plausible_age(tmp_path,capsys):
    row=('1','Zorvalo Brineda','hijo','8','','','1887','Villa Quirell','','')
    rc,data,err=run(tmp_path,capsys,HEADER,[row]); assert (rc,err)==(0,'')
    plan=members(data)[0]['busqueda_actas']
    assert plan['aviso']=='fecha-escrita-invalida'
    assert plan['ventanas']==[dict(base='edad-estimada',anios=[1877,1879])]


@pytest.mark.parametrize('place', ['?', '---', '¿Villa Quirell?', 'no consta', '[ilegible]',
                                   'ídem', 'Ídem fila anterior', 's/d', 'S. D.', 'Igual que arriba'])
def test_uncertain_place_is_not_routed(tmp_path,capsys,place):
    row=('1','Zorvalo Brineda','hijo','8','19','2','1878',place,'Casa Almarzo','Distrito Almarzo')
    rc,data,err=run(tmp_path,capsys,HEADER,[row]); assert (rc,err)==(0,'')
    plan=members(data)[0]['busqueda_actas']
    assert plan['estado']=='confirmar-lugar-de-busqueda' and 'lugar_nacimiento' not in plan
    assert plan['ventanas'][0]['fecha']=='1878-02-19'
    path=census(tmp_path,HEADER,[row]); assert main([str(path),'--anio','1886'])==0
    out,err=capsys.readouterr(); assert not err
    assert 'siguiente: confirmar lugar de nacimiento antes de buscar' in out
    assert f'en {place}' not in out and ' | buscar' not in out


def test_real_toponym_is_not_confused_with_a_marker(tmp_path,capsys):
    place='Villa Quirell (Paraje Almarzo)'
    row=('1','Zorvalo Brineda','hijo','8','19','2','1878',place,'Casa Almarzo','Distrito Almarzo')
    rc,data,err=run(tmp_path,capsys,HEADER,[row]); assert (rc,err)==(0,'')
    plan=members(data)[0]['busqueda_actas']
    assert plan['estado']=='buscar-y-cotejar' and plan['lugar_nacimiento']==place

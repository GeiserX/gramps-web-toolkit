"""Fictional offline records, no names or references from a real tree."""
import copy
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from gwt_check import wedding_baptism as W


def person(nombre=None, origen=None, padre=None, madre=None):
    return dict(nombre=nombre,origen=origen,padre=padre,madre=madre)


def place(libro='LM-1', folio='059v', asiento='2'):
    return dict(archivo='ARCH-FICTICIO',parroquia='VILLAZUL',libro=libro,folio=folio,asiento=asiento)


def fixture():
    return dict(schema_version=1,
                objetivos=[dict(id='Q1',adulto='Zorvalo Almarzó',conyuge='Quirell Brineda',rol='novio',
                                nombres_bautismales_cotejados=['Zorvalo'])],
                bodas=[dict(id='M1-A',asiento=place(),fecha='1827-06-12',
                            novio=person('Zorvalo Almarzo','ORIGEN-A','Padre Almarzo','Madre Ejemplo'),
                            novia=person('Quirell Brineda')),
                       dict(id='M1-B',asiento=place(),fecha='1827-06-12',
                            novio=person('Zorvalo Almarzo'),
                            novia=person('Quirell Brineda','ORIGEN-B','Aurelio Brineda','Liria Ejemplo'))],
                bautismos=[dict(id='B1',asiento=place('LB-1','032r','1'),fecha='1798-09-14',
                                persona=person('Zorvalo','ORIGEN-A','Padre Almarzo','Madre Ejemplo'))])


def first(data):
    return W.cross(data)['resultados'][0]


def test_two_faces_one_marriage_and_distinct_source_baptism():
    data=fixture()
    report=W.cross(data); result=report['resultados'][0]
    assert report['requiere_cotejo_del_original'] and report['confirma_filiacion'] is False
    assert result['estado']=='candidato_pendiente_de_original' and result['cruces_compatibles']==1
    row,=result['bodas']; b,=row['bautismos']
    assert row['boda_indice']['fichas']==['M1-A','M1-B'] and b['fichas']==['B1']
    assert row['conyuge_coincide'] and b['coinciden']==['origen','padre','madre']
    assert row['boda_indice']['asiento']['folio']=='059v' and b['asiento']['folio']=='032r'
    assert row['diana_bautismo']=={'origen_declarado':'ORIGEN-A','anterior_a':'1827-06-12','requiere_localizar_fuente':True}
    assert not any(n in json.dumps(report) for n in ('Zorvalo','Quirell','Brineda','Padre Almarzo','Madre Ejemplo'))


def test_one_coordinate_different_event_remains_distinct():
    data=fixture()
    for field,value in dict(archivo='ARCH-OTRO',parroquia='VILLAOTRA',libro='LM-2',folio='057v',asiento='3').items():
        case=copy.deepcopy(data)
        case['bodas'][1]['asiento'][field]=value
        out=first(case)
        assert len(out['bodas'])==2 and out['estado']=='ambiguo'
        assert all(len(r['boda_indice']['fichas'])==1 for r in out['bodas'])


def test_face_contradiction_cannot_be_silently_overwritten():
    for field, value in [('nombre','Zorvalo Villazul'),('madre','Otra Madre'),('origen','ORIGEN-X')]:
        data=fixture(); data['bodas'][1]['novio'][field]=value
        row,=first(data)['bodas']
        assert row['estado']=='caras_de_boda_en_conflicto' and row['campos']==['novio.'+field]
        assert row['bautismos']==[]
    data=fixture(); data['bodas'][1]['fecha']='1827-06-13'
    row,=first(data)['bodas']; assert row['campos']==['fecha']


def test_spouse_separates_same_name_marriages():
    for value, state in [('Otra Brineda','conyuge_incompatible'),(None,'falta_conyuge')]:
        data=fixture()
        for row in data['bodas']:
            row['novia']['nombre']=value
        result=first(data); wedding,=result['bodas']
        assert wedding['estado']==state and not wedding['bautismos'] and not result['cruces_compatibles']


def test_two_consistent_baptisms_mean_ambiguity_not_selection():
    data=fixture(); new=copy.deepcopy(data['bautismos'][0]); new['id']='B2'; new['asiento']['folio']='033r'
    data['bautismos'].append(new)
    result=first(data)
    assert result['estado']=='ambiguo' and result['cruces_compatibles']==2


def test_origin_both_parents_and_chronology_are_each_required():
    for field, other in [('origen','ORIGEN-OTRO'),('padre','Padre Otro'),('madre','Madre Otra')]:
        data=fixture(); data['bautismos'][0]['persona'][field]=other
        b,=first(data)['bodas'][0]['bautismos']
        assert b['estado']=='discrepancia' and b['diferencias']==[field]
        data['bautismos'][0]['persona'][field]=None
        b,=first(data)['bodas'][0]['bautismos']
        assert b['estado']=='faltan_datos' and b['faltan']==[field]
    data=fixture(); data['bautismos'][0]['fecha']='1827-06-12'
    assert first(data)['bodas'][0]['bautismos'][0]['diferencias']==['cronologia']


def test_no_access_claim_when_no_baptism_or_reading():
    data=fixture(); data['bautismos']=[]
    result=first(data); wedding,=result['bodas']
    assert result['cruces_compatibles']==0 and wedding['estado']=='bautismo_no_aportado'
    assert wedding['diana_bautismo']['requiere_localizar_fuente'] is True
    assert not wedding['bautismos']


def test_earlier_generation_is_a_separate_target_not_a_parent_assignment():
    data=fixture(); new=dict(id='M2',asiento=place('LM-0','004r','2'),fecha='1791-11-27',
                        novio=person('Aurelio Brineda','ORIGEN-B'),novia=person('Liria Ejemplo','ORIGEN-B'))
    data['bodas'].append(new)
    data['objetivos'].append(dict(id='Q2',adulto='Aurelio Brineda',conyuge='Liria Ejemplo',rol='novio',nombres_bautismales_cotejados=[]))
    a,b=W.cross(data)['resultados']
    assert a['estado']=='candidato_pendiente_de_original' and len(a['bodas'])==1
    assert b['cruces_compatibles']==0 and b['bodas'][0]['boda_indice']['fichas']==['M2']


def test_no_name_variant_guessed_while_explicit_baptism_name_is_accepted():
    data=fixture(); data['objetivos'][0]['nombres_bautismales_cotejados']=[]
    assert first(data)['bodas'][0]['estado']=='bautismo_no_aportado'
    data['objetivos'][0]['nombres_bautismales_cotejados']=['Zorvalo']
    assert first(data)['cruces_compatibles']==1
    data['bautismos'][0]['persona']['nombre']='Zorbalo'
    assert first(data)['bodas'][0]['estado']=='bautismo_no_aportado'


def test_duplicate_invalid_json_never_emits_partial_results():
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/'no-mostrar.json'
        duplicate = json.dumps(fixture()).replace('{', '{"schema_version": 1,', 1)
        for raw in (duplicate, '{bad:', json.dumps(dict(fixture(),schema_version=True)),
                    json.dumps(dict(fixture(), **{'campo_no_admitido': 'valor privado'}))):
            p.write_text(raw)
            out,err=io.StringIO(),io.StringIO()
            with redirect_stdout(out),redirect_stderr(err):
                assert W.run(SimpleNamespace(lote=p))==2
            assert out.getvalue()=='' and err.getvalue()=='gwt-check cruza-boda-bautismo: lote privado no válido\n'


def test_cli_read_only_input():
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/'inventado.json'; data=fixture(); raw=json.dumps(data).encode()
        p.write_bytes(raw); p.chmod(0o444)
        child = subprocess.run([sys.executable,'-m','gwt_check','cruza-boda-bautismo',str(p)],
                               capture_output=True,check=True)
        assert not child.stderr and json.loads(child.stdout)==W.cross(data) and p.read_bytes()==raw


def test_bride_uses_her_own_origin_and_parents_not_the_grooms():
    data=fixture()
    obj=data['objetivos'][0]
    obj.update(adulto='Quirell Brineda',conyuge='Zorvalo Almarzo',rol='novia',nombres_bautismales_cotejados=[])
    data['bautismos'][0]['persona']=person('Quirell Brineda','ORIGEN-B','Aurelio Brineda','Liria Ejemplo')
    hit=first(data)
    assert hit['cruces_compatibles']==1 and hit['estado']=='candidato_pendiente_de_original'
    data['bautismos'][0]['persona']['padre']='Padre Almarzo'
    assert first(data)['bodas'][0]['bautismos'][0]['diferencias']==['padre']


def test_conflicting_baptism_transcriptions_are_held():
    data=fixture()
    second=copy.deepcopy(data['bautismos'][0]); second['id']='B2'
    data['bautismos'].append(second)
    assert first(data)['cruces_compatibles']==1
    second['persona']['padre']='Padre Distinto'
    b,=first(data)['bodas'][0]['bautismos']
    assert b['estado']=='fichas_bautismales_en_conflicto' and b['campos']==['persona.padre']


def test_unnamed_spouse_with_corroborating_origin_and_parents_is_a_competing_marriage():
    data=fixture()
    other=copy.deepcopy(data['bodas'][0]); other['id']='M2-sin-nombre'; other['asiento']['asiento']='3'
    other['novio']['nombre']=None
    data['bodas'].append(other)
    hit=first(data)
    assert hit['estado']=='ambiguo' and hit['cruces_compatibles']==1
    one,two=hit['bodas']
    assert one['boda_indice']['fichas']==['M1-A','M1-B']
    assert two['estado']=='nombre_contrayente_no_transcrito'
    assert two['boda_indice']['fichas']==['M2-sin-nombre'] and not two['bautismos']
    baseline=copy.deepcopy(data)
    for f,v in [('origen','PARROQUIA-OTRA'),('padre','Padre Otro'),('madre','Madre Otra')]:
        edited=copy.deepcopy(baseline); edited['bodas'][-1]['novio'][f]=v
        assert first(edited)['estado']=='candidato_pendiente_de_original'
        assert len(first(edited)['bodas'])==1
    data['bodas'][-1]['novia']['nombre']='Otro Cónyuge'
    assert first(data)['estado']=='candidato_pendiente_de_original'


def test_unnamed_earlier_baptism_with_corroborating_origin_and_parents_is_competitor():
    data=fixture()
    other=copy.deepcopy(data['bautismos'][0]); other['id']='B2-sin-nombre'; other['asiento']['asiento']='2'
    other['persona']['nombre']=None
    data['bautismos'].append(other)
    hit=first(data)
    assert hit['estado']=='ambiguo' and hit['cruces_compatibles']==1
    b1,b2=hit['bodas'][0]['bautismos']
    assert b1['estado']=='compatible_pendiente_de_original'
    assert b2['estado']=='nombre_bautismal_no_transcrito' and b2['fichas']==['B2-sin-nombre']
    assert b2['faltan']==['nombre'] and b2['coinciden']==['origen','padre','madre']
    baseline=copy.deepcopy(data)
    for f,v in [('origen','PARROQUIA-OTRA'),('padre','Padre Otro'),('madre','Madre Otra')]:
        edited=copy.deepcopy(baseline); edited['bautismos'][-1]['persona'][f]=v
        assert first(edited)['estado']=='candidato_pendiente_de_original'
        assert len(first(edited)['bodas'][0]['bautismos'])==1
    data['bautismos'][-1]['fecha']='1827-06-12'
    assert first(data)['estado']=='candidato_pendiente_de_original'

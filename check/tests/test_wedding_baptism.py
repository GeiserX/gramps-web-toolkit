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

import pytest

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
    assert first(data)['cruces_compatibles']==0
    data['objetivos'][0]['nombres_bautismales_cotejados']=['Zorvalo']
    assert first(data)['cruces_compatibles']==1
    data['bautismos'][0]['persona']['nombre']='Zorbalo'
    assert first(data)['cruces_compatibles']==0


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
            assert out.getvalue()=='' and err.getvalue().startswith('gwt-check cruza-boda-bautismo: lote no válido: ')
            assert 'privado' not in err.getvalue() and 'campo_no_admitido' not in err.getvalue()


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


def rival(data, folio='033r', fecha='1801-02-03', **changes):
    """A second baptism of the same family: a child given the name of an earlier one."""
    new=copy.deepcopy(data['bautismos'][0]); new.update(id='B2',fecha=fecha); new['asiento']['folio']=folio
    new['persona'].update(changes); data['bautismos'].append(new)
    return data


def baptism_state(data, ref='B1'):
    return next(b for w in first(data)['bodas'] for b in w['bautismos'] if b['fichas']==[ref])


@pytest.mark.parametrize('madre', ['M. Ejemplo','Mª Ejemplo','Mdre. Ejemplo','Madre','Ejemplo','Madre de la Ejemplo','Madre? Ejemplo',
                                   'Mad[re] Ejemplo','Madre Ej...','Madre Ejenplo','M Ejemplo','Madreejemplo'])
def test_a_shorter_or_doubtful_parent_name_never_rules_out_a_competitor(madre):
    data=rival(fixture(),madre=madre)
    hit=first(data); b=baptism_state(data,'B2')
    assert hit['estado']=='ambiguo' and hit['cruces_compatibles']==1
    assert b['estado']=='faltan_datos' and b['dudosos']==['madre'] and b['diferencias']==[]
    data=fixture(); data['bodas'][0]['novio']['madre']=madre
    assert first(data)['cruces_compatibles']==0 and baptism_state(data)['dudosos']==['madre']


@pytest.mark.parametrize('madre', ['Madre Ejemplo.','Màdrê  Ejemplö','MADRE-EJEMPLO','Madre’Ejemplo',"Madre'Ejemplo"])
def test_accents_and_punctuation_do_not_make_another_name(madre):
    assert first(rival(fixture(),madre=madre))['cruces_compatibles']==2
    data=rival(fixture(),folio='032r',fecha='1798-09-14',madre=madre)
    assert first(data)['estado']=='candidato_pendiente_de_original', 'two cards of one act are not in conflict'


@pytest.mark.parametrize('madre', ['M. Ejemplo','M Ejemplo','Mª Ejemplo','Fca. Ejemplo','Madre E.','Mª'])
def test_the_same_abbreviation_twice_is_not_a_match(madre):
    data=fixture()
    data['bodas'][0]['novio']['madre']=data['bautismos'][0]['persona']['madre']=madre
    assert first(data)['cruces_compatibles']==0 and baptism_state(data)['dudosos']==['madre']


def test_the_same_full_name_twice_matches_with_a_conjunction_or_a_final_stop():
    for madre in ('Madre Ejemplo y Brineda','Madre Ejemplo.'):
        data=fixture()
        data['bodas'][0]['novio']['madre']=data['bautismos'][0]['persona']['madre']=madre
        assert first(data)['cruces_compatibles']==1


def test_enye_is_not_n_but_does_not_prove_another_family():
    data=fixture(); data['bodas'][0]['novio']['madre']='Madre Peña'
    assert W._name('Peña')!=W._name('Pena') and W._name('Pen\u0303a')==W._name('peña')
    data['bautismos'][0]['persona']['madre']='Madre Pena'
    assert baptism_state(data)['dudosos']==['madre']


def test_a_doubtful_baptism_name_is_not_a_match():
    data=fixture(); data['bautismos'][0]['persona']['nombre']='Zorvalo?'
    b=baptism_state(data)
    assert b['estado']=='faltan_datos' and b['dudosos']==['nombre']


@pytest.mark.parametrize('nombre', ['Zorvalo José','Zorbalo','Zorvalo Almarzo Ejemplo','Z.'])
def test_a_close_baptism_name_in_the_same_family_stays_visible_and_competes(nombre):
    data=fixture(); data['bautismos'][0]['persona']['nombre']=nombre
    assert first(data)['estado']=='sin_cruce_suficiente' and baptism_state(data)['estado']=='nombre_bautismal_dudoso'
    data=rival(fixture(),nombre=nombre,padre='Padre')
    assert first(data)['estado']=='ambiguo' and baptism_state(data,'B2')['dudosos']==['padre']
    for changes in (dict(origen='ORIGEN-X'),dict(padre='Otro'),dict(madre=None)):
        assert len(first(rival(fixture(),nombre=nombre,**changes))['bodas'][0]['bautismos'])==1
    assert len(first(rival(fixture(),nombre=nombre,fecha='1827-06-12'))['bodas'][0]['bautismos'])==1


def test_a_sibling_is_listed_without_competing():
    data=rival(fixture(),nombre='Quintila')
    assert first(data)['estado']=='candidato_pendiente_de_original'
    assert baptism_state(data,'B2')['estado']=='nombre_bautismal_distinto'
    data['bautismos'][1]['persona']['padre']='Padre'
    assert len(first(data)['bodas'][0]['bautismos'])==1, 'another name needs both parents in full'


def test_a_close_name_in_another_marriage_stays_visible_and_competes():
    for side,value,state in [('novio','Zorvalo','nombre_contrayente_distinto'),
                             ('novio','Quinto Almarzo','nombre_contrayente_distinto'),
                             ('novia','Quirell','conyuge_dudoso')]:
        data=fixture(); other=copy.deepcopy(data['bodas'][0]); other['id']='M2'; other['asiento']['asiento']='3'
        other[side]['nombre']=value; data['bodas'].append(other)
        hit=first(data)
        assert hit['estado']=='ambiguo' and [w['estado'] for w in hit['bodas']]==['cruce_realizado',state]
    other['novio']=person('Zorvalo'); other['novia']['nombre']='Quirell Brineda'
    assert first(data)['estado']=='ambiguo', 'a close name beside the same spouse needs no parents'
    other['novia']['nombre']='Q. Brineda'
    assert first(data)['estado']=='ambiguo', 'two doubtful names are not another marriage'
    other['novia']['nombre']='Quirell Brineda'
    other['novio']=person('Quinto Almarzo','ORIGEN-A','Otro','Madre Ejemplo')
    assert len(first(data)['bodas'])==1


def second_marriage(data, adult, spouse, **changes):
    other=copy.deepcopy(data['bodas'][0]); other['id']='M2'; other['asiento']['asiento']='3'
    other['novio'].update(nombre=adult,**changes); other['novia']['nombre']=spouse
    data['bodas'].append(other)
    return first(data)


def test_a_doubtful_or_missing_adult_competes_even_when_the_spouse_is_not_named():
    for adult,state in [('Z. Almarzo','nombre_contrayente_distinto'),(None,'nombre_contrayente_no_transcrito')]:
        hit=second_marriage(fixture(),adult,None)
        assert hit['estado']=='ambiguo' and hit['bodas'][1]['estado']==state
    assert hit['bodas'][1]['campos_faltan']==['nombre','conyuge']
    for adult,spouse,changes in [('Quinto Almarzo',None,{}),(None,None,dict(padre='Otro')),('Z. Almarzo','Otra Mas',{})]:
        hit=second_marriage(fixture(),adult,spouse,**changes)
        assert hit['estado']=='candidato_pendiente_de_original' and len(hit['bodas'])==1


def test_an_unnamed_adult_never_lists_a_doubtful_field_as_agreeing():
    row=second_marriage(fixture(),None,'Quirell',padre='Padre')['bodas'][1]
    assert (row['campos_coinciden'],row['campos_faltan'],row['campos_dudosos'])==(
        ['origen','madre'],['nombre'],['conyuge','padre'])


def test_cards_in_conflict_compete():
    data=rival(fixture()); third=copy.deepcopy(data['bautismos'][1]); third['id']='B3'
    third['persona']['madre']='Otra Madre'; data['bautismos'].append(third)
    assert first(data)['estado']=='ambiguo' and first(data)['cruces_compatibles']==1
    data=fixture(); second_marriage(data,'Zorvalo Almarzo','Quirell Brineda')
    data['bodas'].append(copy.deepcopy(data['bodas'][-1])); data['bodas'][-1]['id']='M3'
    data['bodas'][-1]['novio']['madre']='Otra Madre'
    assert first(data)['estado']=='ambiguo' and first(data)['cruces_compatibles']==1


def test_a_baptism_in_conflict_does_not_vouch_for_another_marriage():
    data=rival(fixture(),padre='Otro Padre'); third=copy.deepcopy(data['bautismos'][1]); third['id']='B3'
    third['persona']['padre']='Tercer Padre'; data['bautismos'].append(third)
    assert len(second_marriage(data,'Quinto','Quirell Brineda',padre='Otro Padre')['bodas'])==1


def test_an_abbreviation_starts_with_the_letter_of_the_full_word():
    data=fixture(); data['bautismos'][0]['persona']['madre']='Dre. Ejemplo'
    assert baptism_state(data)['diferencias']==['madre']


def test_a_partial_date_is_accepted_and_never_passes_for_a_known_order():
    for baptism,wedding,missing,different in [
            ('1798','1827-06-12',[],[]),('1798-09','1827',[],[]),(None,'1827-06-12',['fecha'],[]),('1798',None,['fecha'],[]),
            ('1828','1827',[],['cronologia']),('1827','1827',[],['edad_inverosimil']),('1827-07','1827-06-12',[],['cronologia']),
            ('1813','1827-06-12',[],[]),('1736','1827-06-12',[],[]),('1814','1827',[],['edad_inverosimil'])]:
        data=fixture(); data['bautismos'][0]['fecha']=baptism
        for row in data['bodas']:
            row['fecha']=wedding
        b=baptism_state(data)
        assert (b['faltan'],b['diferencias'])==(missing,different), (baptism,wedding)
        assert first(data)['cruces_compatibles']==(not missing and not different)


def test_the_target_bound_is_the_last_day_a_partial_wedding_date_allows():
    data=fixture()
    for written,bound in [('1827','1827-12-31'),('1828-02','1828-02-29'),(None,None)]:
        for row in data['bodas']:
            row['fecha']=written
        assert first(data)['bodas'][0]['diana_bautismo']['anterior_a']==bound


def test_two_faces_conflict_only_when_no_day_fits_both_dates():
    data=fixture(); data['bodas'][1]['fecha']='1827'
    assert first(data)['bodas'][0]['diana_bautismo']['anterior_a']=='1827-06-12'
    data['bodas'][1]['fecha']=None
    assert first(data)['cruces_compatibles']==1
    data['bodas'][1]['fecha']='1828'
    assert first(data)['bodas'][0]['campos']==['fecha']


@pytest.mark.parametrize('fecha,counts', [('1813-06-12',1),('1813-06-13',0),('1736-06-13',1),('1736-06-12',0),('1677-01-01',0)])
def test_an_implausible_age_is_shown_and_never_counts_or_competes(fecha,counts):
    data=fixture(); data['bautismos'][0]['fecha']=fecha
    assert first(data)['cruces_compatibles']==counts
    assert baptism_state(data)['diferencias']==([] if counts else ['edad_inverosimil'])
    assert first(rival(fixture(),fecha=fecha))['estado']==('ambiguo' if counts else 'candidato_pendiente_de_original')


def test_an_implausible_age_with_a_close_name_is_shown_without_competing():
    for nombre in ('Zorbalo',None):
        data=rival(fixture(),nombre=nombre,fecha='1813-06-13')
        assert first(data)['estado']=='candidato_pendiente_de_original'
        b=baptism_state(data,'B2')
        assert b['estado']=='discrepancia' and b['diferencias']==['edad_inverosimil']


def test_an_impossible_baptism_does_not_make_another_marriage_compete():
    data=rival(fixture(),fecha='1677-01-01',padre='Otro Padre')
    other=copy.deepcopy(data['bodas'][0]); other['id']='M2'; other['asiento']['asiento']='3'
    other['novio']=person('Quinto','ORIGEN-A','Otro Padre','Madre Ejemplo'); data['bodas'].append(other)
    assert first(data)['estado']=='candidato_pendiente_de_original'
    data['bautismos'][1]['fecha']='1797'
    assert first(data)['estado']=='ambiguo'


def test_a_repeated_key_is_refused_where_it_stands():
    raw=json.dumps(fixture()).replace('"fecha": "1798-09-14"','"fecha": "1798-09-14", "fecha": "1798"')
    with pytest.raises(W.BatchError,match='^bautismos, fila 1: clave JSON repetida$'):
        W.cross(json.loads(raw,object_pairs_hook=W._pairs))


def test_rows_without_a_full_locator_are_accepted_and_never_joined():
    for field in ('libro','folio','asiento'):
        data=fixture()
        for row in data['bodas']:
            row['asiento'][field]=None
        weddings=first(data)['bodas']
        assert [w['boda_indice']['fichas'] for w in weddings]==[['M1-A'],['M1-B']]
        assert weddings[0]['boda_indice']['asiento'][field] is None
    data=fixture(); data['bautismos'][0]['asiento'].update(libro=None,folio=None,asiento=None)
    assert first(data)['estado']=='candidato_pendiente_de_original'
    assert first(rival(data,folio=None))['cruces_compatibles']==2


def refusal(data):
    with pytest.raises(W.BatchError) as e:
        W.cross(data)
    return str(e.value)


def test_a_refusal_says_where_and_never_shows_the_value():
    for path,value,where in [(('bautismos',0,'fecha'),'14-9-1798','bautismos, fila 1, fecha: '),
                             (('bautismos',0,'fecha'),'1798-02-30','bautismos, fila 1, fecha: '),
                             (('bautismos',0,'fecha'),'1798-00-14','bautismos, fila 1, fecha: '),
                             (('bautismos',0,'fecha'),'1798-09-00','bautismos, fila 1, fecha: '),
                             (('bodas',1,'asiento','folio'),'188 V','bodas, fila 2, asiento, folio: '),
                             (('bodas',1,'asiento','archivo'),None,'bodas, fila 2, asiento, archivo: '),
                             (('bodas',0,'novia','madre'),'Zz\x07','bodas, fila 1, novia, madre: '),
                             (('bodas',1,'id'),'M1-A','bodas, fila 2: '),
                             (('objetivos',0,'conyuge'),None,'objetivos, fila 1, conyuge: '),
                             (('objetivos',0,'rol'),'padrino','objetivos, fila 1, rol: ')]:
        data=fixture(); spot=data
        for step in path[:-1]:
            spot=spot[step]
        spot[path[-1]]=value
        said=refusal(data)
        assert said.startswith(where), said
        assert value is None or value not in said
    data=fixture(); data['objetivos']*=2
    assert refusal(data).startswith('objetivos, fila 2')


def test_documented_limits_are_the_last_accepted_size():
    def sized(name,n):
        data=fixture(); rows=data[name]
        data[name]=[dict(copy.deepcopy(rows[0]),id=f'R{i}') for i in range(n)]
        return data
    for name,limit in [('bodas',1200),('bautismos',1200),('objetivos',50)]:
        W.cross(sized(name,limit))
        assert refusal(sized(name,limit+1))==f'{name}: se espera una lista de {limit} filas como máximo'
    data=fixture(); data['objetivos'][0]['nombres_bautismales_cotejados']=['Zorvalo']*20
    W.cross(data)
    data['objetivos'][0]['nombres_bautismales_cotejados'].append('Zorvalo')
    assert 'nombres_bautismales_cotejados' in refusal(data)
    data=fixture(); base=data['bautismos'][0]
    data['bautismos']=[dict(base,id=f'B{i}',asiento=dict(base['asiento'],asiento=str(i))) for i in range(601)]
    assert 'demasiadas alternativas' in refusal(data)
    def marriages(n):
        data=fixture(); base=data['bodas'][0]; data['bautismos']=[]
        data['bodas']=[dict(base,id=f'M{i}',asiento=dict(base['asiento'],asiento=str(i))) for i in range(n)]
        return data
    assert len(first(marriages(300))['bodas'])==300
    assert 'demasiadas alternativas' in refusal(marriages(301))


def test_file_problems_are_told_apart_and_a_bom_is_accepted(tmp_path, capsys):
    good=json.dumps(fixture(),ensure_ascii=False)
    padded=good+' '*(W.LIMIT-len(good.encode()))
    p=tmp_path/'lote.json'
    for raw,said in [(good.encode('utf-8-sig'),None),(padded.encode(),None),(padded.encode()+b' ','512 KiB'),
                     (good.encode('latin-1'),'UTF-8'),(b'{\n"a":}','línea 2'),(b'['*200000,'JSON'),(None,'leer')]:
        p.unlink(missing_ok=True)
        if raw is not None:
            p.write_bytes(raw)
        assert W.run(SimpleNamespace(lote=p))==(2 if said else 0)
        out,err=capsys.readouterr()
        assert (said in err and not out) if said else (out and not err)


def test_the_example_in_the_manual_gives_the_documented_result():
    page=(Path(__file__).resolve().parents[2]/'docs'/'check.md').read_text(encoding='utf-8')
    section=page.split('(`cruza-boda-bautismo`)',1)[1]
    batch,result=(json.loads(block.split('```',1)[0]) for block in section.split('```json\n')[1:3])
    assert W.cross(batch)['resultados']==[result]


def test_name_normalizing_to_no_words_is_refused():
    data=fixture()
    data['objetivos'][0]['adulto']='\uff9e'
    assert refusal(data).startswith('objetivos, fila 1, adulto: ')
    data2=fixture()
    data2['bodas'][0]['novio']['nombre']='\uff9e'
    assert refusal(data2).startswith('bodas, fila 1, novio, nombre: ')


def test_unpunctuated_initial_after_first_word_stays_doubtful_while_conjunction_stays_full():
    data=fixture()
    for b in data['bodas']:
        b['novio']['madre']='Madre E'
    data['bautismos'][0]['persona']['madre']='Madre E'
    assert baptism_state(data)['estado']=='faltan_datos'
    assert 'madre' in baptism_state(data)['dudosos']
    # Conjunction y/e/i between full words stays full (compatible)
    data2=fixture()
    for b in data2['bodas']:
        b['novio']['madre']='Madre Ejemplo y Brineda'
    data2['bautismos'][0]['persona']['madre']='Madre Ejemplo y Brineda'
    assert baptism_state(data2)['estado']=='compatible_pendiente_de_original'


def test_conflicting_baptism_cards_with_impossible_age_do_not_compete():
    data=rival(fixture(), fecha='1677-01-01', madre='Madre Ejemplo')
    card2=copy.deepcopy(data['bautismos'][1])
    card2['id']='B2-B'; card2['persona']['madre']='Otra Madre'
    data['bautismos'].append(card2)
    res=first(data)
    assert res['estado']=='candidato_pendiente_de_original'
    assert any(b['estado']=='fichas_bautismales_en_conflicto' for b in res['bodas'][0]['bautismos'])
    # When a conflicting card has a plausible date, it still competes (ambiguo)
    data['bautismos'][1]['fecha']='1805-01-01'; data['bautismos'][2]['fecha']='1805-01-01'
    assert first(data)['estado']=='ambiguo'

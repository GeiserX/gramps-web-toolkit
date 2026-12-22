"""Offline CLI regressions for conflicts spanning questions and global holds."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from gwt_check import selftest as S

CUT = '2026-12-22T08:30:00Z'
ROOT = Path(__file__).resolve().parents[1]


def _fixture(folder):
    tree = S.clean_tree()
    for p in tree['people']:
        p['primary_name']['first_name'] = 'Zorvalo'
        p['primary_name']['surname_list'][0]['surname'] = 'Almarzo'
    dump = folder/'inventado.json'
    dump.write_text(json.dumps({'objects':tree}))
    dump.chmod(0o444)
    original = dump.read_bytes()
    act = dict(source='S0001',unit='tomoSintetico',locator='folioInventado',entry='asientoA',kind='matrimonio')
    def case(n, person, document):
        return dict(key=f'Q{n}',subject=person,kind='missing_parent',disposition='admitted',privacy_cleared=True,
                    bridge_basis=None,options=[dict(act=document,role='own_original',access='open_verified')])
    base = dict(dump_sha256=hashlib.sha256(original).hexdigest(),raiz='I0001',
                personas=[p['gramps_id'] for p in tree['people']],lecturas=[],
                casos=[case(1,'I0002',act),case(2,'I0003',act),case(3,'I0004',dict(act,entry='asientoB'))])
    def cli(mode='classic', **changes):
        manifest = folder/'lote-inventado.json'
        obj = dict(base, **changes)
        args = [sys.executable,'-m','gwt_check','ficha',str(dump),'--raiz','I0001','--auditoria',str(manifest)]
        if mode in ('certified','aggregate'):
            opts = [dict(caso=f'Q{i}',coordinacion='vigente_admitida',custodia='cotejada',ambito='directo_cotejado',
                         opcion=1,reserva='libre_cotejada') for i in range(1,4)]
            obj.update(pase_doble=dict(corte_utc=CUT,casos=opts))
            args += ['--volcado-autorizado','--corte-utc',CUT,
                     '--cola-cotejada' if mode=='certified' else '--auditoria-agregada']
        manifest.write_text(json.dumps(obj))
        before = manifest.read_bytes()
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        env['PYTHONPATH'] = os.pathsep.join(filter(None,[str(ROOT),env.get('PYTHONPATH')]))
        p = subprocess.run(args,env=env,capture_output=True,check=False)
        assert p.returncode==0 and not p.stderr,(p.returncode,p.stderr)
        assert (dump.read_bytes(),manifest.read_bytes())==(original,before)
        return json.loads(p.stdout)
    return base,cli


def _jobs(out):
    return [[q['caso'] for q in j['preguntas']] for j in out['cola']]


def test_access_conflict_between_questions_holds_entire_exact_record():
    with tempfile.TemporaryDirectory() as d:
        base,cli=_fixture(Path(d))
        for mode in ('certified','classic'):
            assert _jobs(cli(mode))==[['Q1','Q2'],['Q3']]
            for state in ('blocked','unknown'):
                options = base['casos'][1]['options']
                alternate = dict(base['casos'][1],options=[dict(options[0],access=state)])
                for cases in ([base['casos'][0],alternate,base['casos'][2]],
                              [alternate,base['casos'][0],base['casos'][2]]):
                    out=cli(mode,casos=cases)
                    assert _jobs(out)==[['Q3']]
                    assert {r['caso']:r['motivo'] for r in out['retenidas']}=={
                        'Q1':'acceso_en_conflicto_entre_preguntas','Q2':'acceso_en_conflicto_entre_preguntas'}
                    assert all(s not in json.dumps(out) for s in ('folioInventado','asientoA','asientoB'))
        agg=cli('aggregate',casos=[base['casos'][0],alternate,base['casos'][2]])
        assert agg['cola']['preguntas_en_cola']==1 and agg['cola']['preguntas_retenidas']==2
        assert 'retenidas' not in agg and 'personas' not in agg


def test_global_unattributed_issue_blocks_classic_without_changing_coverage():
    with tempfile.TemporaryDirectory() as d:
        base,cli=_fixture(Path(d))
        classic,certified,aggregate=(cli(mode) for mode in ('classic','certified','aggregate'))
        blind=dict(clave='incidencia-global',personas=[],motivo='sin_enlace_verificado')
        changes=dict(evidencias_por_conciliar=[blind])
        for mode in ('classic','certified'):
            out=cli(mode,**changes)
            assert _jobs(out)==[]
            scope=out['cola_estado'] if mode=='classic' else out['resumen']['estado']
            assert scope=='bloqueada_por_incertidumbre_global'
            assert {r['caso']:r['motivo'] for r in out['retenidas']}=={
                q:'conciliar_evidencia_fuera_del_volcado' for q in ('Q1','Q2','Q3')}
            if mode=='classic':
                assert out['cola_no_operativa'] is True
                assert out['personas']==classic['personas'] and out['parejas']==classic['parejas']
        assert classic['cola_estado']=='criba_no_cotejada' and classic['cola_no_operativa'] is True
        after=cli('aggregate',**changes)
        assert after['cobertura']==aggregate['cobertura']
        assert after['cola']['estado']=='bloqueada_por_incertidumbre_global'
        # A known seat with no named person is a scoped issue, not a global hold.
        scoped=dict(blind,acta=base['casos'][0]['options'][0]['act'])
        out=cli(evidencias_por_conciliar=[scoped])
        assert _jobs(out)==[['Q3']] and out['cola_estado']=='criba_no_cotejada'

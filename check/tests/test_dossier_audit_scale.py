import copy, gzip, hashlib, json, os, statistics, subprocess, sys, tempfile, time
from pathlib import Path
from contextlib import redirect_stdout, redirect_stderr
import io
from types import SimpleNamespace
from gwt_check.cli import main as toolkit_main
from gwt_check import selftest as S

CHECK_PATH = str(Path(__file__).resolve().parents[1])

def invoke_local(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = toolkit_main(argv[3:])
        except SystemExit as ex:
            code = ex.code
    return SimpleNamespace(returncode=code, stdout=out.getvalue().encode(), stderr=err.getvalue().encode())


def main(benchmark=False):
    with tempfile.TemporaryDirectory() as work:
        work=Path(work)
        dump=work/'inventado.json.gz'; evidence=work/'revisiones.json'; manifest=work/'auditoria.json'
        data=S.clean_tree()
        ids=[f'I{i:04d}' for i in range(1,858)]+['I0998','I0999']
        for i in range(9,858):
            pid=f'I{i:04d}'
            p=S._new_person(data,pid,'Zorvalo','Almarzo',birth=(1830,1,1))
            p['event_ref_list'][0]['ref']=f'hE{i:04d}'
            data['events'][-1].update(handle=f'hE{i:04d}',gramps_id=f'E{i:04d}')
            # Avoid collision with synthetic death/marriage IDs.
            if i in (101,102,201,202,203):
                p['event_ref_list'][0]['ref']=f'hE{1000+i:04d}'
                data['events'][-1].update(handle=f'hE{1000+i:04d}',gramps_id=f'E{1000+i:04d}')
            if i in (40,50,60):
                p['private']=True
        for p in data['people']:
            p['primary_name']['first_name']='Zorvalo'
            p['primary_name']['surname_list'][0]['surname']='Almarzo'
        def e(i): return S._get(data,'events',i)
        for eid in ('E0002','E0003','E0201','E0202'): e(eid)['citation_list']=['hC0002']
        # Two distinct births for one person, one indexed and one uncited; neither can hide the other.
        data['events'].append(dict(e('E0002'),handle='hE9002',gramps_id='E9002',citation_list=[]))
        data['people'][1]['event_ref_list'].append(S._ref('hE9002',role='Primary'))
        dump.write_bytes(gzip.compress(json.dumps({'objects':data}).encode(),mtime=0))
        raw=dump.read_bytes(); digest=hashlib.sha256(raw).hexdigest()
        reviews=[dict(evento=i,cita=c,nivel=n) for i,c,n in [('E0001','C0001','original_cotejado'),
                 ('E0002','C0002','indice'),('E0201','C0002','indice'),('E0202','C0002','pista')]]
        evidence.write_text(json.dumps(dict(dump_sha256=digest,revisiones=reviews)))
        a=dict(source='S0001',unit='libro1',locator='v001',entry='acta4',kind='matrimonio')
        b=dict(a,entry='acta5'); prior=dict(a,entry='acta6'); c=dict(a,entry='acta7')
        def case(k,p,act,*,access='open_verified',kind='missing_parent',disposition='admitted',privacy=True):
            return dict(key=k,subject=p,kind=kind,disposition=disposition,privacy_cleared=privacy,bridge_basis=None,
                        options=[] if not act else [dict(act=act,role='own_original',access=access)])
        cases=[case('a1','I0002',a),case('a2','I0003',a),case('b','I0004',b),
               case('bloqueada','I0006',c,access='blocked'),case('anterior','I0001',prior),
               case('pendiente_cotejo','I0005',prior),case('colateral','I0008',b),
               case('sin_prueba','I0007',None,disposition='insufficient'),case('opaca','I0040',c),
               case('aviso','I0002',dict(a,entry='acta8'),kind='warning')]
        m=dict(dump_sha256=digest,raiz='I0001',personas=ids,casos=cases,
               lecturas=[dict(case='anterior',act=prior,status='found')],
               evidencias_por_conciliar=[dict(clave='r-post',personas=['I0003'],motivo='posterior_al_volcado',acta=c),
                   dict(clave='r-deshash',personas=[],motivo='manifiesto_de_otro_volcado',acta=c)])
        manifest.write_text(json.dumps(m))
        for p in (dump,evidence,manifest): p.chmod(0o444)
        base=[sys.executable,'-m','gwt_check','ficha',str(dump),'--raiz','I0001','--evidencia',str(evidence)]
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=CHECK_PATH)
        def cli(args,code=0):
            argv=base+args
            result=subprocess.run(argv,env=env,capture_output=True) if benchmark else invoke_local(argv)
            assert result.returncode==code,(result.returncode,result.stderr[:250])
            return json.loads(result.stdout) if result.stdout else result.stderr.decode()
        def chunks():
            return [r for i in range(0,len(ids),100) for r in cli(
                [x for p in ids[i:i+100] for x in ('--persona',p)])['personas']]
        def audit(): return cli(['--auditoria',str(manifest)])
        baseline=chunks(); out=audit(); people=out['personas']; totals=out['totales']
        assert [(r['id'],r['estado']) for r in baseline]==[(r['id'],r['estado']) for r in people]
        assert set(totals['estados_documentales'])=={'pista','indice','original_cotejado','no_verificada','sin_cita','sin_evento'}
        assert totals['seleccionadas']==859 and totals['disponibles']==854 and totals['no_disponibles']==5
        family={f['id']:f for f in out['parejas']}
        for row, projected in zip(baseline,people):
            if row['estado']=='disponible':
                assert row['documentos']==projected['documentos_propios']
                for f in row['familias']:
                    canon=family[f['id']]
                    assert row['id'] in canon['fichas'] and canon['matrimonio']==f['documentos']['matrimonio']
        assert len(family)==3 and family['F0001']['fichas']==['I0002','I0003']
        assert [r['estado'] for r in people[1]['documentos_propios']['nacimiento']]==['indice','sin_cita']
        groups=[[c['caso'] for c in r['preguntas']] for r in out['cola']]
        assert groups==[['a1','a2'],['b'],['aviso']]
        assert {h['caso']:h['motivo'] for h in out['retenidas']}=={
              'anterior':'review_existing_reading','bloqueada':'acceso_en_conflicto_entre_preguntas',
              'colateral':'sin_alcance_directo_confirmado','opaca':'ficha_no_disponible',
              'pendiente_cotejo':'cotejar_lectura_previa_del_mismo_asiento','sin_prueba':'insufficient_evidence'}
        assert sorted(k for g in groups for k in g)==sorted(['a1','a2','b','aviso'])
        assert totals['preguntas_en_cola']+totals['preguntas_retenidas']==totals['preguntas_recibidas']==10
        assert out['evidencia_exacta_aportada'] and out['evidencias_por_conciliar']['total']==2
        assert out['evidencias_por_conciliar']['fichas_afectadas']==1
        assert people[2]['documentos_propios']['nacimiento']==[dict(evento='E0003',estado='no_verificada')]
        packed=json.dumps(out,ensure_ascii=False)
        assert all(x not in packed for x in ('Zorvalo','Almarzo','Villaejemplo','acta-0001.jpg','acta4','folio 1'))
        times=[[],[]]
        for i in range(6 if benchmark else 1):
            for j in ([0,1] if i%2==0 else [1,0]):
                start=time.perf_counter()
                actual=(chunks,audit)[j]()
                times[j].append(time.perf_counter()-start)
                assert actual==(baseline,out)[j]
        input_bytes={p:p.read_bytes() for p in (dump,evidence,manifest)}
        alt=work/'mal.json'
        for change in ({'dump_sha256':'0'*64},{'raiz':'I0002'},{'personas':ids+[ids[0]]},
                       {'casos':cases+[cases[0]]},{'casos':[dict(cases[0],subject='I9876')]},
                       {'lecturas':[dict(case='fuera',act=a,status='found')]},
                       {'lecturas':[dict(case='a1',act=b,status='found')]},
                       {'casos':[dict(cases[0],options=[dict(act=dict(a,entry='texto libre privado'),role='own_original',access='open_verified')])]}):
            alt.write_text(json.dumps({**m,**change}))
            assert cli(['--auditoria',str(alt)],2)=='gwt-check ficha: selección, volcado o evidencia no válidos\n'
        alt.write_text(json.dumps({**m,'evidencias_por_conciliar':[
            dict(clave='otro',personas=[],motivo='posterior_al_volcado',acta=a),
            dict(clave='sin-cota',personas=['I0004'],motivo='sin_enlace_verificado')]}))
        external_hold=cli(['--auditoria',str(alt)])
        assert [r['caso'] for r in external_hold['retenidas'] if r['motivo']=='conciliar_evidencia_fuera_del_volcado']==['a1','a2','b']
        assert 'acta4' not in json.dumps(external_hold)
        alt.write_text(json.dumps({**m,'casos':[],'lecturas':[]}))
        assert cli(['--auditoria',str(alt)])['cola']==[]
        alt.write_text(json.dumps({**m,'personas':['I0998'],'casos':[],'lecturas':[],
                                   'evidencias_por_conciliar':[]}))
        assert cli(['--auditoria',str(alt)],1)['totales']['no_disponibles']==1
        assert all(p.read_bytes()==v for p,v in input_bytes.items())
        evidence.chmod(0o644)
        evidence.write_text(json.dumps(dict(dump_sha256='0'*64,revisiones=reviews)))
        assert cli(['--auditoria',str(manifest)],2)=='gwt-check ficha: selección, volcado o evidencia no válidos\n'
        child=subprocess.run(base[:-2]+['--auditoria',str(manifest)],env=env,capture_output=True,check=True)
        without=json.loads(child.stdout)
        assert not without['evidencia_exacta_aportada'] and without['totales']['estados_documentales']['original_cotejado']==0
        assert without['evidencias_por_conciliar']==out['evidencias_por_conciliar']
        before,after=map(statistics.median,times)
        print(json.dumps(dict(totales=totals,regresiones_entrada=9,pares_alternados=6 if benchmark else 1,
            mediana_lotes_100_s=before,mediana_auditoria_s=after,veces=before/after,bytes_volcado=len(raw),
            muestras_segundos=times,lecturas_originales=0,guardas_arbol=0,solo_ficticio=True),indent=2))

def test_offline_audit_contract():
    main()


if __name__ == '__main__':
    main(benchmark=True)

import copy, hashlib, json, os, statistics, subprocess, sys, tempfile, time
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
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder); dump=tmp/'volcado.json'; manifest=tmp/'lote.json'; ev=tmp/'cotejos.json'
        d=S.clean_tree(); selected=['I%04d'%i for i in range(1,860)]
        d['people'][0]['private']=True
        d['people'][1]['private']=True
        d['families'][0]['private']=True
        for i,p in enumerate(d['people'],1):
            p['primary_name']['first_name']='Zorvalo'
            p['primary_name']['surname_list'][0]['surname']='Almarzo'
        for i in range(9,859):
            p=S._new_person(d,'I%04d'%i,'Zorvalo','Almarzo')
            if i<=799:
                p['private']=True
            elif i>=843:
                # Seventeen visible cards total, including the six original public fixtures.
                if i>=847:
                    e=S._base('E%04d'%(2000+i),type='Birth',date=S._date(1800),citation_list=[])
                    d['events'].append(e); p['event_ref_list']=[S._ref(e['handle'],role='Primary')]
        d['people'][-1]['private']=None
        # An off-roster person and event cannot change denominators.
        S._new_person(d,'I9900','Quirell','Brineda',birth=(1810,1,1))
        for event in d['events']:
            if event['gramps_id']=='E0001': event['private']=True
        dump.write_text(json.dumps({'objects':d})); digest=hashlib.sha256(dump.read_bytes()).hexdigest()
        ev_data=dict(dump_sha256=digest,revisiones=[dict(evento='E0001',cita='C0001',nivel='original_cotejado')])
        ev.write_text(json.dumps(ev_data))
        a=dict(source='S0001',unit='cota',locator='v1',entry='acta8',kind='matrimonio')
        def case(number,subject,entry='acta8',kind='missing_parent',open=True,privacy=True):
            return dict(key='Q'+str(number),subject=subject,kind=kind,disposition='admitted',privacy_cleared=privacy,bridge_basis=None,
                        options=[dict(act=dict(a,entry=entry),role='own_original',access='open_verified' if open else 'blocked')])
        cases=[case(1,'I0003'),case(2,'I0004'),case(3,'I0005','acta9'),case(4,'I0008','acta10'),
               case(5,'I0006','acta11'),case(6,'I0005','acta12',kind='warning'),
               case(7,'I0007','acta13'),case(8,'I0003','acta11'),case(9,'I0859','acta14'),
               case(10,'I0003','acta15'),case(11,'I0004','acta16',open=False),
               case(12,'I0003','acta17'),case(13,'I0003','acta17'),case(14,'I0002','acta18')]
        def review(n,scope='directo_cotejado',res='libre_cotejada'):
            return dict(caso='Q'+str(n),coordinacion='vigente_admitida',custodia='cotejada',ambito=scope,opcion=1,reserva=res)
        cut='2026-12-22T08:30:00Z'
        evidence_pending=[dict(clave='posterior',personas=['I0003'],motivo='posterior_al_volcado',acta=dict(a,entry='acta15'))]
        m=dict(dump_sha256=digest,raiz='I0001',personas=selected,casos=cases,
               lecturas=[dict(case='Q5',act=dict(a,entry='acta11'),status='found')],evidencias_por_conciliar=evidence_pending)
        pass_data=dict(corte_utc=cut,casos=[review(i,scope='vinculo_por_probar' if i==4 else 'directo_cotejado',
                       res='reservada' if i==12 else 'libre_cotejada') for i in range(1,15) if i!=7])
        base=[sys.executable,'-m','gwt_check','ficha',str(dump),'--raiz','I0001','--auditoria',str(manifest)]
        counts=['--auditoria-agregada','--volcado-autorizado']; queue=['--cola-cotejada','--volcado-autorizado']
        stamp=['--corte-utc',cut]; evidence=['--evidencia',str(ev)]
        def run(args=(),code=0):
            argv=base+list(args)
            result=subprocess.run(argv,capture_output=True,env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=CHECK_PATH)) if benchmark else invoke_local(argv)
            assert result.returncode==code,(result.returncode,result.stderr[:250])
            if code==2:
                assert not result.stdout and result.stderr.decode().endswith('invalid selection, dump or evidence\n')
                return None
            return json.loads(result.stdout)
        original=dump.read_bytes(); dump.chmod(0o444)
        manifest.write_text(json.dumps(m)); classic=run()
        assert classic['totales']['no_disponibles']==842
        assert not classic['cola']
        assert run(counts)['cola']=={'estado':'no_cotejada','preguntas_recibidas':14}
        run(['--auditoria-agregada'],2)
        run(['--volcado-autorizado'],2)
        manifest.write_text(json.dumps(dict(m,pase_doble=pass_data)))
        out=run(counts+stamp+evidence); roster=out['cobertura']['poblacion']; es=out['cobertura']['por_tipo']
        assert roster==dict(personas_en_denominador=857,familias_en_denominador=3,padron=859,
                            no_resueltas_en_el_volcado=2,parejas_con_reciprocidad_indeterminada=0)
        assert es['nacimiento']['estados']['original_cotejado']==1
        assert es['nacimiento']['evento_registrado']==19
        assert out['evidencia_por_conciliar']==dict(total=1,por_motivo={'posterior_al_volcado':1},fichas_afectadas=1)
        packed=json.dumps(out)
        assert all(s not in packed for s in ('I0001','I0002','I0859','Q1','Zorvalo','Almarzo','acta8','F0001','E0001','S0001','posterior"'))
        no_evidence=run(counts+stamp)
        assert not no_evidence['evidencia_exacta_aportada'] and no_evidence['cobertura']['por_tipo']['nacimiento']['estados']['original_cotejado']==0
        q=run(queue+stamp)
        assert [[r['caso'] for r in a['preguntas']] for a in q['cola']]==[['Q1','Q2'],['Q3'],['Q6']]
        reasons={r['caso']:r['motivo'] for r in q['retenidas']}
        assert reasons=={'Q4':'alcance_no_cotejado_como_directo','Q5':'conciliar_lectura_previa','Q7':'sin_doble_cotejo',
                         'Q8':'conciliar_lectura_previa','Q9':'retencion_previa_o_ficha_indeterminada',
                         'Q10':'conciliar_evidencia_fuera_del_volcado','Q11':'acceso_no_cotejado',
                         'Q12':'reserva_no_disponible','Q13':'reserva_no_disponible','Q14':'ficha_no_disponible'}
        assert out['cola']==q['resumen'] and q['resumen']['preguntas_en_cola']+len(reasons)==14
        assert all(s not in json.dumps(q) for s in ('I0002','Zorvalo','acta8','S0001'))
        run(['--auditoria-agregada'],2); run(counts,2); run(counts+['--corte-utc','2026-12-22T08:30:01Z'],2)
        for bad in (dict(pass_data,casos=[review(1),review(1)]),dict(pass_data,casos=[review(99)]),
                    dict(pass_data,casos=[dict(review(1),opcion=True)]),dict(pass_data,casos=[dict(review(1),custodia='pendiente')])):
            manifest.write_text(json.dumps(dict(m,pase_doble=bad)))
            run(queue+stamp,2)
        manifest.write_text(json.dumps(dict(m,pase_doble=pass_data)))
        historical='b'*64
        decoupled=dict(m,desfases_cobertura=[dict(manifiesto_sha256=historical,volcado_historico_sha256='a'*64)])
        manifest.write_text(json.dumps(dict(decoupled,pase_doble=pass_data)))
        absent=run(queue+stamp)
        assert absent['resumen']['estado']=='pendiente_cotejo_historial' and not absent['cola']
        scoped=dict(pass_data,casos=[dict(r,historial_sin_solape=[historical]) for r in pass_data['casos']])
        manifest.write_text(json.dumps(dict(decoupled,pase_doble=scoped)))
        cleared=run(queue+stamp)
        assert cleared==q
        counts_v3=run(counts+stamp+evidence)
        assert counts_v3['desfases_historicos_de_cobertura']==1
        assert counts_v3['cobertura']==out['cobertura'] and historical not in json.dumps(counts_v3)
        blind=dict(clave='incertidumbre-global',personas=[],motivo='sin_enlace_verificado')
        manifest.write_text(json.dumps(dict(decoupled,pase_doble=scoped,evidencias_por_conciliar=[blind])))
        blocked=run(queue+stamp)
        assert blocked['resumen']['estado']=='bloqueada_por_incertidumbre_global' and not blocked['cola']
        contradiction=copy.deepcopy(m)
        contradiction['casos'][2]['options'].append(dict(contradiction['casos'][2]['options'][0],access='blocked'))
        manifest.write_text(json.dumps(dict(contradiction,pase_doble=pass_data)))
        assert {r['caso']:r['motivo'] for r in run(queue+stamp)['retenidas']}.get('Q3')=='acceso_no_cotejado'
        for bad in (dict(decoupled,pase_doble=dict(scoped,casos=[dict(scoped['casos'][0],historial_sin_solape=['c'*64])])),
                    dict(decoupled,pase_doble=scoped,desfases_cobertura=[dict(manifiesto_sha256=historical,volcado_historico_sha256=digest)])):
            manifest.write_text(json.dumps(bad))
            run(queue+stamp,2)
        manifest.write_text(json.dumps(dict(m,pase_doble=pass_data)))
        readbacks={p:p.read_bytes() for p in (dump,ev,manifest)}
        times=[]
        for _ in range(8 if benchmark else 1):
            start=time.perf_counter(); assert run(counts+stamp+evidence)==out; times.append(time.perf_counter()-start)
        assert dump.read_bytes()==original and all(p.read_bytes()==b for p,b in readbacks.items())
        print(json.dumps({'casos_sinteticos':14,'seleccionadas':859,'no_disponibles_en_ficha':842,
            'personas_en_agregados':857,'sin_resolver':2,'preguntas_en_cola':4,'asientos':3,'retenidas':10,
            'mediana_agregada_s':statistics.median(times),'regresiones_rechazo':9,
            'lecturas_originales':0,'guardas_arbol':0},indent=2))

def test_offline_audit_contract():
    main()


if __name__ == '__main__':
    main(benchmark=True)

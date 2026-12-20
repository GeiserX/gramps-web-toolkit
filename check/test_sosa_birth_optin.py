import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from gwt_check.compare import ahnentafel, compare_ahnentafel
from gwt_check.tree import BadInput, Tree, TYPES


def tree(*, adopted_first=True, compete=False, partial=False, omit_father_reciprocal=False):
    data={k:[] for k in TYPES}
    order=['a','b'] if adopted_first else ['b','a']
    if compete:
        order.append('c')
    data['people']=[dict(handle='p1',gramps_id='I1',parent_family_list=order),
                    dict(handle='p2',gramps_id='I2',family_list=['a']),
                    dict(handle='p3',gramps_id='I3',family_list=[] if omit_father_reciprocal else ['b'],parent_family_list=['d']),
                    dict(handle='p4',gramps_id='I4',family_list=['b']),dict(handle='p5',gramps_id='I5',family_list=['c']),
                    dict(handle='p6',gramps_id='I6',family_list=['d'])]
    family=lambda h,f,child,relation,m=None:dict(handle=h,gramps_id='F'+h,father_handle=f,mother_handle=m,
                                                child_ref_list=[dict(ref=child,frel=relation,mrel='Birth')])
    data['families']=[family('a','p2','p1','Adopted'),family('b','p3','p1','Birth',m='p4'),family('d','p6','p3','Birth')]
    if compete:
        data['families'].append(family('c','p5','p1','Birth'))
    return Tree(data,partial=partial)


class ConservativeSosaTest(unittest.TestCase):
    def test_legacy_unchanged_and_optin_invariant_to_adoptive_order(self):
        a,b=tree(),tree(adopted_first=False)
        self.assertEqual(ahnentafel(a,'I1')[2],'p2')
        self.assertEqual(ahnentafel(b,'I1')[2],'p3')
        for t in (a,b):
            self.assertEqual(ahnentafel(t,'I1',birth_conservative=True),{1:'p1',2:'p3',3:'p4',4:'p6'})
        self.assertFalse(compare_ahnentafel(a,b,'I1',birth_conservative=True)[0])

    def test_competing_side_and_descendants_do_not_create_false_losses(self):
        a,b=tree(),tree(compete=True)
        for first,second in ((a,b),(b,a)):
            findings,report=compare_ahnentafel(first,second,'I1',birth_conservative=True)
            self.assertFalse(findings)
            self.assertEqual(report['blocked_sosa_due_to_competing_birth'],[2])
            self.assertFalse(report['new numbers'])
        self.assertEqual(ahnentafel(b,'I1',birth_conservative=True),{1:'p1',3:'p4'})

    def test_missing_reciprocal_not_assigned_and_partial_refused(self):
        self.assertEqual(ahnentafel(tree(omit_father_reciprocal=True),'I1',birth_conservative=True),{1:'p1',3:'p4'})
        with self.assertRaises(BadInput):
            ahnentafel(tree(partial=True),'I1',birth_conservative=True)

    def test_cli_reports_partial_when_competing_side_hides_numbers(self):
        def dump(dest, source):
            dest.write_text(json.dumps({kind:list(rows.values()) for kind,rows in source.objs.items()}))
        def run(*options):
            return subprocess.run([sys.executable,'-m','gwt_check.cli','check',str(new),
                                   '--root','I1','--since',str(old),'--baseline',str(new),*options],
                                  cwd=Path(__file__).resolve().parent,capture_output=True,text=True)
        with tempfile.TemporaryDirectory() as temp:
            old,new=Path(temp)/'old.json',Path(temp)/'new.json'
            dump(old,tree()); dump(new,tree(compete=True))
            output=run('--birth-conservative')
            self.assertEqual(output.returncode,0,output.stderr+output.stdout)
            self.assertIn('Ahnentafel incomplete: competing Birth parents at Sosa 2',output.stdout)
            self.assertIn('branches were not compared; this does not show a loss',output.stdout)
            self.assertIn('PARTIAL: 0 new finding(s)',output.stdout)
            self.assertNotIn('OK: 0 new finding(s)',output.stdout)
            json_run=run('--birth-conservative','--json','-')
            self.assertEqual(json.loads(json_run.stdout)['ahnentafel']['blocked_sosa_due_to_competing_birth'],[2])
            legacy=run()
            self.assertNotIn('Ahnentafel policy:',legacy.stdout)
            self.assertNotIn('PARTIAL:',legacy.stdout)

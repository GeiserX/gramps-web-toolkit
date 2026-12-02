import unittest
from gwt_connections import check
def P(h,g,f,s): return dict(handle=h,gramps_id=g,primary_name=dict(first_name=f,surname_list=[dict(surname=s)]))
D=dict(ppl=[P('a','P1','Marco','T'),P('b','I1','Luis','T'),P('c','I2','Ana','L'),P('d','I3','Juan','X'),P('e','I4','Juan','X')],
 fam=[dict(gramps_id='F1',father_handle='b',mother_handle='c',child_ref_list=[dict(ref='a',citation_list=[])])])
class T(unittest.TestCase):
    def test(self):
        r=check(D,'P1')
        self.assertEqual(r['unlinked'],2); self.assertEqual(r['unsourced_links'],1)
        self.assertEqual(r['homonym_groups'],1); self.assertEqual(r['ancestor_gaps_by_generation'],{1:2})
if __name__=='__main__': unittest.main()

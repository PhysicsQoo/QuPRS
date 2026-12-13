import unittest
from pivot_replay import slots
def row(step,id_,chosen,width,arity,fill):
    return f'PIVOT_CANDIDATE step={step} id={id_} chosen={str(chosen).lower()} width={width} arity={arity} fill={fill}'
class SelectorTest(unittest.TestCase):
    def test_width_before_arity_then_step(self):
        trace='\n'.join([row(0,8,True,6,2,4),row(0,7,False,7,50,4),row(0,6,False,6,4,4),
                         row(1,4,True,6,2,0),row(1,9,False,6,3,0)])
        self.assertEqual([d['new'] for d in slots(trace)],[6,9])
    def test_width_near_when_no_equal(self):
        trace='\n'.join([row(0,8,True,6,2,4),row(0,7,False,7,50,4)])
        self.assertEqual(list(slots(trace))[0]['new_width'],7)
    def test_no_synthetic_choice(self):
        self.assertEqual(list(slots(row(0,8,True,6,2,4))),[])
if __name__=='__main__':unittest.main()

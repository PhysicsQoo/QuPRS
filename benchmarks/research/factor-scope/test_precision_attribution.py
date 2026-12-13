import unittest
from decimal import Decimal
import mpmath as mp
from precision_analyze import gpmc,raw,delta,ampl_bounds
from dense_reference import value,coherence
class AttributionTest(unittest.TestCase):
    def test_exponent_does_not_split_complex_components(self):
        self.assertEqual(gpmc('c s exact double prec-sci -1e-13-9.5e+2i'), (Decimal('-1e-13'),Decimal('-950')))
        self.assertEqual(gpmc('c s exact double prec-sci -2e-5i'),(Decimal(0),Decimal('-2e-5')))
    def test_multiplicity_bound_and_gate_decimal(self):
        with mp.workdps(80):
            self.assertEqual(value('0.10000000000000000000000000000001'),mp.mpf('0.10000000000000000000000000000001'))
            self.assertEqual(value('(pi/2)-pi/3'),mp.pi/2-mp.pi/3)
        a,n,k=ampl_bounds('p cnf 1 0\nc p weight 1 0 -1 0\n',2)
        self.assertEqual((n,k),(1,1))
        self.assertLessEqual(Decimal(a[0]),2); self.assertGreaterEqual(Decimal(a[1]),2)
    def test_absolute_is_not_relative_or_normalized_error(self):
        x=raw('real=0.00000001 imag=0.00000002'); y=(Decimal(0),Decimal('2e-8'))
        self.assertEqual(delta(x,y),Decimal('1e-8'))
        self.assertEqual(delta(x,y)/Decimal(2)**62,Decimal('1e-8')/(Decimal(2)**62))
    def test_trace_phase_orientation(self):
        a=[[mp.mpc(1),0],[0,mp.mpc(1)]]
        b=[[mp.j,0],[0,mp.j]]
        self.assertEqual(coherence(a,b),mp.j)
        self.assertEqual(coherence(b,a),-mp.j)
if __name__=='__main__':unittest.main()

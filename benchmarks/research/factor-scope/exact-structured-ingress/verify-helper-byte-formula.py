from itertools import product
D=(1,9,10,99,100,999,1000,4096)
def fmt(c):
    return ' '.join(map(str,c))+' 0\n'
def measure(g):
    return sum(len(fmt(c).encode('ascii')) for c in g)
def digits(n):return len(str(abs(n)))
def byte_cost(z,a,b,kind):
    dz,da,db=map(digits,(z,a,b))
    return 3*dz+2*da+2*db+17 if kind=='and' else 4*(dz+da+db)+26
pairs=0
for z,a,b,sa,sb in product(D,D,D,(-1,1),(-1,1)):
    if len({z,a,b})!=3:continue
    a*=sa;b*=sb
    assert byte_cost(z,a,b,'and')==measure([(-z,a),(-z,b),(z,-a,-b)])
    assert byte_cost(z,a,b,'xor')==measure([(-a,-b,-z),(a,b,-z),(a,-b,z),(-a,b,z)])
    pairs+=2
print(f'{pairs} independent literal serialization checks')

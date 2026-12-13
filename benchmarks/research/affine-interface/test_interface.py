from interface import simplify,extract
from itertools import product
# CNF: helper z=x XOR y; sibling condition x OR w survives.
xor={(1,2,-3),(-1,-2,-3),(1,-2,3),(-1,2,3)}
cl={tuple(sorted(x,key=abs)) for x in xor|{(1,4)}}
orig=lambda cs,x:all(any(bool(x[abs(l)-1])==(l>0) for l in c) for c in cs)
for partial in [set(),{(-4,)},{(3,)}]:
    src=cl|partial
    out,units=simplify(src)
    packets,other=extract(out)
    for x in product(range(2),repeat=4):
        new=all(x[j-1]==v for j,v in units.items()) and orig(other,x) and all(sum(x[j-1] for j in s)%2==b for s,b in packets.items())
        assert new==orig(src,x),(partial,x)
    assert len(packets)==1 and len(next(iter(packets)))==(2 if partial else 3)
# Dropping an incomplete XOR packet must be rejected.
cl.discard((1,2,-3));p,o=extract(cl);assert not p and o==cl
print('48 exact assignment checks, plus incomplete packet rejection')

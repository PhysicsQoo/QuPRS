use rug::{float::Special, Assign, Float};

// Exact replacement for one partial product only. Finite inputs are
// required: 0*Inf and 0*NaN must take the MPFR baseline path.
pub fn partial(out: &mut Float, x: &Float, y: &Float, known_zero: bool) {
    if known_zero {
        out.assign(if x.is_sign_negative() ^ y.is_sign_negative() {
            Special::NegZero
        } else {
            Special::Zero
        });
    } else {
        out.assign(x * y);
    }
}

// Order is ac, bd, ad, bc. Only the proof of a zero partial changes.
pub fn products(t: &mut [Float; 4], a: &Float, b: &Float, c: &Float, d: &Float) -> usize {
    let mask = [a.is_zero(), b.is_zero(), c.is_zero(), d.is_zero()];
    let z = if mask.iter().any(|&x| x) && [a,b,c,d].iter().all(|x| x.is_finite()) {
        [mask[0] || mask[2], mask[1] || mask[3], mask[0] || mask[3], mask[1] || mask[2]]
    } else { [false;4] };
    partial(&mut t[0],a,c,z[0]); partial(&mut t[1],b,d,z[1]);
    partial(&mut t[2],a,d,z[2]); partial(&mut t[3],b,c,z[3]);
    z.iter().filter(|&&v|v).count()
}

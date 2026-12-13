use rug::{float::Special, Assign, Float};
#[path = "../src/factor_axis_research.rs"]
mod axis_research;
fn main() {
    let mut trials=0usize;
    let mut skipped=0;
    for p in [3,100,299] {
        let vals = [
            Float::with_val(p, Special::Zero), Float::with_val(p, Special::NegZero),
            Float::with_val(p,7), Float::with_val(p,-11),
            Float::with_val(p,3) >> 1_000_000, Float::with_val(p,-9) << 1_000_000,
            Float::with_val(p,Special::Infinity), Float::with_val(p,Special::NegInfinity),
            Float::with_val(p,Special::Nan)
        ];
        let mut actual = std::array::from_fn(|_| Float::new(p));
        let mut expected = actual.clone();
        for a in &vals { for b in &vals { for c in &vals { for d in &vals {
            let count = axis_research::products(&mut actual,a,b,c,d);
            if [a,b,c,d].iter().any(|v|!v.is_finite()) { assert_eq!(count,0); }
            skipped += count;
            expected[0].assign(a*c); expected[1].assign(b*d);
            expected[2].assign(a*d); expected[3].assign(b*c);
            for (x,y) in actual.iter().zip(expected.iter()) {
                if x.is_nan() || y.is_nan() { assert!(x.is_nan() && y.is_nan()); }
                else { assert_eq!(x,y); assert_eq!(x.is_sign_negative(),y.is_sign_negative()); }
            }
            let finish=|t:&[Float;4]| [Float::with_val(p,&t[0]-&t[1]),Float::with_val(p,&t[2]+&t[3])];
            for (x,y) in finish(&actual).iter().zip(finish(&expected).iter()) {
                if x.is_nan() || y.is_nan() { assert!(x.is_nan() && y.is_nan()); }
                else { assert_eq!(x,y); assert_eq!(x.is_sign_negative(),y.is_sign_negative()); }
            }
            trials+=1;
        } } } }
    }
    println!("tuples={trials} exact partial products={} skipped finite-zero products={skipped}",4*trials);
}

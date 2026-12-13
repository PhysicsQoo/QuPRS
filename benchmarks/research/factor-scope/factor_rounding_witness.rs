use rug::Float;
fn main() {
    for p in [3, 100, 299] {
        let t = Float::with_val(p, 1) >> (p - 1);
        let a = Float::with_val(p, 1 + &t);
        let b = Float::with_val(p, 2);
        let c = Float::with_val(p, -2 + Float::with_val(p, &b * &t));
        let ap = Float::with_val(p, &a * &b);
        let an = Float::with_val(p, &a * &c);
        let direct = Float::with_val(p, &ap + &an);
        let inside = Float::with_val(p, &b + &c);
        let factored = Float::with_val(p, &a * &inside);
        assert_ne!(direct, factored);
        println!("{p} bits: {} != {}", direct.to_string_radix(16,None), factored.to_string_radix(16,None));
    }
}

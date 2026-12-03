use super::*;
use crate::rational::{PhaseCoeff, Rational};
use num_bigint::BigInt;
use num_rational::BigRational;

#[test]
fn single_source_angle_works_without_cache() {
    let mut ps = PathSum::new(1);
    let coeff = PhaseCoeff {
        constant: Rational::new(1, 8),
        radians: Some(BigRational::new(BigInt::from(1), BigInt::from(10_u8).pow(20))),
        symbols: Default::default(),
    };
    ps.p.add_term(vec![0], coeff);
    let mut manager = WmcManager::new(&ps);
    manager.enable_precise_gpmc_weights(96);
    manager.encode_trace(&ps).unwrap();
    let precise = manager.precise_weights.as_ref().unwrap();
    assert_eq!(precise.len(), 1);
    let cnf = manager.to_dimacs_string("gpmc");
    assert!(cnf.contains("c p weight "));
}

#[test]
fn unique_source_angles_do_not_share_precise_cnf_weights() {
    let mut ps = PathSum::new(2);
    let a = PhaseCoeff {
        constant: Rational::new(1, 8),
        radians: Some(BigRational::new(BigInt::from(1), BigInt::from(10_u8).pow(20))),
        symbols: Default::default(),
    };
    let b = PhaseCoeff {
        constant: Rational::new(1, 16),
        radians: Some(BigRational::new(BigInt::from(2), BigInt::from(10_u8).pow(20))),
        symbols: Default::default(),
    };
    ps.p.add_term(vec![0], a);
    ps.p.add_term(vec![1], b);
    let mut manager = WmcManager::new(&ps);
    manager.enable_precise_gpmc_weights(96);
    manager.encode_trace(&ps).unwrap();
    let precise = manager.precise_weights.as_ref().unwrap();
    assert_eq!(precise.len(), 2);
    let mut values = precise.values();
    assert_ne!(values.next(), values.next());
    let cnf = manager.to_dimacs_string("gpmc");
    assert_eq!(cnf.matches("c p weight ").count(), 4);
}

#[test]
fn identical_source_angles_have_identical_precise_cnf_weights() {
    let mut ps = PathSum::new(2);
    let coeff = PhaseCoeff {
        constant: Rational::new(1, 8),
        radians: Some(BigRational::new(BigInt::from(1), BigInt::from(10_u8).pow(20))),
        symbols: Default::default(),
    };
    ps.p.add_term(vec![0], coeff.clone());
    ps.p.add_term(vec![1], coeff);
    let mut manager = WmcManager::new(&ps);
    manager.enable_precise_gpmc_weights(96);
    manager.encode_trace(&ps).unwrap();
    let precise = manager.precise_weights.as_ref().unwrap();
    assert_eq!(precise.len(), 2);
    let mut rendered = precise.values();
    let first = rendered.next().unwrap();
    assert!(rendered.all(|weight| weight == first));
    let cnf = manager.to_dimacs_string("gpmc");
    assert_eq!(cnf.matches(&format!("{} {} 0", first.0, first.1)).count(), 2);
}

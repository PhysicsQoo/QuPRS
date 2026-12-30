//! Two-qubit source-QASM -> unreduced PathSum -> complete matrix check.
//! Unlike an equivalence result or a reducer self-comparison, this enumerates
//! every internal path variable and checks each of the 4×4 amplitudes against
//! hand-specified gate matrices. Small enough to be exact in graph structure;
//! complex amplitudes are a separate floating-point numerical cross-check.
use num_complex::Complex64 as C;
use num_traits::ToPrimitive;
use quprs::ir::QuantumOp;
use quprs::qasm::parse_qasm_str;
use quprs::PathSum;
use std::f64::consts::{PI, TAU};

type M = [[C; 4]; 4];

fn qasm(gates: &str) -> String {
    format!("OPENQASM 2.0;\ninclude \"qelib1.inc\";\nqreg q[2];\n{gates}")
}

fn matrix_from_unreduced(ps: &PathSum) -> M {
    assert_eq!(ps.v.num_qubits, 2);
    let mut fresh: Vec<u32> = ps.v.path_vars.iter().copied()
        .filter(|&v| v >= 2).collect();
    fresh.sort_unstable();
    assert!(fresh.len() <= 14, "bounded unreduced matrix oracle");
    let mut matrix = [[C::new(0.0, 0.0); 4]; 4];
    let normalization = (1u64 << fresh.len()) as f64;
    for input in 0..4u64 {
        for mask in 0..(1u64 << fresh.len()) {
            let mut assignment = input;
            for (i, &var) in fresh.iter().enumerate() {
                assert!(var < 62);
                if (mask >> i) & 1 == 1 { assignment |= 1u64 << var; }
            }
            let truth = |monomial: &Vec<u32>| -> bool {
                monomial.iter().all(|&v| (assignment >> v) & 1 == 1)
            };
            let mut output = 0usize;
            for (qubit, poly) in ps.f.functions.iter().enumerate() {
                if poly.iter().fold(false, |acc, term| acc ^ truth(term)) {
                    output |= 1 << qubit;
                }
            }
            let mut phase_cycles = 0.0_f64;
            for (monomial, phase) in &ps.p.terms {
                assert!(phase.symbols.is_empty(), "No free parameters in fixture");
                if truth(monomial) {
                    phase_cycles += phase.constant.numer as f64
                        / phase.constant.denom as f64;
                    if let Some(rad) = &phase.radians {
                        phase_cycles += rad.to_f64().expect("bounded QASM radians") / PI;
                    }
                }
            }
            matrix[output][input as usize] += C::from_polar(1.0, TAU * phase_cycles)
                / normalization.sqrt();
        }
    }
    matrix
}
fn ket_source(gates: &str) -> Vec<QuantumOp> {
    let (ops,n)=parse_qasm_str(&qasm(gates)).expect("pinned source syntax");
    assert_eq!(n,2);
    ops
}
fn pathsum_matrix(a: &[QuantumOp], b: &[QuantumOp]) -> M {
    let mut ps=PathSum::new(2);
    ps.set_auto_reduce(false);
    // Bra gates act on the input side, maintaining B^dagger as the right
    // factor; then ket gates act on the output side, making A B^dagger.
    for op in b { op.apply(&mut ps, true); }
    for op in a { op.apply(&mut ps, false); }
    matrix_from_unreduced(&ps)
}
#[derive(Clone,Copy)]
enum Gate { RY(usize,f64), RZ(usize,f64), CX(usize,usize) }
fn direct_operator(ops: &[Gate]) -> M {
    let mut m=[[C::new(0.0,0.0);4];4];
    for i in 0..4 { m[i][i]=C::new(1.0,0.0); }
    for op in ops {
        match *op {
            Gate::RZ(q,theta) => {
                for input in 0..4 {
                    for output in 0..4 {
                        let sign=if (output >> q)&1 == 0 {-1.0} else {1.0};
                        m[output][input] *= C::from_polar(1.0,sign*theta/2.0);
                    }
                }
            }
            Gate::RY(q,theta) => {
                let c=(theta/2.0).cos();
                let s=(theta/2.0).sin();
                for input in 0..4 {
                    for output in 0..4 {
                        if (output >> q)&1 == 0 {
                            let other=output^(1<<q);
                            let a=m[output][input]; let b=m[other][input];
                            m[output][input]=c*a-s*b;
                            m[other][input]=s*a+c*b;
                        }
                    }
                }
            }
            Gate::CX(control,target) => {
                for input in 0..4 {
                    for output in 0..4 {
                        if (output >> control)&1 == 1 && (output >> target)&1 == 0 {
                            let other=output^(1<<target);
                            let tmp=m[output][input];
                            m[output][input]=m[other][input];
                            m[other][input]=tmp;
                        }
                    }
                }
            }
        }
    }
    m
}
fn conjugate_transpose(m:&M)->M {
    let mut r=[[C::new(0.0,0.0);4];4];
    for row in 0..4 { for col in 0..4 {r[row][col]=m[col][row].conj();}}
    r
}
fn matmul(a:&M,b:&M)->M {
    let mut r=[[C::new(0.0,0.0);4];4];
    for i in 0..4 {for j in 0..4 {for k in 0..4 {r[i][j]+=a[i][k]*b[k][j];}}}
    r
}
fn compare(actual:&M,expected:&M,tag:&str) {
    for r in 0..4 {for c in 0..4 {
        assert!((actual[r][c]-expected[r][c]).norm()<1e-10,
            "{tag}: row={r},col={c}, actual={}, expected={}",actual[r][c],expected[r][c]);
    }}
}
const SRC_A:&str = "rz(pi/2) q[0];\nry(2.0330832984526417) q[1];\ncx q[0],q[1];\nrz(1.1085093551371514) q[1];\nry(0.2815705644039938) q[0];";
const SRC_B:&str = "rz(pi/2) q[0];\nry(2.0330832984526417) q[1];\ncx q[0],q[1];\nrz(1.1085093551371514) q[1];\nry(0.2815705634039938) q[0];";
fn ref_ops(delta:bool)->Vec<Gate> {
    vec![
        Gate::RZ(0,PI/2.0),Gate::RY(1,2.0330832984526417),
        Gate::CX(0,1),Gate::RZ(1,1.1085093551371514),
        Gate::RY(0,if delta {0.2815705634039938} else {0.2815705644039938}),
    ]
}
#[test]
fn source_qasm_decimal_pathsum_complete_ket_and_bra_matrix() {
    let a=ket_source(SRC_A);
    let b=ket_source(SRC_B);
    let ua=direct_operator(&ref_ops(false));
    let ub=direct_operator(&ref_ops(true));
    compare(&pathsum_matrix(&a,&[]),&ua,"QASM source → ket PathSum");
    compare(&pathsum_matrix(&[],&b),&conjugate_transpose(&ub),
        "QASM source → bra PathSum");
    compare(&pathsum_matrix(&a,&b),&matmul(&ua,&conjugate_transpose(&ub)),
        "QASM source → two-qubit miter PathSum");
}


#[test]
fn renaming_internal_sum_variables_preserves_operator_and_reduction() {
    use rustc_hash::FxHashSet;

    // Alpha-equivalent Path-sums must have the same operator, regardless
    // of internal variable IDs. Check both unreduced and reduced forms.
    let cases = [
        vec![QuantumOp::H(0), QuantumOp::H(0)],
        vec![QuantumOp::H(0), QuantumOp::Z(0), QuantumOp::H(0)],
        vec![QuantumOp::H(0), QuantumOp::T(0), QuantumOp::H(0)],
    ];
    for gates in cases {
        let mut original = PathSum::new(2);
        original.set_auto_reduce(false);
        for op in &gates {
            op.apply(&mut original, false);
        }

        let mut renamed = original.clone();
        let mut internal: Vec<u32> = original.v.path_vars.iter()
            .copied()
            .filter(|&v| (v as usize) >= original.v.num_qubits)
            .collect();
        internal.sort_unstable();
        assert!(!internal.is_empty(), "Case must contain summed variables");

        for (index, old) in internal.into_iter().enumerate() {
            let fresh = 20 + index as u32;
            assert!(!renamed.v.path_vars.contains(&fresh));
            let mut replacement = FxHashSet::default();
            replacement.insert(vec![fresh]);
            renamed.p.substitute_var_with_poly(old, &replacement);
            renamed.f.substitute_var_with_poly(old, &replacement);
            assert!(renamed.v.path_vars.remove(&old));
            assert!(renamed.v.path_vars.insert(fresh));
            renamed.v.next_id = renamed.v.next_id.max(fresh + 1);
        }

        let same_operator = |left: &PathSum, right: &PathSum| {
            let before = matrix_from_unreduced(left);
            let after = matrix_from_unreduced(right);
            for output in 0..4 {
                for input in 0..4 {
                    assert!(
                        (before[output][input] - after[output][input]).norm() < 2e-11,
                        "Bound-variable renaming changed amplitude ({output}, {input}): {} vs {}",
                        before[output][input], after[output][input]
                    );
                }
            }
        };

        same_operator(&original, &renamed);
        original.set_auto_reduce(true);
        renamed.set_auto_reduce(true);
        original.full_reduce();
        renamed.full_reduce();
        same_operator(&original, &renamed);
    }
}

#[test]
fn controlled_hadamard_full_matrix_and_adjoint() {
    // Independent hand-specified CH matrix, both control/target orders.
    for (control,target) in [(0usize,1usize),(1,0)] {
        let ops=ket_source(&format!("ch q[{control}],q[{target}];"));
        let mut expected=[[C::new(0.0,0.0);4];4];
        let a=std::f64::consts::FRAC_1_SQRT_2;
        for col in 0..4usize {
            if col&(1<<control)==0 {
                expected[col][col]=C::new(1.0,0.0);
            } else {
                let zero=col&!(1<<target);
                let one=zero|(1<<target);
                expected[zero][col]=C::new(a,0.0);
                expected[one][col]=C::new(if col&(1<<target)==0 {a} else {-a},0.0);
            }
        }
        compare(&pathsum_matrix(&ops,&[]),&expected,"CH ket");
        compare(&pathsum_matrix(&[],&ops),&conjugate_transpose(&expected),"CH bra");
        compare(&pathsum_matrix(&ops,&ops),&matmul(&expected,&conjugate_transpose(&expected)),"CH miter");
    }
}

#[test]
fn y_is_hermitian_including_its_phase() {
    for wire in 0..2 {
        let y = ket_source(&format!("y q[{wire}];"));
        let mut expected = [[C::new(0.0, 0.0); 4]; 4];
        for input in 0..4 {
            let bit = (input >> wire) & 1;
            expected[input ^ (1 << wire)][input] = C::new(0.0, if bit == 0 { 1.0 } else { -1.0 });
        }
        compare(&pathsum_matrix(&y, &[]), &expected, "Y");
        compare(&pathsum_matrix(&[], &y), &expected, "Y adjoint");
    }
}

#[test]
fn y_miters_preserve_exact_scalar_after_reduction() {
    use quprs::{PhaseCoeff, VerificationStrategy};
    let y = ket_source("y q[0];");
    let x = ket_source("x q[0];");
    let zy = ket_source("y q[0];\nz q[0];");
    // ZY = -iX, so X (ZY)† = iI and (ZY) X† = -iI.
    for (left, right, phase) in [
        (&y, &y, PhaseCoeff::ZERO),
        (&x, &zy, PhaseCoeff::QUARTER),
        (&zy, &x, PhaseCoeff::THREE_QUARTERS),
    ] {
        let ps = VerificationStrategy::Proportional.run(PathSum::new(2), left, right);
        assert_eq!(ps.get_global_phase(), Some(phase));
    }
}

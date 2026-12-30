//! Conservative Pauli propagation for a pair of native gate lists.
//! Bit j in each wire form describes generator j. A phase bit negates
//! the Hermitian Pauli, including the usual i in Y.
use super::gf2::{bit, kernel, pack, Bits};
use super::{Angle, QuantumCircuit, QuantumOp};

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Forms {
    pub x: Vec<Bits>,
    pub z: Vec<Bits>,
}

impl Forms {
    pub fn masks(&self, i: usize) -> (Bits, Bits) {
        let column = |rows: &[Bits]| pack(rows.iter().map(|v| v & bit(i) != 0));
        (column(&self.x), column(&self.z))
    }

    fn from_basis(n: usize, basis: &[Bits]) -> Self {
        let form = |j| pack(basis.iter().map(|v| v & bit(j) != 0));
        Self {
            x: (0..n).map(form).collect(),
            z: (n..2 * n).map(form).collect(),
        }
    }
}

struct Frame {
    forms: Forms,
    sign: Bits,
    constraints: Vec<Bits>,
}

impl Frame {
    fn h(&mut self, j: usize) {
        self.sign ^= self.forms.x[j] & self.forms.z[j];
        std::mem::swap(&mut self.forms.x[j], &mut self.forms.z[j]);
    }

    fn s(&mut self, j: usize) {
        self.sign ^= self.forms.x[j] & self.forms.z[j];
        self.forms.z[j] ^= self.forms.x[j];
    }

    fn cx(&mut self, c: usize, t: usize) {
        let Forms { x, z } = &mut self.forms;
        self.sign ^= x[c] & z[t] & !(x[t] ^ z[c]);
        x[t] ^= x[c];
        z[c] ^= z[t];
    }

    fn rz(&mut self, j: usize, a: &Angle) {
        let num = 2 * i128::from(a.constant.numer);
        let den = i128::from(a.constant.denom);
        if a.radians.is_none() && a.symbols.is_empty() && den > 0 && num % den == 0 {
            for _ in 0..(num / den).rem_euclid(4) {
                self.s(j);
            }
        } else {
            // Require commutation even for very small decimal angles.
            self.constraints.push(self.forms.x[j]);
        }
    }

    fn rx(&mut self, j: usize, a: &Angle) {
        self.h(j);
        self.rz(j, a);
        self.h(j);
    }

    fn ry(&mut self, j: usize, a: &Angle) {
        for _ in 0..3 {
            self.s(j);
        }
        self.rx(j, a);
        self.s(j);
    }

    fn run(forms: Forms, ops: &[QuantumOp]) -> Self {
        use QuantumOp::*;
        let mut f = Self {
            forms,
            sign: 0,
            constraints: Vec::new(),
        };
        for op in ops {
            match *op {
                GlobalPhase(_) => (),
                X(j) => f.sign ^= f.forms.z[j],
                Y(j) => f.sign ^= f.forms.x[j] ^ f.forms.z[j],
                Z(j) => f.sign ^= f.forms.x[j],
                H(j) => f.h(j),
                S(j) => f.s(j),
                SDG(j) => {
                    for _ in 0..3 {
                        f.s(j)
                    }
                }
                T(j) | TDG(j) => f.constraints.push(f.forms.x[j]),
                CX(c, t) => f.cx(c, t),
                CZ(c, t) => {
                    f.h(t);
                    f.cx(c, t);
                    f.h(t);
                }
                SWAP(c, t) => {
                    f.forms.x.swap(c, t);
                    f.forms.z.swap(c, t);
                }
                CCX(c, d, t) => f
                    .constraints
                    .extend([f.forms.x[c], f.forms.x[d], f.forms.z[t]]),
                P(j, ref a) | U1(j, ref a) | RZ(j, ref a) => f.rz(j, a),
                RX(j, ref a) => f.rx(j, a),
                RY(j, ref a) => f.ry(j, a),
                U2(j, ref phi, ref lam) => {
                    f.rz(j, lam);
                    f.ry(j, &Angle::HALF);
                    f.rz(j, phi);
                }
                U3(j, ref a, ref phi, ref lam) | U(j, ref a, ref phi, ref lam) => {
                    f.rz(j, lam);
                    f.ry(j, a);
                    f.rz(j, phi);
                }
            }
        }
        f
    }
}

#[derive(Debug)]
pub struct Covariance {
    pub input: Forms,
    pub output: Forms,
    pub dimension: usize,
    pub negative: Bits,
}

/// Re-evaluate the signs on the actual common basis. Signs on unrelated
/// trial columns cannot in general be combined by XOR.
pub fn detect(left: &QuantumCircuit, right: &QuantumCircuit) -> Option<Covariance> {
    let n = left.num_qubits();
    if n == 0 || n > 64 || right.num_qubits() != n {
        return None;
    }
    let (left, right) = (left.operations(), right.operations());
    let trial = Forms::from_basis(n, &(0..2 * n).map(bit).collect::<Vec<_>>());
    let a = Frame::run(trial.clone(), left);
    let b = Frame::run(trial, right);
    let equal = a
        .forms
        .x
        .iter()
        .chain(&a.forms.z)
        .zip(b.forms.x.iter().chain(&b.forms.z))
        .map(|(x, y)| x ^ y);
    let basis = kernel(
        2 * n,
        a.constraints.into_iter().chain(b.constraints).chain(equal),
    );
    let input = Forms::from_basis(n, &basis);
    let a = Frame::run(input.clone(), left);
    let b = Frame::run(input.clone(), right);
    if a.forms != b.forms || a.constraints.iter().chain(&b.constraints).any(|&v| v != 0) {
        return None;
    }
    Some(Covariance {
        input,
        output: a.forms,
        dimension: basis.len(),
        negative: a.sign ^ b.sign,
    })
}

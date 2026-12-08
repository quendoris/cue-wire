import Lean
import Init.Data.Nat.Div

-- Diagnostic only: audit library dependencies separately from project gate.
-- These are not project theorem assertions and do not weaken check.sh.
#print axioms Nat.div_add_mod
#print axioms Nat.div_eq_ite
#print axioms Nat.div_rec_fuel_lemma
#print axioms Nat.div.go
#print axioms Nat.le_of_mul_le_mul_left
#print axioms Nat.mul_le_mul_left
#print axioms Nat.eq_zero_of_le_zero
#print axioms Nat.le_total
#print axioms Nat.sub_add_cancel
#print axioms Nat.add_sub_cancel
#print axioms Nat.sub_le_sub_right
#print axioms Nat.add_le_add_left
#print axioms Nat.add_le_add_right
#print axioms Nat.le_antisymm

#print axioms Nat.succ_sub_succ_eq_sub
#print axioms Nat.le_of_succ_le_succ
#print axioms Nat.not_succ_le_zero
#print axioms Nat.mul_succ

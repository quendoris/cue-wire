import Lean
import Init.Data.Nat.Div

/-!
M9.6e arithmetic model: PCM16 represented as x+32768 in Nat [0,65535].
Model of explicit sample selection and native integer interpolation.
Not an extraction from C or Python; no floating-point assumptions.
Kernel execution with the pinned toolchain is a separate obligation.
-/
namespace CueWire

def pcmMax : Nat := 65535
def fade : Nat := 128

-- Eliminate a decidable proposition by its actual decision, not by
-- propositional extensionality or a simplifier rewrite of the condition.
theorem chooseTrue {α : Type} {p : Prop} [d : Decidable p]
    (h : p) (a b : α) : (if p then a else b) = a := by
  cases d with
  | isTrue _ => rfl
  | isFalse hn => exact False.elim (hn h)

theorem chooseFalse {α : Type} {p : Prop} [d : Decidable p]
    (h : ¬ p) (a b : α) : (if p then a else b) = b := by
  cases d with
  | isFalse _ => rfl
  | isTrue hp => exact False.elim (h hp)

theorem chooseDTrue {α : Type} {p : Prop} [d : Decidable p]
    (h : p) (a : p → α) (b : ¬ p → α) : dite p a b = a h := by
  cases d with
  | isTrue _ => rfl
  | isFalse hn => exact False.elim (hn h)

theorem chooseDFalse {α : Type} {p : Prop} [d : Decidable p]
    (h : ¬ p) (a : p → α) (b : ¬ p → α) : dite p a b = b h := by
  cases d with
  | isFalse _ => rfl
  | isTrue hp => exact False.elim (h hp)

def cap (a b : Nat) : Nat := if a ≤ b then a else b

theorem cap_le_left (a b : Nat) : cap a b ≤ a := by
  cases (inferInstance : Decidable (a ≤ b)) with
  | isTrue h =>
    rw [cap, chooseTrue h] <;> exact Nat.le_refl _
  | isFalse h =>
    rw [cap, chooseFalse h]
    cases Nat.le_total a b with
    | inl h' => exact False.elim (h h')
    | inr h' => exact h'

theorem cap_le_right (a b : Nat) : cap a b ≤ b := by
  cases (inferInstance : Decidable (a ≤ b)) with
  | isTrue h =>
    rw [cap, chooseTrue h]
    exact h
  | isFalse h =>
    rw [cap, chooseFalse h] <;> exact Nat.le_refl _

def gainStep (previous remaining : Nat) : Nat :=
  cap (cap (previous + 1) fade) remaining

theorem gainStep_bound (previous remaining : Nat) :
    gainStep previous remaining ≤ fade :=
  Nat.le_trans (cap_le_left (cap (previous + 1) fade) remaining)
    (cap_le_right (previous + 1) fade)

theorem gainStep_ready (previous remaining : Nat) :
    gainStep previous remaining ≤ remaining :=
  cap_le_right (cap (previous + 1) fade) remaining

theorem gainStep_rise (previous remaining : Nat) :
    gainStep previous remaining ≤ previous + 1 :=
  Nat.le_trans (cap_le_left (cap (previous + 1) fade) remaining)
    (cap_le_left (previous + 1) fade)

theorem gainStep_frontier (previous : Nat) :
    gainStep previous 0 = 0 :=
  Nat.eq_zero_of_le_zero (gainStep_ready previous 0)

-- Unsigned magnitude, then restore direction: C truncation toward zero.
def correctionMagnitude (distance gain : Nat) : Nat :=
  distance * gain / 128

-- The standard cancellation lemmas were measured to use propext.
-- These are structural induction on Nat, with only equality transport.
theorem sub_add_cancel_exact (a b : Nat) (h : b ≤ a) :
    a - b + b = a := by
  induction b generalizing a with
  | zero => rfl
  | succ b ih =>
    cases a with
    | zero => exact False.elim (Nat.not_succ_le_zero b h)
    | succ a =>
      calc
        (a.succ - b.succ) + b.succ = (a - b) + b.succ :=
          congrArg (fun z : Nat => z + b.succ) (Nat.succ_sub_succ_eq_sub a b)
        _ = a.succ := congrArg Nat.succ (ih a (Nat.le_of_succ_le_succ h))

theorem add_sub_cancel_exact (a b : Nat) : a + b - b = a := by
  induction b with
  | zero => rfl
  | succ b ih =>
    calc
      a + b.succ - b.succ = (a + b) - b :=
        Nat.succ_sub_succ_eq_sub (a + b) b
      _ = a := ih

-- Induct on the actual Lean 4.36 Nat.div.go fuel, with an abstract
-- positive divisor. Keep 128 out of induction and equality elaboration
-- so the kernel need not unfold a large numeral during proof search.
theorem divGo_bound_general (k : Nat) (hk : 0 < k)
    (fuel x : Nat) (hx : x < fuel) :
    k * Nat.div.go k hk fuel x hx ≤ x := by
  induction fuel generalizing x with
  | zero => exact False.elim (Nat.not_lt_zero _ hx)
  | succ fuel ih =>
    rw [Nat.div.go]
    cases (inferInstance : Decidable (k ≤ x)) with
    | isTrue h =>
      rw [chooseDTrue h, Nat.mul_succ]
      have hsmall : x - k < fuel := Nat.div_rec_fuel_lemma hk h hx
      have hrec : k * Nat.div.go k hk fuel (x - k) hsmall ≤ x - k :=
        ih (x - k) hsmall
      calc
        k * Nat.div.go k hk fuel (x - k) hsmall + k ≤ (x - k) + k :=
          Nat.add_le_add_right hrec k
        _ = x := sub_add_cancel_exact x k h
    | isFalse h =>
      rw [chooseDFalse h, Nat.mul_zero] <;> exact Nat.zero_le _

theorem divGo_bound (fuel x : Nat) (hx : x < fuel) :
    128 * Nat.div.go 128 (by decide) fuel x hx ≤ x :=
  divGo_bound_general 128 (by decide) fuel x hx

theorem div128_bound (x : Nat) : 128 * (x / 128) ≤ x := by
  change 128 * Nat.div x 128 ≤ x
  unfold Nat.div
  rw [chooseDTrue (show 0 < 128 from by decide)]
  exact divGo_bound (x + 1) x (Nat.lt_succ_self x)

theorem correction_le_distance (d g : Nat) (hg : g ≤ 128) :
    correctionMagnitude d g ≤ d := by
  unfold correctionMagnitude
  have hp : d * g ≤ 128 * d := by
    calc
      d * g ≤ d * 128 := Nat.mul_le_mul_left d hg
      _ = 128 * d := Nat.mul_comm d 128
  exact Nat.le_of_mul_le_mul_left
    (Nat.le_trans (div128_bound (d * g)) hp) (by decide)

theorem correction_zero (d : Nat) : correctionMagnitude d 0 = 0 := by
  unfold correctionMagnitude
  rw [Nat.mul_zero] <;> decide

def blend (x wet gain : Nat) : Nat :=
  if x ≤ wet then x + correctionMagnitude (wet - x) gain
  else x - correctionMagnitude (x - wet) gain

theorem blend_ascending (x w g : Nat) (h : x ≤ w) (hg : g ≤ 128) :
    x ≤ blend x w g ∧ blend x w g ≤ w := by
  unfold blend
  rw [chooseTrue h]
  constructor
  · exact Nat.le_add_right _ _
  · calc
      x + correctionMagnitude (w - x) g ≤ x + (w - x) :=
        Nat.add_le_add_left (correction_le_distance (w - x) g hg) x
      _ = (w - x) + x := Nat.add_comm _ _
      _ = w := sub_add_cancel_exact w x h

theorem blend_descending (x w g : Nat) (h : ¬ x ≤ w) (hg : g ≤ 128) :
    w ≤ blend x w g ∧ blend x w g ≤ x := by
  have hw : w ≤ x := by
    cases Nat.le_total x w with
    | inl hx => exact False.elim (h hx)
    | inr hx => exact hx
  unfold blend
  rw [chooseFalse h]
  constructor
  · let c := correctionMagnitude (x - w) g
    have hc : w + c ≤ x := calc
      w + c ≤ w + (x - w) :=
        Nat.add_le_add_left (correction_le_distance (x - w) g hg) w
      _ = (x - w) + w := Nat.add_comm _ _
      _ = x := sub_add_cancel_exact x w hw
    have hs := Nat.sub_le_sub_right hc c
    rw [add_sub_cancel_exact] at hs
    exact hs
  · exact Nat.sub_le _ _

theorem blend_pcm16_range (x w g : Nat)
    (hx : x ≤ pcmMax) (hw : w ≤ pcmMax) (hg : g ≤ 128) :
    blend x w g ≤ pcmMax := by
  cases (inferInstance : Decidable (x ≤ w)) with
  | isTrue h => exact Nat.le_trans (blend_ascending x w g h hg).2 hw
  | isFalse h => exact Nat.le_trans (blend_descending x w g h hg).2 hx

theorem blend_zero (x w : Nat) : blend x w 0 = x := by
  cases (inferInstance : Decidable (x ≤ w)) with
  | isTrue h =>
    rw [blend, chooseTrue h, correction_zero, Nat.add_zero]
  | isFalse h =>
    rw [blend, chooseFalse h, correction_zero, Nat.sub_zero]

-- Magnitude bound for valid native PCM16; not a C ABI proof.
theorem product_fits_int32 (d g : Nat) (hd : d ≤ pcmMax) (hg : g ≤ fade) :
    d * g ≤ 2147483647 := by
  calc
    d * g ≤ pcmMax * fade := Nat.mul_le_mul hd hg
    _ ≤ 2147483647 := by decide

-- Option represents the already-rounded candidate, None = invalid.
def selectSample (raw : Nat) (enabled : Bool) (candidate : Option Nat) : Nat :=
  if enabled then
    match candidate with
    | none => raw
    | some y => if y ≤ pcmMax then y else raw
  else raw

theorem disabled_exact (raw : Nat) (candidate : Option Nat) :
    selectSample raw false candidate = raw := rfl

theorem invalid_exact (raw : Nat) (enabled : Bool) :
    selectSample raw enabled none = raw := by
  cases enabled <;> rfl

theorem select_range (raw : Nat) (enabled : Bool) (candidate : Option Nat)
    (hr : raw ≤ pcmMax) : selectSample raw enabled candidate ≤ pcmMax := by
  cases enabled with
  | false => exact hr
  | true =>
    cases candidate with
    | none => exact hr
    | some y =>
      cases (inferInstance : Decidable (y ≤ pcmMax)) with
      | isTrue h =>
        change (if y ≤ pcmMax then y else raw) ≤ pcmMax
        rw [chooseTrue h]
        exact h
      | isFalse h =>
        change (if y ≤ pcmMax then y else raw) ≤ pcmMax
        rw [chooseFalse h]
        exact hr

theorem two_stage_off_mask (raw : Nat) (base residual : Option Nat) :
    selectSample (selectSample raw false base) false residual = raw := rfl

theorem two_stage_range (raw : Nat) (b r : Bool) (base residual : Option Nat)
    (hr : raw ≤ pcmMax) :
    selectSample (selectSample raw b base) r residual ≤ pcmMax :=
  select_range _ r residual (select_range raw b base hr)

-- One coordinate: never shift an unavailable wet sample forward.
def publish (raw : Nat → Nat) (wet : Nat → Option Nat) (n previous remaining : Nat) : Nat :=
  match wet n with
  | none => raw n
  | some w => blend (raw n) w (gainStep previous remaining)

theorem dry_publication_exact (raw : Nat → Nat) (wet : Nat → Option Nat)
    (n previous remaining : Nat) (h : wet n = none) :
    publish raw wet n previous remaining = raw n := by
  unfold publish
  rw [h]

theorem last_wet_exact (raw : Nat → Nat) (wet : Nat → Option Nat)
    (n previous w : Nat) (h : wet n = some w) :
    publish raw wet n previous 0 = raw n := by
  unfold publish
  rw [h]
  change blend (raw n) w (gainStep previous 0) = raw n
  rw [gainStep_frontier, blend_zero]

structure Counts where
  output : Nat
  wet : Nat
  dry : Nat

def publishCount (s : Counts) (available : Bool) : Counts :=
  if available then ⟨s.output + 1, s.wet + 1, s.dry⟩
  else ⟨s.output + 1, s.wet, s.dry + 1⟩

theorem counts_conserve (s : Counts) (available : Bool)
    (h : s.output = s.wet + s.dry) :
    (publishCount s available).output =
    (publishCount s available).wet + (publishCount s available).dry := by
  cases available with
  | false =>
    change s.output + 1 = s.wet + (s.dry + 1)
    rw [h, Nat.add_assoc]
  | true =>
    change s.output + 1 = (s.wet + 1) + s.dry
    rw [h, Nat.add_assoc, Nat.add_comm s.dry 1, ← Nat.add_assoc]

#print axioms chooseTrue
#print axioms chooseFalse
#print axioms chooseDTrue
#print axioms chooseDFalse
#print axioms cap_le_left
#print axioms cap_le_right
#print axioms gainStep_bound
#print axioms gainStep_ready
#print axioms gainStep_rise
#print axioms gainStep_frontier
#print axioms sub_add_cancel_exact
#print axioms add_sub_cancel_exact
#print axioms divGo_bound_general
#print axioms divGo_bound
#print axioms div128_bound
#print axioms correction_le_distance
#print axioms correction_zero
#print axioms blend_ascending
#print axioms blend_descending
#print axioms blend_pcm16_range
#print axioms blend_zero
#print axioms product_fits_int32
#print axioms disabled_exact
#print axioms invalid_exact
#print axioms select_range
#print axioms two_stage_off_mask
#print axioms two_stage_range
#print axioms dry_publication_exact
#print axioms last_wet_exact
#print axioms counts_conserve

end CueWire

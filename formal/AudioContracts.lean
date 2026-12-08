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

def cap (a b : Nat) : Nat := if a ≤ b then a else b

theorem cap_le_left (a b : Nat) : cap a b ≤ a := by
  by_cases h : a ≤ b
  · simp [cap, h]
  · cases Nat.le_total a b with
    | inl h' => exact False.elim (h h')
    | inr h' => simpa [cap, h] using h'

theorem cap_le_right (a b : Nat) : cap a b ≤ b := by
  by_cases h : a ≤ b
  · simpa [cap, h] using h
  · simp [cap, h]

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
  Nat.le_antisymm (gainStep_ready previous 0) (Nat.zero_le _)

-- Unsigned magnitude, then restore direction: C truncation toward zero.
def correctionMagnitude (distance gain : Nat) : Nat :=
  distance * gain / 128

theorem correction_le_distance (d g : Nat) (hg : g ≤ 128) :
    correctionMagnitude d g ≤ d := by
  unfold correctionMagnitude
  have hq : 128 * (d * g / 128) ≤ d * g := by
    calc
      128 * (d * g / 128) ≤ 128 * (d * g / 128) + (d * g) % 128 :=
        Nat.le_add_right _ _
      _ = d * g := Nat.div_add_mod (d * g) 128
  have hp : d * g ≤ 128 * d := by
    calc
      d * g ≤ d * 128 := Nat.mul_le_mul_left d hg
      _ = 128 * d := Nat.mul_comm d 128
  exact Nat.le_of_mul_le_mul_left (Nat.le_trans hq hp) (by decide)

theorem correction_zero (d : Nat) : correctionMagnitude d 0 = 0 := by
  simp only [correctionMagnitude, Nat.mul_zero] <;> rfl

def blend (x wet gain : Nat) : Nat :=
  if x ≤ wet then x + correctionMagnitude (wet - x) gain
  else x - correctionMagnitude (x - wet) gain

theorem blend_ascending (x w g : Nat) (h : x ≤ w) (hg : g ≤ 128) :
    x ≤ blend x w g ∧ blend x w g ≤ w := by
  unfold blend
  rw [if_pos h]
  constructor
  · exact Nat.le_add_right _ _
  · calc
      x + correctionMagnitude (w - x) g =
          correctionMagnitude (w - x) g + x := Nat.add_comm _ _
      _ ≤ w := Nat.add_le_of_le_sub h (correction_le_distance (w - x) g hg)

theorem blend_descending (x w g : Nat) (h : ¬ x ≤ w) (hg : g ≤ 128) :
    w ≤ blend x w g ∧ blend x w g ≤ x := by
  have hw : w ≤ x := by
    cases Nat.le_total x w with
    | inl hx => exact False.elim (h hx)
    | inr hx => exact hx
  unfold blend
  rw [if_neg h]
  constructor
  · apply Nat.le_sub_of_add_le
    calc
      w + correctionMagnitude (x - w) g =
          correctionMagnitude (x - w) g + w := Nat.add_comm _ _
      _ ≤ x := Nat.add_le_of_le_sub hw (correction_le_distance (x - w) g hg)
  · exact Nat.sub_le _ _

theorem blend_pcm16_range (x w g : Nat)
    (hx : x ≤ pcmMax) (hw : w ≤ pcmMax) (hg : g ≤ 128) :
    blend x w g ≤ pcmMax := by
  by_cases h : x ≤ w
  · exact Nat.le_trans (blend_ascending x w g h hg).2 hw
  · exact Nat.le_trans (blend_descending x w g h hg).2 hx

theorem blend_zero (x w : Nat) : blend x w 0 = x := by
  by_cases h : x ≤ w
  · simp [blend, h, correction_zero]
  · simp [blend, h, correction_zero]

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
      by_cases h : y ≤ pcmMax
      · simpa [selectSample, h] using h
      · simpa [selectSample, h] using hr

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
  simp [publish, h]

theorem last_wet_exact (raw : Nat → Nat) (wet : Nat → Option Nat)
    (n previous w : Nat) (h : wet n = some w) :
    publish raw wet n previous 0 = raw n := by
  simp [publish, h, gainStep_frontier, blend_zero]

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
  cases available <;> simp [publishCount, h, Nat.add_assoc, Nat.add_comm, Nat.add_left_comm]

#print axioms correction_le_distance
#print axioms blend_pcm16_range
#print axioms product_fits_int32
#print axioms gainStep_frontier
#print axioms two_stage_off_mask
#print axioms two_stage_range
#print axioms dry_publication_exact
#print axioms last_wet_exact
#print axioms counts_conserve

end CueWire

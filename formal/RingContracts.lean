import StreamContracts

/-!
F02.2: actual Nat.mod slot addressing and pointwise memory refinement.
The native ring stores two bytes per sample, at 2*(a % 8192) and +1.
First prove the arithmetic for any positive capacity. Memory uses a
total function of slot -> payload; only the live interval is constrained.
No function extensionality, classical reasoning or floating point.
-/
namespace CueWire.F02.Ring

theorem increment_left_general (a b c : Nat) : (a+b)+c = (a+c)+b := by
  rw [Nat.add_assoc, Nat.add_comm b c, ← Nat.add_assoc]

-- Obtain a constructive quotient witness directly from the actual
-- modulo recursion. No use of upstream div_add_mod or mod_eq_ite.
theorem modGo_decompose (k : Nat) (hk : 0 < k)
    (fuel x : Nat) (hx : x < fuel) :
    ∃ q : Nat, x = k*q + Nat.modCore.go k hk fuel x hx := by
  induction fuel generalizing x with
  | zero => exact False.elim (Nat.not_lt_zero _ hx)
  | succ fuel ih =>
    rw [Nat.modCore.go]
    cases (inferInstance : Decidable (k ≤ x)) with
    | isTrue h =>
      rw [chooseDTrue h]
      have hs : x-k < fuel := Nat.div_rec_fuel_lemma hk h hx
      obtain ⟨q, hq⟩ := ih (x-k) hs
      refine ⟨q+1, ?_⟩
      calc
        x = (x-k)+k := (sub_add_cancel_exact _ _ h).symm
        _ = (k*q + Nat.modCore.go k hk fuel (x-k) hs)+k :=
          congrArg (fun z : Nat => z+k) hq
        _ = (k*q+k) + Nat.modCore.go k hk fuel (x-k) hs :=
          increment_left_general _ _ _
        _ = k*(q+1) + Nat.modCore.go k hk fuel (x-k) hs :=
          congrArg (fun z : Nat => z + Nat.modCore.go k hk fuel (x-k) hs)
            (Nat.mul_succ k q).symm
    | isFalse h =>
      rw [chooseDFalse h]
      exact ⟨0, (Nat.zero_add x).symm⟩

theorem modCore_decompose (k x : Nat) (hk : 0 < k) :
    ∃ q : Nat, x = k*q + Nat.modCore x k := by
  unfold Nat.modCore
  rw [chooseDTrue hk]
  exact modGo_decompose k hk (x+1) x (Nat.lt_succ_self x)

theorem mod_decompose (k x : Nat) (hk : 0 < k) :
    ∃ q : Nat, x = k*q + x % k := by
  cases x with
  | zero => exact ⟨0, rfl⟩
  | succ x =>
    change ∃ q : Nat, x.succ = k*q + Nat.mod x.succ k
    rw [Nat.mod]
    cases (inferInstance : Decidable (k ≤ x.succ)) with
    | isTrue h =>
      rw [chooseTrue h]
      exact modCore_decompose k x.succ hk
    | isFalse h =>
      rw [chooseFalse h]
      exact ⟨0, (Nat.zero_add x.succ).symm⟩

theorem mod_slot_bound (k x : Nat) (hk : 0 < k) : x % k < k :=
  Nat.mod_lt x hk

-- Two different quotient witnesses with equal remainders are separated
-- by at least one whole capacity.
theorem quotient_separation (k a b q r t : Nat)
    (ha : a = k*q+t) (hb : b = k*r+t) (h : q < r) :
    a+k ≤ b := by
  calc
    a+k = (k*q+t)+k := congrArg (fun z : Nat => z+k) ha
    _ = (k*q+k)+t := increment_left_general _ _ _
    _ = k*(q+1)+t := congrArg (fun z : Nat => z+t) (Nat.mul_succ k q).symm
    _ ≤ k*r+t := Nat.add_le_add_right (Nat.mul_le_mul_left k h) t
    _ = b := hb.symm

theorem mod_injective_interval (k lo a b : Nat) (hk : 0 < k)
    (ha : lo ≤ a) (hb : lo ≤ b)
    (haEnd : a < lo+k) (hbEnd : b < lo+k)
    (same : a % k = b % k) : a = b := by
  obtain ⟨q, hq⟩ := mod_decompose k a hk
  obtain ⟨r, hr⟩ := mod_decompose k b hk
  have hr' : b = k*r+a%k := hr.trans (congrArg (fun z : Nat => k*r+z) same.symm)
  have hqr : q ≤ r := by
    cases (inferInstance : Decidable (q ≤ r)) with
    | isTrue h => exact h
    | isFalse h =>
      have sep := quotient_separation k b a r q (a%k) hr' hq (Nat.lt_of_not_le h)
      have bad : a < a := Nat.lt_of_lt_of_le haEnd
        (Nat.le_trans (Nat.add_le_add_right hb k) sep)
      exact False.elim (Nat.lt_irrefl _ bad)
  have hrq : r ≤ q := by
    cases (inferInstance : Decidable (r ≤ q)) with
    | isTrue h => exact h
    | isFalse h =>
      have sep := quotient_separation k a b q r (a%k) hq hr' (Nat.lt_of_not_le h)
      have bad : b < b := Nat.lt_of_lt_of_le hbEnd
        (Nat.le_trans (Nat.add_le_add_right ha k) sep)
      exact False.elim (Nat.lt_irrefl _ bad)
  have eq := Nat.le_antisymm hqr hrq
  exact hq.trans ((congrArg (fun z : Nat => k*z+a%k) eq).trans hr'.symm)

def slot (k a : Nat) : Nat := a % k

def byte0 (k a : Nat) : Nat := 2 * slot k a
def byte1 (k a : Nat) : Nat := byte0 k a + 1

theorem byte1_bound (k a : Nat) (hk : 0 < k) : byte1 k a < 2*k := by
  have hs : slot k a + 1 ≤ k := mod_slot_bound k a hk
  have hm := Nat.mul_le_mul_left 2 hs
  rw [Nat.mul_succ] at hm
  exact Nat.lt_of_lt_of_le (Nat.lt_succ_self (byte0 k a + 1)) hm

theorem byte0_bound (k a : Nat) (hk : 0 < k) : byte0 k a < 2*k :=
  Nat.lt_of_lt_of_le (Nat.lt_succ_self _) (Nat.le_of_lt (byte1_bound k a hk))

theorem byte_order (k a b : Nat) (h : slot k a < slot k b) :
    byte1 k a < byte0 k b := by
  have hs : slot k a + 1 ≤ slot k b := h
  have hm := Nat.mul_le_mul_left 2 hs
  rw [Nat.mul_succ] at hm
  exact Nat.lt_of_lt_of_le (Nat.lt_succ_self (byte0 k a+1)) hm

theorem byte_intervals_disjoint (k lo a b : Nat) (hk : 0 < k)
    (ha : lo ≤ a) (hb : lo ≤ b) (haEnd : a < lo+k) (hbEnd : b < lo+k)
    (hne : a ≠ b) : byte1 k a < byte0 k b ∨ byte1 k b < byte0 k a := by
  cases (inferInstance : Decidable (slot k a ≤ slot k b)) with
  | isFalse h => exact Or.inr (byte_order _ _ _ (Nat.lt_of_not_le h))
  | isTrue h =>
    cases (inferInstance : Decidable (slot k b ≤ slot k a)) with
    | isFalse h' => exact Or.inl (byte_order _ _ _ (Nat.lt_of_not_le h'))
    | isTrue h' =>
      exact False.elim (hne (mod_injective_interval k lo a b hk ha hb haEnd hbEnd
        (Nat.le_antisymm h h')))

-- A slot write is a real pointwise update. The logical source is fixed
-- for the duration of a proof; it is NOT inferred from the new memory.
def store {α : Type} (k : Nat) (m : Nat → α) (a : Nat) (v : α) : Nat → α :=
  fun i => if i = slot k a then v else m i

def consistent {α : Type} (k lo hi : Nat) (m source : Nat → α) : Prop :=
  ∀ a : Nat, lo ≤ a → a < hi → m (slot k a) = source a

theorem store_same {α : Type} (k : Nat) (m : Nat → α) (a : Nat) (v : α) :
    store k m a v (slot k a) = v := by
  unfold store
  rw [chooseTrue (rfl : slot k a = slot k a)]

theorem store_other {α : Type} (k : Nat) (m : Nat → α) (a i : Nat)
    (v : α) (h : i ≠ slot k a) : store k m a v i = m i := by
  unfold store
  rw [chooseFalse h]

theorem empty_consistent {α : Type} (k lo : Nat) (m source : Nat → α) :
    consistent k lo lo m source := by
  intro a h1 h2
  exact False.elim (Nat.lt_irrefl _ (Nat.lt_of_lt_of_le h2 h1))

theorem append_preserves {α : Type} (k lo hi : Nat) (m source : Nat → α)
    (hk : 0 < k) (hlo : lo ≤ hi) (hfit : hi+1 ≤ lo+k)
    (h : consistent k lo hi m source) :
    consistent k lo (hi+1) (store k m hi (source hi)) source := by
  intro a ha hend
  have haEnd := Nat.lt_of_lt_of_le hend hfit
  have hiEnd := Nat.lt_of_lt_of_le (Nat.lt_succ_self hi) hfit
  cases (inferInstance : Decidable (a < hi)) with
  | isTrue hold =>
    have hn : slot k a ≠ slot k hi := fun he =>
      Nat.lt_irrefl hi ((mod_injective_interval k lo a hi hk ha hlo haEnd hiEnd he) ▸ hold)
    exact (store_other k m hi (slot k a) (source hi) hn).trans (h a ha hold)
  | isFalse hold =>
    have he : a = hi := Nat.le_antisymm (Nat.le_of_lt_add_one hend)
      (Nat.le_of_not_lt hold)
    cases he
    exact store_same _ _ _ _

def fill {α : Type} (k : Nat) (m source : Nat → α) (hi : Nat) : Nat → (Nat → α)
  | 0 => m
  | n+1 => store k (fill k m source hi n) (hi+n) (source (hi+n))

theorem fill_preserves {α : Type} (k lo hi n : Nat) (m source : Nat → α)
    (hk : 0 < k) (hlo : lo ≤ hi) (hfit : hi+n ≤ lo+k)
    (h : consistent k lo hi m source) :
    consistent k lo (hi+n) (fill k m source hi n) source := by
  induction n with
  | zero => exact h
  | succ n ih =>
    have hprev : hi+n ≤ lo+k :=
      Nat.le_trans (Nat.le_add_right (hi+n) 1) hfit
    exact append_preserves k lo (hi+n) _ source hk
      (Nat.le_trans hlo (Nat.le_add_right hi n)) hfit (ih hprev)

theorem discard_preserves {α : Type} (k lo next hi : Nat) (m source : Nat → α)
    (hlo : lo ≤ next) (h : consistent k lo hi m source) :
    consistent k next hi m source :=
  fun a ha hend => h a (Nat.le_trans hlo ha) hend

theorem raw_slots_unique (s : State) (h : Valid s) (a b : Nat)
    (ha : s.rawOut ≤ a) (hb : s.rawOut ≤ b)
    (haEnd : a < s.rawIn) (hbEnd : b < s.rawIn)
    (same : slot capacity a = slot capacity b) : a = b :=
  mod_injective_interval capacity s.rawOut a b (by decide) ha hb
    (Nat.lt_of_lt_of_le haEnd h.rawCapacity)
    (Nat.lt_of_lt_of_le hbEnd h.rawCapacity) same

theorem wet_slots_unique (s : State) (h : Valid s) (a b : Nat)
    (ha : s.wetOut ≤ a) (hb : s.wetOut ≤ b)
    (haEnd : a < s.wetIn) (hbEnd : b < s.wetIn)
    (same : slot capacity a = slot capacity b) : a = b :=
  mod_injective_interval capacity s.wetOut a b (by decide) ha hb
    (Nat.lt_of_lt_of_le haEnd (wet_capacity s h))
    (Nat.lt_of_lt_of_le hbEnd (wet_capacity s h)) same

theorem capture_memory {α : Type} (s : State) (n : Nat) (m source : Nat → α)
    (h : Valid s) (hfit : s.rawIn+n ≤ s.rawOut+capacity)
    (hm : consistent capacity s.rawOut s.rawIn m source) :
    consistent capacity (capture s n).rawOut (capture s n).rawIn
      (fill capacity m source s.rawIn n) source :=
  fill_preserves _ _ _ _ _ _ (by decide) h.rawOrder hfit hm

theorem return_memory {α : Type} (s : State) (n : Nat) (m source : Nat → α)
    (h : Valid s) (hn : s.wetIn+n ≤ s.rawIn)
    (hm : consistent capacity s.wetOut s.wetIn m source) :
    consistent capacity (acceptReturn s n).wetOut (acceptReturn s n).wetIn
      (fill capacity m source s.wetIn n) source :=
  discard_preserves _ _ _ _ _ _ (return_end_mono s n h)
    (fill_preserves _ _ _ _ _ _ (by decide) (wet_out_le_wet_in s h)
      (return_fits_before_trim s n h hn) hm)

theorem wet_read_exact {α : Type} (s : State) (m source : Nat → α)
    (h : Valid s) (hr : s.rawOut < s.wetIn)
    (hm : consistent capacity s.wetOut s.wetIn m source) :
    m (slot capacity s.rawOut) = source s.rawOut :=
  hm s.rawOut (wet_out_le_raw_out s h) hr

theorem raw_read_exact {α : Type} (s : State) (m source : Nat → α)
    (hr : s.rawOut < s.rawIn)
    (hm : consistent capacity s.rawOut s.rawIn m source) :
    m (slot capacity s.rawOut) = source s.rawOut :=
  hm s.rawOut (Nat.le_refl _) hr

#print axioms increment_left_general
#print axioms modGo_decompose
#print axioms modCore_decompose
#print axioms mod_decompose
#print axioms mod_slot_bound
#print axioms quotient_separation
#print axioms mod_injective_interval
#print axioms byte1_bound
#print axioms byte0_bound
#print axioms byte_order
#print axioms byte_intervals_disjoint
#print axioms store_same
#print axioms store_other
#print axioms empty_consistent
#print axioms append_preserves
#print axioms fill_preserves
#print axioms discard_preserves
#print axioms raw_slots_unique
#print axioms wet_slots_unique
#print axioms capture_memory
#print axioms return_memory
#print axioms wet_read_exact
#print axioms raw_read_exact

end CueWire.F02.Ring

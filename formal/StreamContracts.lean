import AudioContracts

/-!
F02.1: successful-prefix absolute coordinate model of the active native
bridge, at source checkpoint 7f01096f. PCM values, startup budgets,
physical memory slots and terminal failure cleanup are separate layers.
No classical tactics, admitted proofs, or assumed invariants of successors.
-/
namespace CueWire.F02

def capacity : Nat := 8192
def counterMax : Nat := 18446744073709551615

structure State where
  rawIn : Nat
  rawOut : Nat
  wetIn : Nat
  wetOut : Nat
  wetCount : Nat
  dryCount : Nat
  discarded : Nat

def empty : State := ⟨0, 0, 0, 0, 0, 0, 0⟩

-- Use sums, rather than truncated subtraction, to specify capacity.
structure Valid (s : State) : Prop where
  rawOrder : s.rawOut ≤ s.rawIn
  wetOrder : s.wetIn ≤ s.rawIn
  trim : s.wetOut = cap s.rawOut s.wetIn
  rawCapacity : s.rawIn ≤ s.rawOut + capacity
  returnLag : s.rawIn ≤ s.wetIn + capacity
  counterBound : s.rawIn ≤ counterMax
  publishedCount : s.rawOut = s.wetCount + s.dryCount
  returnedCount : s.wetOut = s.wetCount + s.discarded

theorem empty_valid : Valid empty := by
  constructor <;> decide

theorem cap_left_eq (a b : Nat) (h : a ≤ b) : cap a b = a := by
  rw [cap, chooseTrue h]

theorem cap_right_eq (a b : Nat) (h : b ≤ a) : cap a b = b := by
  cases (inferInstance : Decidable (a ≤ b)) with
  | isTrue ha =>
    calc
      cap a b = a := cap_left_eq a b ha
      _ = b := Nat.le_antisymm ha h
  | isFalse ha => rw [cap, chooseFalse ha]

theorem cap_mono_right (a b c : Nat) (h : b ≤ c) :
    cap a b ≤ cap a c := by
  cases (inferInstance : Decidable (a ≤ c)) with
  | isTrue hac =>
    rw [cap_left_eq a c hac]
    exact cap_le_left a b
  | isFalse hac =>
    have hnc : c ≤ a := by
      cases Nat.le_total a c with
      | inl h' => exact False.elim (hac h')
      | inr h' => exact h'
    rw [cap_right_eq a c hnc]
    exact Nat.le_trans (cap_le_right a b) h

theorem wet_out_le_raw_out (s : State) (h : Valid s) :
    s.wetOut ≤ s.rawOut := by
  rw [h.trim]
  exact cap_le_left _ _

theorem wet_out_le_wet_in (s : State) (h : Valid s) :
    s.wetOut ≤ s.wetIn := by
  rw [h.trim]
  exact cap_le_right _ _

theorem wet_capacity (s : State) (h : Valid s) :
    s.wetIn ≤ s.wetOut + capacity := by
  rw [h.trim]
  cases (inferInstance : Decidable (s.rawOut ≤ s.wetIn)) with
  | isTrue hc =>
    rw [cap_left_eq _ _ hc]
    exact Nat.le_trans h.wetOrder h.rawCapacity
  | isFalse hc =>
    have h' : s.wetIn ≤ s.rawOut := by
      cases Nat.le_total s.rawOut s.wetIn with
      | inl h' => exact False.elim (hc h')
      | inr h' => exact h'
    rw [cap_right_eq _ _ h']
    exact Nat.le_add_right _ _

-- The returned packet must fit the wet ring BEFORE trimming.
-- Under the stronger capture/return invariants this guard is redundant,
-- but we keep it explicitly in the transition relation, matching C.
theorem return_fits_before_trim (s : State) (n : Nat) (h : Valid s)
    (hn : s.wetIn + n ≤ s.rawIn) :
    s.wetIn + n ≤ s.wetOut + capacity := by
  rw [h.trim]
  cases (inferInstance : Decidable (s.rawOut ≤ s.wetIn)) with
  | isTrue hc =>
    rw [cap_left_eq _ _ hc]
    exact Nat.le_trans hn h.rawCapacity
  | isFalse hc =>
    have h' : s.wetIn ≤ s.rawOut := by
      cases Nat.le_total s.rawOut s.wetIn with
      | inl h' => exact False.elim (hc h')
      | inr h' => exact h'
    rw [cap_right_eq _ _ h']
    exact Nat.le_trans hn h.returnLag

def capture (s : State) (n : Nat) : State :=
  { s with rawIn := s.rawIn + n }

def returnEnd (s : State) (n : Nat) : Nat :=
  cap s.rawOut (s.wetIn + n)

def acceptReturn (s : State) (n : Nat) : State :=
  { s with
    wetIn := s.wetIn + n
    wetOut := returnEnd s n
    discarded := s.discarded + (returnEnd s n - s.wetOut) }

def renderWet (s : State) : State :=
  { s with
    rawOut := s.rawOut + 1
    wetOut := s.wetOut + 1
    wetCount := s.wetCount + 1 }

def renderDry (s : State) : State :=
  { s with rawOut := s.rawOut + 1, dryCount := s.dryCount + 1 }

theorem capture_valid (s : State) (n : Nat) (h : Valid s)
    (hr : s.rawIn + n ≤ s.rawOut + capacity)
    (hl : s.rawIn + n ≤ s.wetIn + capacity)
    (hm : s.rawIn + n ≤ counterMax) : Valid (capture s n) := by
  constructor
  · exact Nat.le_trans h.rawOrder (Nat.le_add_right _ _)
  · exact Nat.le_trans h.wetOrder (Nat.le_add_right _ _)
  · exact h.trim
  · exact hr
  · exact hl
  · exact hm
  · exact h.publishedCount
  · exact h.returnedCount

theorem return_end_mono (s : State) (n : Nat) (h : Valid s) :
    s.wetOut ≤ returnEnd s n := by
  unfold returnEnd
  rw [h.trim]
  exact cap_mono_right _ _ _ (Nat.le_add_right _ _)

theorem return_discard_exact (s : State) (n : Nat) (h : Valid s) :
    s.wetOut + (returnEnd s n - s.wetOut) = returnEnd s n := by
  calc
    s.wetOut + (returnEnd s n - s.wetOut) =
        (returnEnd s n - s.wetOut) + s.wetOut := Nat.add_comm _ _
    _ = returnEnd s n :=
      sub_add_cancel_exact _ _ (return_end_mono s n h)

theorem return_valid (s : State) (n : Nat) (h : Valid s)
    (hn : s.wetIn + n ≤ s.rawIn) : Valid (acceptReturn s n) := by
  constructor
  · exact h.rawOrder
  · exact hn
  · rfl
  · exact h.rawCapacity
  · exact Nat.le_trans h.returnLag
      (Nat.add_le_add_right (Nat.le_add_right s.wetIn n) capacity)
  · exact h.counterBound
  · exact h.publishedCount
  · change returnEnd s n =
      s.wetCount + (s.discarded + (returnEnd s n - s.wetOut))
    calc
      returnEnd s n = s.wetOut + (returnEnd s n - s.wetOut) :=
        (return_discard_exact s n h).symm
      _ = (s.wetCount + s.discarded) + (returnEnd s n - s.wetOut) :=
        congrArg (fun a : Nat => a + (returnEnd s n - s.wetOut)) h.returnedCount
      _ = s.wetCount + (s.discarded + (returnEnd s n - s.wetOut)) :=
        Nat.add_assoc _ _ _

theorem late_return_all_discarded (s : State) (n : Nat)
    (h : s.wetIn + n ≤ s.rawOut) :
    (acceptReturn s n).wetOut = (acceptReturn s n).wetIn :=
  cap_right_eq _ _ h

theorem return_crosses_frontier (s : State) (n : Nat)
    (h : s.rawOut ≤ s.wetIn + n) :
    (acceptReturn s n).wetOut = s.rawOut :=
  cap_left_eq _ _ h

theorem wet_ready_cursor (s : State) (h : Valid s)
    (hw : s.rawOut < s.wetIn) : s.wetOut = s.rawOut :=
  h.trim.trans (cap_left_eq _ _ (Nat.le_of_lt hw))

theorem increment_left (a b : Nat) : (a + b) + 1 = (a + 1) + b := by
  rw [Nat.add_assoc, Nat.add_comm b 1, ← Nat.add_assoc]

theorem renderWet_valid (s : State) (h : Valid s)
    (hw : s.rawOut < s.wetIn) : Valid (renderWet s) := by
  have hnext : s.rawOut + 1 ≤ s.wetIn := hw
  constructor
  · exact Nat.le_trans hnext h.wetOrder
  · exact h.wetOrder
  · change s.wetOut + 1 = cap (s.rawOut + 1) s.wetIn
    rw [wet_ready_cursor s h hw, cap_left_eq _ _ hnext]
  · exact Nat.le_trans h.rawCapacity
      (Nat.add_le_add_right (Nat.le_add_right s.rawOut 1) capacity)
  · exact h.returnLag
  · exact h.counterBound
  · change s.rawOut + 1 = (s.wetCount + 1) + s.dryCount
    rw [h.publishedCount, increment_left]
  · change s.wetOut + 1 = (s.wetCount + 1) + s.discarded
    rw [h.returnedCount, increment_left]

theorem renderDry_valid (s : State) (h : Valid s)
    (hw : s.wetIn ≤ s.rawOut) (hr : s.rawOut < s.rawIn) :
    Valid (renderDry s) := by
  constructor
  · exact hr
  · exact h.wetOrder
  · change s.wetOut = cap (s.rawOut + 1) s.wetIn
    calc
      s.wetOut = cap s.rawOut s.wetIn := h.trim
      _ = s.wetIn := cap_right_eq _ _ hw
      _ = cap (s.rawOut + 1) s.wetIn :=
        (cap_right_eq _ _ (Nat.le_trans hw (Nat.le_add_right _ _))).symm
  · exact Nat.le_trans h.rawCapacity
      (Nat.add_le_add_right (Nat.le_add_right s.rawOut 1) capacity)
  · exact h.returnLag
  · exact h.counterBound
  · change s.rawOut + 1 = s.wetCount + (s.dryCount + 1)
    rw [h.publishedCount, Nat.add_assoc]
  · exact h.returnedCount

-- In a wet publication record BOTH logical cursors. The equality is
-- derived below, not imposed by writing the same value in both fields.
structure Publication where
  coordinate : Nat
  wetCoordinate : Option Nat

inductive Step : State → Option Publication → State → Prop where
  | captured (s : State) (n : Nat) (positive : 0 < n)
      (rawFits : s.rawIn + n ≤ s.rawOut + capacity)
      (lagFits : s.rawIn + n ≤ s.wetIn + capacity)
      (counterFits : s.rawIn + n ≤ counterMax) :
      Step s none (capture s n)
  | returned (s : State) (first n : Nat) (offset : first = s.wetIn)
      (positive : 0 < n) (packetFits : n ≤ 512)
      (notFuture : s.wetIn + n ≤ s.rawIn)
      (bufferFits : s.wetIn + n ≤ s.wetOut + capacity) :
      Step s none (acceptReturn s n)
  | wet (s : State) (ready : s.rawOut < s.wetIn) :
      Step s (some ⟨s.rawOut, some s.wetOut⟩) (renderWet s)
  | dry (s : State) (noWet : s.wetIn ≤ s.rawOut)
      (ready : s.rawOut < s.rawIn) :
      Step s (some ⟨s.rawOut, none⟩) (renderDry s)
  | startup (s : State) : Step s none s

theorem step_preserves {s t : State} {e : Option Publication}
    (hstep : Step s e t) (h : Valid s) : Valid t := by
  cases hstep with
  | captured s n _ hr hl hm => exact capture_valid s n h hr hl hm
  | returned s _ n _ _ _ hn _ => exact return_valid s n h hn
  | wet s hw => exact renderWet_valid s h hw
  | dry s hw hr => exact renderDry_valid s h hw hr
  | startup _ => exact h

theorem step_silent_out {s t : State} (h : Step s none t) :
    t.rawOut = s.rawOut := by
  cases h <;> rfl

theorem step_emits {s t : State} {e : Publication} (h : Step s (some e) t) :
    e.coordinate = s.rawOut ∧ t.rawOut = s.rawOut + 1 := by
  cases h <;> exact ⟨rfl, rfl⟩

theorem step_raw_ready {s t : State} {e : Publication}
    (hstep : Step s (some e) t) (h : Valid s) :
    e.coordinate < s.rawIn := by
  cases hstep with
  | wet _ hw => exact Nat.le_trans hw h.wetOrder
  | dry _ _ hr => exact hr

def aligned (e : Publication) : Prop :=
  match e.wetCoordinate with
  | none => True
  | some w => w = e.coordinate

theorem step_aligned {s t : State} {e : Publication}
    (hstep : Step s (some e) t) (h : Valid s) : aligned e := by
  cases hstep with
  | wet s hw => exact wet_ready_cursor s h hw
  | dry _ _ _ => exact True.intro

theorem step_wet_available {s t : State} {e : Publication} {w : Nat}
    (hstep : Step s (some e) t) (h : Valid s)
    (hw : e.wetCoordinate = some w) : w = e.coordinate ∧ w < s.wetIn := by
  cases hstep with
  | wet s hr =>
    change some s.wetOut = some w at hw
    cases hw
    have heq := wet_ready_cursor s h hr
    refine ⟨heq, ?_⟩
    rw [heq]
    exact hr
  | dry _ _ _ => contradiction

-- Monotonicity of all four absolute cursors, independently of trace length.
def advances (s t : State) : Prop :=
  s.rawIn ≤ t.rawIn ∧ s.rawOut ≤ t.rawOut ∧
  s.wetIn ≤ t.wetIn ∧ s.wetOut ≤ t.wetOut

theorem advances_refl (s : State) : advances s s :=
  ⟨Nat.le_refl _, Nat.le_refl _, Nat.le_refl _, Nat.le_refl _⟩

theorem advances_trans (s t u : State)
    (h : advances s t) (k : advances t u) : advances s u :=
  ⟨Nat.le_trans h.1 k.1, Nat.le_trans h.2.1 k.2.1,
    Nat.le_trans h.2.2.1 k.2.2.1, Nat.le_trans h.2.2.2 k.2.2.2⟩

theorem step_advances {s t : State} {e : Option Publication}
    (hstep : Step s e t) (h : Valid s) : advances s t := by
  cases hstep with
  | captured _ _ _ _ _ _ =>
    exact ⟨Nat.le_add_right _ _, Nat.le_refl _, Nat.le_refl _, Nat.le_refl _⟩
  | returned s _ n _ _ _ _ _ =>
    exact ⟨Nat.le_refl _, Nat.le_refl _, Nat.le_add_right _ _, return_end_mono s n h⟩
  | wet _ _ =>
    exact ⟨Nat.le_refl _, Nat.le_add_right _ _, Nat.le_refl _, Nat.le_add_right _ _⟩
  | dry _ _ _ =>
    exact ⟨Nat.le_refl _, Nat.le_add_right _ _, Nat.le_refl _, Nat.le_refl _⟩
  | startup s => exact advances_refl s

inductive Run : State → List Publication → State → Prop where
  | nil (s : State) : Run s [] s
  | silent {s t u : State} {es : List Publication} :
      Step s none t → Run t es u → Run s es u
  | emit {s t u : State} {es : List Publication} {e : Publication} :
      Step s (some e) t → Run t es u → Run s (e :: es) u

theorem run_preserves {s t : State} {es : List Publication}
    (run : Run s es t) (h : Valid s) : Valid t := by
  induction run with
  | nil => exact h
  | silent hstep _ ih => exact ih (step_preserves hstep h)
  | emit hstep _ ih => exact ih (step_preserves hstep h)

theorem run_advances {s t : State} {es : List Publication}
    (run : Run s es t) (h : Valid s) : advances s t := by
  induction run with
  | nil => exact advances_refl _
  | silent hstep _ ih =>
    exact advances_trans _ _ _ (step_advances hstep h) (ih (step_preserves hstep h))
  | emit hstep _ ih =>
    exact advances_trans _ _ _ (step_advances hstep h) (ih (step_preserves hstep h))

-- This is a property of the trace, not an invariant assumed on Run.
def contiguous (start finish : Nat) : List Publication → Prop
  | [] => finish = start
  | e :: es => e.coordinate = start ∧ contiguous (start + 1) finish es

theorem run_contiguous {s t : State} {es : List Publication}
    (run : Run s es t) : contiguous s.rawOut t.rawOut es := by
  induction run with
  | nil => rfl
  | silent hstep _ ih =>
    rw [step_silent_out hstep] at ih
    exact ih
  | emit hstep _ ih =>
    have he := step_emits hstep
    rw [he.2] at ih
    exact ⟨he.1, ih⟩

def allAligned : List Publication → Prop
  | [] => True
  | e :: es => aligned e ∧ allAligned es

theorem run_aligned {s t : State} {es : List Publication}
    (run : Run s es t) (h : Valid s) : allAligned es := by
  induction run with
  | nil => exact True.intro
  | silent hstep _ ih => exact ih (step_preserves hstep h)
  | emit hstep _ ih =>
    exact ⟨step_aligned hstep h, ih (step_preserves hstep h)⟩

theorem contiguous_length (es : List Publication) (start finish : Nat)
    (h : contiguous start finish es) : finish = start + es.length := by
  induction es generalizing start with
  | nil => exact h
  | cons e es ih =>
    change e.coordinate = start ∧ contiguous (start + 1) finish es at h
    calc
      finish = (start + 1) + es.length := ih (start + 1) h.2
      _ = start + (es.length + 1) := (increment_left _ _).symm
      _ = start + (e :: es).length := rfl

def eventAt : List Publication → Nat → Option Publication
  | [], _ => none
  | e :: _, 0 => some e
  | _ :: es, i+1 => eventAt es i

theorem contiguous_at (es : List Publication) (start finish i : Nat)
    (e : Publication) (h : contiguous start finish es)
    (he : eventAt es i = some e) : e.coordinate = start + i := by
  induction es generalizing start i with
  | nil => cases i <;> contradiction
  | cons first es ih =>
    change first.coordinate = start ∧ contiguous (start + 1) finish es at h
    cases i with
    | zero =>
      change some first = some e at he
      cases he
      exact h.1
    | succ i =>
      change eventAt es i = some e at he
      calc
        e.coordinate = (start + 1) + i := ih (start + 1) i h.2 he
        _ = start + i.succ := (increment_left _ _).symm

-- Avoid the upstream add_left_cancel simp proof. Induction on the
-- common right summand and constructor injectivity is sufficient.
theorem add_right_cancel_exact (a b c : Nat) (h : b + a = c + a) :
    b = c := by
  induction a with
  | zero => exact h
  | succ a ih => exact ih (Nat.succ.inj h)

theorem add_left_cancel_exact (a b c : Nat) (h : a + b = a + c) :
    b = c :=
  add_right_cancel_exact a b c
    ((Nat.add_comm b a).trans (h.trans (Nat.add_comm a c)))

theorem contiguous_no_duplicate (es : List Publication) (start finish i j : Nat)
    (e f : Publication) (h : contiguous start finish es)
    (he : eventAt es i = some e) (hf : eventAt es j = some f)
    (same : e.coordinate = f.coordinate) : i = j :=
  add_left_cancel_exact start i j
    ((contiguous_at es start finish i e h he).symm.trans
      (same.trans (contiguous_at es start finish j f h hf)))

theorem run_count_exact {s t : State} {es : List Publication}
    (run : Run s es t) : t.rawOut = s.rawOut + es.length :=
  contiguous_length es _ _ (run_contiguous run)

theorem run_no_duplicate {s t : State} {es : List Publication}
    (run : Run s es t) (i j : Nat) (e f : Publication)
    (he : eventAt es i = some e) (hf : eventAt es j = some f)
    (same : e.coordinate = f.coordinate) : i = j :=
  contiguous_no_duplicate es _ _ i j e f (run_contiguous run) he hf same

theorem run_from_empty {t : State} {es : List Publication}
    (run : Run empty es t) :
    Valid t ∧ contiguous 0 t.rawOut es ∧ allAligned es :=
  ⟨run_preserves run empty_valid, run_contiguous run, run_aligned run empty_valid⟩

#print axioms empty_valid
#print axioms cap_left_eq
#print axioms cap_right_eq
#print axioms cap_mono_right
#print axioms wet_out_le_raw_out
#print axioms wet_out_le_wet_in
#print axioms wet_capacity
#print axioms return_fits_before_trim
#print axioms capture_valid
#print axioms return_end_mono
#print axioms return_discard_exact
#print axioms return_valid
#print axioms late_return_all_discarded
#print axioms return_crosses_frontier
#print axioms wet_ready_cursor
#print axioms increment_left
#print axioms renderWet_valid
#print axioms renderDry_valid
#print axioms step_preserves
#print axioms step_silent_out
#print axioms step_emits
#print axioms step_raw_ready
#print axioms step_aligned
#print axioms step_wet_available
#print axioms advances_refl
#print axioms advances_trans
#print axioms step_advances
#print axioms run_preserves
#print axioms run_advances
#print axioms run_contiguous
#print axioms run_aligned
#print axioms contiguous_length
#print axioms contiguous_at
#print axioms add_right_cancel_exact
#print axioms add_left_cancel_exact
#print axioms contiguous_no_duplicate
#print axioms run_count_exact
#print axioms run_no_duplicate
#print axioms run_from_empty

end CueWire.F02

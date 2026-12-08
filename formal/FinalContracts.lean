import RingContracts

/-!
F02.3: composition of the accepted coordinate, ring and PCM contracts.
The source functions supply the actual raw/returned biased PCM values.
This is the successful-prefix per-sample model of active_render, not
a proof of PipeWire, spectral estimation, C ABI or packet framing.
-/
namespace CueWire.F02.Final
open CueWire.F02.Ring

structure Machine where
  cursor : State
  rawMem : Nat → Nat
  wetMem : Nat → Nat
  gain : Nat

def initial (rawMem wetMem : Nat → Nat) : Machine :=
  ⟨empty, rawMem, wetMem, 0⟩

structure Good (raw wet : Nat → Nat) (m : Machine) : Prop where
  valid : Valid m.cursor
  rawExact : consistent capacity m.cursor.rawOut m.cursor.rawIn m.rawMem raw
  wetExact : consistent capacity m.cursor.wetOut m.cursor.wetIn m.wetMem wet
  gainBound : m.gain ≤ fade
  gainReady : 0 < m.gain → m.cursor.rawOut + m.gain ≤ m.cursor.wetIn

theorem initial_good (raw wet rm wm : Nat → Nat) : Good raw wet (initial rm wm) := by
  exact ⟨empty_valid, empty_consistent _ _ _ _, empty_consistent _ _ _ _,
    Nat.zero_le _, fun h => False.elim (Nat.lt_irrefl 0 h)⟩

def pushRaw (raw : Nat → Nat) (m : Machine) (n : Nat) : Machine :=
  { m with cursor := capture m.cursor n
           rawMem := fill capacity m.rawMem raw m.cursor.rawIn n }

def pushWet (wet : Nat → Nat) (m : Machine) (n : Nat) : Machine :=
  { m with cursor := acceptReturn m.cursor n
           wetMem := fill capacity m.wetMem wet m.cursor.wetIn n }

def nextGain (m : Machine) : Nat :=
  gainStep m.gain (m.cursor.wetIn - (m.cursor.rawOut + 1))

def consumeWet (m : Machine) : Machine :=
  { m with cursor := renderWet m.cursor, gain := nextGain m }

def consumeDry (m : Machine) : Machine :=
  { m with cursor := renderDry m.cursor }

theorem pushRaw_good (raw wet : Nat → Nat) (m : Machine) (n : Nat)
    (h : Good raw wet m)
    (hr : m.cursor.rawIn+n ≤ m.cursor.rawOut+capacity)
    (hl : m.cursor.rawIn+n ≤ m.cursor.wetIn+capacity)
    (hm : m.cursor.rawIn+n ≤ counterMax) : Good raw wet (pushRaw raw m n) :=
  ⟨capture_valid _ _ h.valid hr hl hm,
    capture_memory _ _ _ _ h.valid hr h.rawExact,
    h.wetExact, h.gainBound, h.gainReady⟩

theorem pushWet_good (raw wet : Nat → Nat) (m : Machine) (n : Nat)
    (h : Good raw wet m) (hn : m.cursor.wetIn+n ≤ m.cursor.rawIn) :
    Good raw wet (pushWet wet m n) :=
  ⟨return_valid _ _ h.valid hn, h.rawExact,
    return_memory _ _ _ _ h.valid hn h.wetExact,
    h.gainBound, fun hg =>
      Nat.le_trans (h.gainReady hg) (Nat.le_add_right _ _)⟩

theorem no_wet_gain_zero (raw wet : Nat → Nat) (m : Machine)
    (h : Good raw wet m) (hn : m.cursor.wetIn ≤ m.cursor.rawOut) :
    m.gain = 0 := by
  cases Nat.eq_zero_or_pos m.gain with
  | inl hz => exact hz
  | inr hp =>
    have hlt : m.cursor.rawOut < m.cursor.rawOut + m.gain :=
      Nat.add_le_add_left hp m.cursor.rawOut
    exact False.elim (Nat.lt_irrefl _ (Nat.lt_of_lt_of_le hlt
      (Nat.le_trans (h.gainReady hp) hn)))

theorem next_gain_ready (m : Machine) (h : m.cursor.rawOut < m.cursor.wetIn) :
    (m.cursor.rawOut + 1) + nextGain m ≤ m.cursor.wetIn := by
  have hn : m.cursor.rawOut+1 ≤ m.cursor.wetIn := h
  calc
    (m.cursor.rawOut+1)+nextGain m ≤
        (m.cursor.rawOut+1)+(m.cursor.wetIn-(m.cursor.rawOut+1)) :=
      Nat.add_le_add_left (gainStep_ready _ _) _
    _ = (m.cursor.wetIn-(m.cursor.rawOut+1))+(m.cursor.rawOut+1) :=
      Nat.add_comm _ _
    _ = m.cursor.wetIn := sub_add_cancel_exact _ _ hn

theorem consumeWet_good (raw wet : Nat → Nat) (m : Machine)
    (h : Good raw wet m) (hr : m.cursor.rawOut < m.cursor.wetIn) :
    Good raw wet (consumeWet m) :=
  ⟨renderWet_valid _ h.valid hr,
    discard_preserves _ _ _ _ _ _ (Nat.le_add_right _ _) h.rawExact,
    discard_preserves _ _ _ _ _ _ (Nat.le_add_right _ _) h.wetExact,
    gainStep_bound _ _, fun _ => next_gain_ready m hr⟩

theorem consumeDry_good (raw wet : Nat → Nat) (m : Machine)
    (h : Good raw wet m) (hn : m.cursor.wetIn ≤ m.cursor.rawOut)
    (hr : m.cursor.rawOut < m.cursor.rawIn) :
    Good raw wet (consumeDry m) := by
  refine ⟨renderDry_valid _ h.valid hn hr,
    discard_preserves _ _ _ _ _ _ (Nat.le_add_right _ _) h.rawExact,
    h.wetExact, h.gainBound, ?_⟩
  intro hp
  change 0 < m.gain at hp
  rw [no_wet_gain_zero raw wet m h hn] at hp
  exact False.elim (Nat.lt_irrefl 0 hp)

structure Sample where
  event : Publication
  gain : Nat
  value : Nat

-- Native active_read uses rawOut for both rings. Record the logical
-- wet cursor separately; its alignment is a theorem, not assumed.
def wetSample (m : Machine) : Sample :=
  ⟨⟨m.cursor.rawOut, some m.cursor.wetOut⟩, nextGain m,
    blend (m.rawMem (slot capacity m.cursor.rawOut))
      (m.wetMem (slot capacity m.cursor.rawOut)) (nextGain m)⟩

def drySample (m : Machine) : Sample :=
  ⟨⟨m.cursor.rawOut, none⟩, 0, m.rawMem (slot capacity m.cursor.rawOut)⟩

def ideal (raw wet : Nat → Nat) (e : Sample) : Nat :=
  match e.event.wetCoordinate with
  | none => raw e.event.coordinate
  | some w => blend (raw e.event.coordinate) (wet w) e.gain

def Correct (raw wet : Nat → Nat) (e : Sample) : Prop :=
  aligned e.event ∧ e.value = ideal raw wet e ∧ e.gain ≤ fade

theorem wet_sample_correct (raw wet : Nat → Nat) (m : Machine)
    (h : Good raw wet m) (hr : m.cursor.rawOut < m.cursor.wetIn) :
    Correct raw wet (wetSample m) := by
  have ha := wet_ready_cursor m.cursor h.valid hr
  refine ⟨ha, ?_, gainStep_bound _ _⟩
  change blend (m.rawMem (slot capacity m.cursor.rawOut))
    (m.wetMem (slot capacity m.cursor.rawOut)) (nextGain m) =
    blend (raw m.cursor.rawOut) (wet m.cursor.wetOut) (nextGain m)
  rw [raw_read_exact _ _ _ (Nat.le_trans hr h.valid.wetOrder) h.rawExact,
    wet_read_exact _ _ _ h.valid hr h.wetExact, ha]

theorem dry_sample_correct (raw wet : Nat → Nat) (m : Machine)
    (h : Good raw wet m) (hr : m.cursor.rawOut < m.cursor.rawIn) :
    Correct raw wet (drySample m) :=
  ⟨True.intro, raw_read_exact _ _ _ hr h.rawExact, Nat.zero_le _⟩

theorem correct_zero_gain (raw wet : Nat → Nat) (e : Sample)
    (h : Correct raw wet e) (hz : e.gain = 0) :
    e.value = raw e.event.coordinate := by
  rw [h.2.1]
  unfold ideal
  cases he : e.event.wetCoordinate with
  | none => rfl
  | some w =>
    change blend (raw e.event.coordinate) (wet w) e.gain = raw e.event.coordinate
    exact (congrArg (fun g : Nat => blend (raw e.event.coordinate) (wet w) g) hz).trans
      (blend_zero (raw e.event.coordinate) (wet w))

theorem correct_pcm_range (raw wet : Nat → Nat) (e : Sample)
    (h : Correct raw wet e)
    (hr : ∀ a, raw a ≤ pcmMax) (hw : ∀ a, wet a ≤ pcmMax) :
    e.value ≤ pcmMax := by
  rw [h.2.1]
  unfold ideal
  cases he : e.event.wetCoordinate with
  | none => exact hr _
  | some w => exact blend_pcm16_range _ _ _ (hr _) (hw _) h.2.2

inductive Action (raw wet : Nat → Nat) : Machine → Option Sample → Machine → Prop where
  | capture (m : Machine) (n : Nat) (pos : 0 < n)
      (hr : m.cursor.rawIn+n ≤ m.cursor.rawOut+capacity)
      (hl : m.cursor.rawIn+n ≤ m.cursor.wetIn+capacity)
      (hm : m.cursor.rawIn+n ≤ counterMax) :
      Action raw wet m none (pushRaw raw m n)
  | returned (m : Machine) (first n : Nat) (offset : first = m.cursor.wetIn)
      (pos : 0 < n) (packet : n ≤ 512)
      (hn : m.cursor.wetIn+n ≤ m.cursor.rawIn)
      (hf : m.cursor.wetIn+n ≤ m.cursor.wetOut+capacity) :
      Action raw wet m none (pushWet wet m n)
  | wetOutput (m : Machine) (hr : m.cursor.rawOut < m.cursor.wetIn) :
      Action raw wet m (some (wetSample m)) (consumeWet m)
  | dryOutput (m : Machine) (hn : m.cursor.wetIn ≤ m.cursor.rawOut)
      (hr : m.cursor.rawOut < m.cursor.rawIn) (hz : m.gain = 0) :
      Action raw wet m (some (drySample m)) (consumeDry m)
  | startup (m : Machine) : Action raw wet m none m

theorem action_good {raw wet : Nat → Nat} {m t : Machine} {e : Option Sample}
    (a : Action raw wet m e t) (h : Good raw wet m) : Good raw wet t := by
  cases a with
  | capture n _ hr hl hm => exact pushRaw_good _ _ _ n h hr hl hm
  | returned _ n _ _ _ hn _ => exact pushWet_good _ _ _ n h hn
  | wetOutput hr => exact consumeWet_good _ _ _ h hr
  | dryOutput hn hr _ => exact consumeDry_good _ _ _ h hn hr
  | startup => exact h

theorem action_correct {raw wet : Nat → Nat} {m t : Machine} {e : Sample}
    (a : Action raw wet m (some e) t) (h : Good raw wet m) : Correct raw wet e := by
  cases a with
  | wetOutput hr => exact wet_sample_correct _ _ _ h hr
  | dryOutput _ hr _ => exact dry_sample_correct _ _ _ h hr

theorem action_project {raw wet : Nat → Nat} {m t : Machine} {e : Option Sample}
    (a : Action raw wet m e t) : Step m.cursor (e.map Sample.event) t.cursor := by
  cases a with
  | capture n pos hr hl hm => exact Step.captured _ n pos hr hl hm
  | returned first n off pos packet hn hf => exact Step.returned _ first n off pos packet hn hf
  | wetOutput hr => exact Step.wet _ hr
  | dryOutput hn hr _ => exact Step.dry _ hn hr
  | startup => exact Step.startup _

inductive History (raw wet : Nat → Nat) : Machine → List Sample → Machine → Prop where
  | nil (m : Machine) : History raw wet m [] m
  | silent {m t u : Machine} {es : List Sample} :
      Action raw wet m none t → History raw wet t es u → History raw wet m es u
  | emit {m t u : Machine} {es : List Sample} {e : Sample} :
      Action raw wet m (some e) t → History raw wet t es u → History raw wet m (e::es) u

def allCorrect (raw wet : Nat → Nat) : List Sample → Prop
  | [] => True
  | e::es => Correct raw wet e ∧ allCorrect raw wet es

theorem history_good {raw wet : Nat → Nat} {m t : Machine} {es : List Sample}
    (run : History raw wet m es t) (h : Good raw wet m) : Good raw wet t := by
  induction run with
  | nil => exact h
  | silent a _ ih => exact ih (action_good a h)
  | emit a _ ih => exact ih (action_good a h)

theorem history_correct {raw wet : Nat → Nat} {m t : Machine} {es : List Sample}
    (run : History raw wet m es t) (h : Good raw wet m) : allCorrect raw wet es := by
  induction run with
  | nil => exact True.intro
  | silent a _ ih => exact ih (action_good a h)
  | emit a _ ih => exact ⟨action_correct a h, ih (action_good a h)⟩

theorem history_project {raw wet : Nat → Nat} {m t : Machine} {es : List Sample}
    (run : History raw wet m es t) : Run m.cursor (es.map Sample.event) t.cursor := by
  induction run with
  | nil => exact Run.nil _
  | silent a _ ih => exact Run.silent (action_project a) ih
  | emit a _ ih => exact Run.emit (action_project a) ih

theorem composed_contract (raw wet rm wm : Nat → Nat) (t : Machine) (es : List Sample)
    (run : History raw wet (initial rm wm) es t) :
    Good raw wet t ∧ allCorrect raw wet es ∧
    contiguous 0 t.cursor.rawOut (es.map Sample.event) ∧
    allAligned (es.map Sample.event) := by
  have h := initial_good raw wet rm wm
  have p := history_project run
  exact ⟨history_good run h, history_correct run h,
    run_contiguous p, run_aligned p empty_valid⟩

#print axioms initial_good
#print axioms pushRaw_good
#print axioms pushWet_good
#print axioms no_wet_gain_zero
#print axioms next_gain_ready
#print axioms consumeWet_good
#print axioms consumeDry_good
#print axioms wet_sample_correct
#print axioms dry_sample_correct
#print axioms correct_zero_gain
#print axioms correct_pcm_range
#print axioms action_good
#print axioms action_correct
#print axioms action_project
#print axioms history_good
#print axioms history_correct
#print axioms history_project
#print axioms composed_contract

end CueWire.F02.Final

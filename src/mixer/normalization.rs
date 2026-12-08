//! M8.1 normalization gain policy, NOT a loudness measurement implementation.
//! Inputs must come from an independently validated integrated-loudness and
//! true-peak analyzer of the exact decoded track. No AGC or sample processing.
use super::engine::TrackGain;

pub const TARGET_LUFS: f64 = -20.0; // game send, unchanged
pub const LOCAL_TARGET_LUFS: f64 = -8.3;
pub const HEADROOM_DBTP: f64 = -3.0;
pub const MAX_BOOST_DB: f64 = 6.0;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Measurement {
    pub integrated_lufs: f64,
    pub true_peak_dbtp: f64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error { InvalidMeasurement, InvalidPolicyResult }

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Plan {
    pub gain: TrackGain,
    pub applied_db: f64,
    pub desired_db: f64,
    pub boost_limited: bool,
    pub peak_limited: bool,
}

/// One fixed gain for the whole track, before local/send branching.
/// Never boosts a silent or unmeasured file: nonfinite/ungated reports
/// are refused. Caller can explicitly choose a bypass policy instead.
/// Target refers to the measured track channel layout, NOT the mono
/// downmix after user gain, cancellation, limiter or master gain.
pub fn plan(m: Measurement) -> Result<Plan, Error> { plan_at(m,TARGET_LUFS) }
pub fn plan_local(m: Measurement) -> Result<Plan, Error> { plan_at(m,LOCAL_TARGET_LUFS) }
fn plan_at(m: Measurement,target:f64) -> Result<Plan, Error> {
    if !m.integrated_lufs.is_finite() || !m.true_peak_dbtp.is_finite()
        || !(-150.0..=30.0).contains(&m.integrated_lufs)
        || !(-150.0..=30.0).contains(&m.true_peak_dbtp) {
        return Err(Error::InvalidMeasurement);
    }
    let desired = target - m.integrated_lufs;
    let boosted = desired.min(MAX_BOOST_DB);
    let peak_cap = HEADROOM_DBTP - m.true_peak_dbtp;
    let applied = boosted.min(peak_cap);
    let gain=TrackGain::new(10.0_f64.powf(applied / 20.0))
        .map_err(|_| Error::InvalidPolicyResult)?;
    Ok(Plan {
        gain, applied_db: applied, desired_db: desired,
        boost_limited: desired > MAX_BOOST_DB,
        peak_limited: boosted > peak_cap,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn p(l:f64,t:f64)->Plan {
        plan(Measurement{integrated_lufs:l,true_peak_dbtp:t}).unwrap()
    }
    #[test]
    fn loud_track_attenuated_without_changing_dynamics() {
        let x=p(-8.,-0.1);
        assert_eq!(x.applied_db,-12.);
        assert_eq!(x.gain.value(),10.0_f64.powf(-12./20.));
        assert!(!x.peak_limited && !x.boost_limited);
    }
    #[test]
    fn quiet_track_boost_is_bounded() {
        let x=p(-35.,-20.);
        assert_eq!(x.applied_db,6.);
        assert!(x.boost_limited && !x.peak_limited);
    }
    #[test]
    fn high_crest_factor_prevents_reaching_target() {
        let x=p(-26.,-1.);
        assert_eq!(x.desired_db,6.);
        assert_eq!(x.applied_db,-2.);
        assert!(x.peak_limited);
    }
    #[test]
    fn both_bounds_and_target_hold_for_integer_measurement_grid() {
        for l in -100..=10 {
            for t in -100..=10 {
                let x=p(l as f64,t as f64);
                assert!(x.applied_db<=x.desired_db);
                assert!(x.applied_db<=MAX_BOOST_DB);
                assert!(x.applied_db+t as f64<=HEADROOM_DBTP);
                assert!(x.gain.value()>0. && x.gain.value()<=2.);
            }
        }
    }
    #[test]
    fn local_target_preserves_peak_and_boost_limits(){
        let x=Measurement{integrated_lufs:-8.3,true_peak_dbtp:1.4};
        let a=plan(x).unwrap();let b=plan_local(x).unwrap();
        assert_eq!(b.desired_db,0.);
        assert_eq!(b.applied_db,-4.4);
        assert!(b.peak_limited);
        assert!(b.applied_db>a.applied_db);
        let quiet=plan_local(Measurement{integrated_lufs:-40.,true_peak_dbtp:-20.}).unwrap();
        assert_eq!(quiet.applied_db,6.);
    }
    #[test]
    fn silence_and_invalid_measurements_are_not_guessed() {
        for v in [f64::NEG_INFINITY,f64::INFINITY,f64::NAN,-151.,31.] {
            assert!(plan(Measurement{integrated_lufs:v,true_peak_dbtp:-3.}).is_err());
            assert!(plan(Measurement{integrated_lufs:-20.,true_peak_dbtp:v}).is_err());
        }
    }
}

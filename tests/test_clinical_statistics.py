import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from clinical_statistics import statistical_conflicts

def test_conflicting_reported_age_coefficient_is_not_waved_through():
    assert statistical_conflicts('odds ratio of 8.107 (95% CI 1.166-56.354, P=0.334)')

def test_consistent_null_and_inverse_association_remain_distinct():
    assert not statistical_conflicts('OR 1.624 (95% CI 0.553–4.772, P=0.378)')
    assert not statistical_conflicts('OR 0.746 (95% CI 0.657–0.847, P<0.001)')

def test_significant_p_with_interval_spanning_null_requires_review():
    assert statistical_conflicts('OR 1.624 (95% CI 0.553–4.772, P=0.016)')

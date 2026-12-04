from datetime import date, timedelta

from app.llm.eligibility import (
    graduation_year_from_cv,
    has_graduation_mismatch,
    posting_graduation_years,
)
from app.llm.evaluator import validate_evaluations
from app.search.base import RawPosting
from app.search.verifier import VerifiedPosting


def test_graduation_year_from_cv_handles_explicit_and_inferred_years():
    assert graduation_year_from_cv("Expected Graduation: May 2029 | GPA: 3.9") == 2029
    assert graduation_year_from_cv("Class of 2029") == 2029
    assert graduation_year_from_cv("Will complete sophomore year in 2027") == 2029
    assert graduation_year_from_cv("No education section") is None


def test_posting_graduation_years_ignores_program_year_titles():
    years = posting_graduation_years(
        "2027 Summer Intern - Mechanical Engineering. "
        "Candidates with an expected graduation date between December 2027 and June 2028."
    )
    assert years == {2027, 2028}


def test_posting_graduation_years_expands_ranges():
    assert posting_graduation_years("Graduating year: 2027-2029") == {2027, 2028, 2029}


def test_graduation_mismatch_uses_cv_year_against_posting_range():
    assert has_graduation_mismatch(
        "Expected Graduation: May 2029",
        "Expected graduation date between December 2027 and June 2028.",
    )
    assert not has_graduation_mismatch(
        "Expected Graduation: May 2029",
        "Open to students graduating between December 2028 and August 2029.",
    )


def test_validate_evaluations_rejects_explicit_graduation_mismatch():
    posting = RawPosting(
        title="2027 Summer Intern - Mechanical Engineering",
        company="Shield AI",
        url="https://example.com/shield-ai-intern",
        snippet="2027 Summer Intern",
        source="test",
    )
    posted = date.today() - timedelta(days=2)
    candidate = VerifiedPosting(
        posting=posting,
        posted_date=posted,
        days_ago=2,
        date_verified=True,
        posted_text=posted.isoformat(),
        page_text="Expected graduation date between December 2027 and June 2028.",
    )
    payload = {
        "evaluations": [{
            "index": 0,
            "url": candidate.posting.url,
            "eligibility_status": "eligible",
            "match_rank": 10,
            "reason": "Strong CAD and FEA experience but graduation window does not match.",
            "category": "engineering",
        }]
    }

    accepted, skipped = validate_evaluations(payload, [candidate], 2029)
    assert accepted == []
    assert skipped == 1

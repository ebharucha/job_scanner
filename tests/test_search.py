from datetime import date, timedelta

from app.llm.evaluator import normalize_category, validate_evaluations
from app.search.base import (
    RawPosting,
    TRACKS,
    build_queries,
    canonical_job_key,
    clean_role_title,
    is_generic_job_url,
    is_generic_listing,
    is_job_posting_url,
    is_same_job,
    is_search_result_match,
    normalize_url,
)
from app.search.verifier import VerifiedPosting, parse_date


def make_candidate(url: str, *, verified: bool, days_ago: int = 2) -> VerifiedPosting:
    posting = RawPosting(
        title="Mechanical Engineering Intern",
        company="Aero Corp",
        url=url,
        snippet="Requires rising juniors. CAD, SolidWorks, FEA.",
        source="test",
    )
    if verified:
        posted = date.today() - timedelta(days=days_ago)
        return VerifiedPosting(
            posting=posting,
            posted_date=posted,
            days_ago=days_ago,
            date_verified=True,
            posted_text=f"{posted.isoformat()} ({days_ago} days ago)",
            page_text="Mechanical engineering internship CAD SolidWorks",
        )
    return VerifiedPosting(
        posting=posting,
        posted_date=None,
        days_ago=None,
        date_verified=False,
        posted_text="Date not verifiable from source",
        page_text="Mechanical engineering internship CAD SolidWorks",
    )


def test_default_tracks_include_technical_non_engineering():
    assert "Financial Services" in TRACKS
    assert "Technology Services" in TRACKS
    assert "Quantitative Finance" in TRACKS


def test_build_queries_uses_cv_graduation_year_and_target_regions():
    queries = build_queries("", graduation_year=2029)
    assert len(queries) == len(TRACKS)
    assert any("class of 2029" in query for query in queries)
    assert all("USA Singapore" in query for query in queries)


def test_normalize_url_removes_tracking_params():
    a = normalize_url("https://Example.com/jobs/123/?utm_source=google&id=7")
    b = normalize_url("https://example.com/jobs/123?id=7")
    assert a == b
    assert normalize_url("javascript:alert(1)") == ""


def test_canonical_job_key_and_same_job_detect_aggregator_duplicates():
    assert not is_same_job(
        "Summer Mechanical Engineer Intern - CAD & Prototyping",
        "Entegris, Inc.",
        "San Luis Obispo, CA",
        "Engineering Intern Summer 2027",
        "Howmet Aerospace",
        "Rochester, NY",
    )
    assert is_same_job(
        "Engineering Intern Summer 2027",
        "Howmet Aerospace",
        "Rochester, NY",
        "Engineering Intern - Summer 2027 | Howmet Aerospace",
        "Howmet Aerospace Inc",
        "Rochester, New York",
    )


def test_generic_listing_filter_keeps_specific_roles():
    assert is_generic_listing("Internship Jobs")
    assert is_generic_listing("Summer 2028 Internships")
    assert is_generic_listing("Sierra Space Internship Program")
    assert is_generic_listing("Students & Early Career Internships")
    assert is_generic_listing("Internships & Apprenticeships")
    assert is_generic_listing(
        "2027 Summer Internship (Engineering, Marketing, Finance, Sales, IT, R&D, HR, Operations)"
    )
    assert not is_generic_listing("Engineering Intern Summer 2027")
    assert not is_generic_listing("Mechanical Engineering Internship Program")
    assert not is_generic_listing("2027 Summer Internship - IT (Infrastructure, Analytics, AI)")
    assert not is_generic_listing("Summer Mechanical Engineer Intern - CAD & Prototyping")


def test_role_title_cleanup_removes_aggregator_suffixes():
    assert clean_role_title(
        "2028 Investment Banking Summer Financial Analyst (Class of 2029) \ufffd Chicago",
        "Houlihan Lokey",
    ) == "2028 Investment Banking Summer Financial Analyst (Class of 2029) – Chicago"
    assert clean_role_title(
        "Manufacturing Engineering Intern (Summer 2027) | RTX | TalentHub", "RTX"
    ) == "Manufacturing Engineering Intern (Summer 2027)"
    assert clean_role_title(
        "2027 Summer Internship (Engineering, Marketing) at Marmon – Milford, NH | newgrad.ai",
        "Marmon",
    ) == "2027 Summer Internship (Engineering, Marketing)"


def test_job_url_checks_reject_non_postings_and_browse_pages():
    assert is_job_posting_url(
        "https://careers.gevernova.com/ge-vernova-nuclear-manufacturing-intern-summer-2027/job/R5060062"
    )
    assert is_job_posting_url(
        "https://www.hbcunetwork.com/cgi-bin/cp2/jobs/searchJobs.cgi?job_id=35313415"
    )
    assert not is_job_posting_url(
        "https://www.scholarshiptab.com/african-students/in/united-states/fully-funded"
    )
    assert not is_job_posting_url("https://www.instagram.com/p/DgWkfp_CV6L")
    assert is_generic_job_url("https://roboticsconnected.com/jobs/internships")
    assert is_generic_job_url("https://careers.example.com")
    assert not is_generic_job_url("https://jobs.example.com/job/EB00075405")


def test_search_result_match_allows_opaque_job_ids_but_rejects_mismatch():
    assert is_search_result_match(
        "Defense & Intel (D&I) - Mechanical Engineering Internship",
        "KBR",
        "",
        "",
        "https://www.hbcunetwork.com/cgi-bin/cp2/jobs/searchJobs.cgi?job_id=35313415",
    )
    assert not is_search_result_match(
        "Summer Mechanical Engineer Intern - CAD & Prototyping",
        "Howmet Aerospace",
        "",
        "",
        "https://www.internships.com/posting/engineering-intern-summer-2027-howmet-aerospace-1167096694",
    )


def test_search_result_match_rejects_mismatched_page():
    assert not is_search_result_match(
        "Summer Mechanical Engineer Intern - CAD & Prototyping",
        "Howmet Aerospace",
        "Engineering Intern Summer 2027 - HSC",
        "Howmet Aerospace",
    )
    assert is_search_result_match(
        "Engineering Intern Summer 2027",
        "Howmet Aerospace",
        "Engineering Intern Summer 2027 | Howmet Aerospace",
        "Howmet Aerospace",
        "https://www.internships.com/posting/engineering-intern-summer-2027-howmet-aerospace-1167096694",
    )
    assert not is_search_result_match(
        "Summer Mechanical Engineer Intern - CAD & Prototyping | San Luis Obispo",
        "Howmet Aerospace",
        "",
        "",
        "https://www.internships.com/posting/engineering-intern-summer-2027-howmet-aerospace-1167096694",
    )


def test_parse_date_handles_iso_relative_and_garbage():
    assert parse_date("2026-11-28T10:00:00Z") == date(2026, 11, 28)
    assert parse_date("3 days ago") == date.today() - timedelta(days=3)
    assert parse_date("21 days ago") == date.today() - timedelta(days=21)
    assert parse_date("14 days+") == date.today() - timedelta(days=14)
    assert parse_date("3 weeks ago") == date.today() - timedelta(weeks=3)
    assert parse_date("Posted Nov 30") == date(date.today().year, 11, 30)
    assert parse_date("not a date") is None


def test_validate_evaluations_enforces_inclusion_rules():
    eligible = make_candidate("https://a.com/job/1", verified=True)
    unverified = make_candidate("https://a.com/job/2", verified=False)
    unstated = make_candidate("https://a.com/job/3", verified=True)
    ineligible = make_candidate("https://a.com/job/4", verified=True)

    payload = {
        "evaluations": [
            {
                "index": 0, "url": eligible.url, "eligibility_status": "eligible",
                "match_rank": 9, "reason": "SolidWorks and GPA 3.9 match.",
                "category": "engineering", "role_name": "ME Intern", "company": "Aero Corp",
                "location": "Remote",
            },
            {
                "index": 1, "url": unverified.url, "eligibility_status": "eligible",
                "match_rank": 7, "reason": "CAD overlap.", "category": "engineering",
            },
            {
                "index": 2, "url": unstated.url, "eligibility_status": "unstated",
                "match_rank": 8, "reason": "FEA coursework.", "category": "engineering",
            },
            {
                "index": 3, "url": ineligible.url, "eligibility_status": "ineligible",
                "match_rank": 10, "reason": "Strong skills.", "category": "engineering",
            },
        ]
    }
    accepted, skipped = validate_evaluations(payload, [eligible, unverified, unstated, ineligible])

    assert len(accepted) == 2
    assert skipped == 2
    assert accepted[0].match_rank == 9
    assert "Eligibility was not stated" in accepted[1].reason


def test_unverified_rank_eight_is_accepted():
    candidate = make_candidate("https://a.com/job/9", verified=False)
    payload = {
        "evaluations": [{
            "index": 0, "url": candidate.url, "eligibility_status": "eligible",
            "match_rank": 8, "reason": "CAD and FEA projects.",
            "category": "engineering",
        }]
    }
    accepted, skipped = validate_evaluations(payload, [candidate])
    assert len(accepted) == 1 and skipped == 0


def test_category_normalization_falls_back_to_keywords():
    assert normalize_category("nonsense", "robotics and controls engineer") == "engineering"
    assert normalize_category("", "capital markets internship") == "non_engineering"
    assert normalize_category("", "technology services internship") == "non_engineering"
    assert normalize_category("", "financial services analytics internship") == "non_engineering"

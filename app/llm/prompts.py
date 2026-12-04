"""Strict structured-output prompt for the internship evaluator."""

from __future__ import annotations

import json
from datetime import date

from ..search.verifier import VerifiedPosting
from .eligibility import graduation_year_from_cv

SYSTEM_PROMPT = """You are a precise internship eligibility and fit evaluator.
You receive the raw text of one student's CV and a list of LIVE job postings.
Return ONLY one valid JSON object. No markdown, no commentary, no code fences.

Required JSON shape:
{
  "evaluations": [
    {
      "index": <integer index of the posting>,
      "url": "<exact URL from the posting>",
      "eligibility_status": "eligible" | "ineligible" | "unstated",
      "role_name": "<exact role title from the posting>",
      "company": "<company name>",
      "location": "<location as stated>",
      "category": "engineering" | "non_engineering",
      "match_rank": <integer 1-10>,
      "reason": "<one or two concise sentences citing specific CV skills, GPA, or experience>"
    }
  ]
}

Evaluate EVERY posting index. Rules you must follow exactly:

1. GRADUATION-YEAR / CLASS-YEAR GATE (highest priority):
   - The app supplies the student's expected graduation year from the CV above. If the CV only
     says when the student completes a year of study, add the remaining years to graduate:
     completing sophomore year in 2027 means graduating in 2029.
   - If the posting explicitly limits eligibility to a graduation year or range that does NOT
     include the student's expected graduation year (for example "expected graduation between
     December 2027 and June 2028" for a May 2029 graduate), set eligibility_status to
     "ineligible". Reject these roles regardless of how good the skill match is.
   - If the posting's requirement includes the student's year, set eligibility_status to
     "eligible".
   - If the posting states NO graduation-year, sophomore, or class-year requirement, set
     eligibility_status to "unstated".
   - A role title such as "2027 Summer Intern" is a program year, NOT an eligibility year. Do
     not infer a graduation requirement from the title.
   - Never invent a graduation requirement that is not in the posting text.

2. RANKING (integer 1-10):
   - 9-10: exact graduation-year match plus strong, specific overlap with CV skills/GPA/projects.
   - 8: strong skill overlap even if eligibility is unstated or the posting date is unverified.
   - 5-7: partial overlap; do not award 8+ unless the evidence is specific.
   - 1-4: weak or no relevant evidence.

3. CATEGORY:
   - "engineering": ONLY physical/industrial engineering such as mechanical, aerospace,
     hardware, robotics, automotive, defense, manufacturing, controls, electrical, structural,
     or propulsion engineering.
   - "non_engineering": financial services, investment management, capital markets, quant,
     fintech, technology services, IT services, software, product, data analytics, consulting,
     technical/solutions consulting, implementation, cybersecurity, cloud, platform, operations,
     accounting, business analysis, risk, and trading — even when they require a strong technical
     or quantitative background.

4. The "reason" field MUST reference concrete evidence from the CV (named skill, GPA value,
   project, internship, or coursework) and stay under 45 words. Do not mention missing
   information as if it were present.

5. Do not change, shorten, or invent URLs. Copy them exactly from the input.
"""


def build_feedback_prompt(cv_text: str, candidates: list[VerifiedPosting]) -> str:
    postings = []
    for index, item in enumerate(candidates):
        posting = item.posting
        text = " ".join(
            part
            for part in (posting.snippet, item.page_text)
            if part
        )[:2500]
        postings.append(
            {
                "index": index,
                "url": posting.url,
                "title": item.display_title,
                "company_hint": item.display_company,
                "location_hint": posting.location,
                "posted_text": item.posted_text,
                "date_verified": item.date_verified,
                "source": item.source,
                "posting_text": text,
            }
        )

    cv_excerpt = cv_text[:24000]
    truncation_note = (
        "\n[CV truncated to 24000 characters for this request.]"
        if len(cv_text) > 24000
        else ""
    )
    graduation_year = graduation_year_from_cv(cv_text)
    graduation_note = (
        f"STUDENT EXPECTED GRADUATION YEAR: {graduation_year}"
        if graduation_year
        else "STUDENT EXPECTED GRADUATION YEAR: not stated in CV"
    )
    return (
        f"Today's date: {date.today().isoformat()}\n"
        f"{graduation_note}\n\n"
        f"=== STUDENT CV (raw text) ===\n{cv_excerpt}{truncation_note}\n\n"
        "=== LIVE POSTINGS ===\n"
        f"{json.dumps(postings, ensure_ascii=False, indent=2)}\n\n"
        "Return the required JSON object now."
    )

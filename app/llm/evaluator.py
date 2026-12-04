"""LLM call and deterministic validation of structured output."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import requests

from ..config import get_settings
from ..search.base import clean_role_title, normalize_url
from ..search.verifier import VerifiedPosting
from .eligibility import graduation_year_from_cv, posting_graduation_years
from .prompts import SYSTEM_PROMPT, build_feedback_prompt

ENGINEERING_TERMS = (
    "mechanical", "aerospace", "hardware", "robot", "systems engineer", "system engineer",
    "automotive", "defense", "manufactur", "structural", "thermal", "controls", "electrical",
    "propulsion", "mechatron", "avionics", "aeronaut",
)
NON_ENGINEERING_TERMS = (
    "finance", "financial services", "capital market", "quant", "software", "product",
    "data analytic", "analytics", "consult", "account", "investment", "trading", "risk",
    "business", "asset management", "fintech", "technology services", "information technology",
    "it services", "technical analyst", "solutions consultant", "implementation",
    "cybersecurity", "cloud", "platform", "operations", "business analyst",
)


class LLMError(RuntimeError):
    pass


@dataclass
class AcceptedRole:
    verified: VerifiedPosting
    role_name: str
    company: str
    location: str
    url: str
    match_rank: int
    reason: str
    category: str
    posted_text: str


def normalize_category(value: object, haystack: str) -> str:
    text = str(value or "").strip().lower()
    if text in ("engineering", "non_engineering", "non-engineering"):
        return "engineering" if text == "engineering" else "non_engineering"
    lower = haystack.lower()
    if any(term in lower for term in ENGINEERING_TERMS):
        return "engineering"
    if any(term in lower for term in NON_ENGINEERING_TERMS):
        return "non_engineering"
    return "non_engineering"


def _extract_json(content: object) -> dict:
    if not isinstance(content, str):
        content = json.dumps(content)
    text = content.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        text = text[start : end + 1]
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"LLM did not return valid JSON: {exc}") from exc
    if isinstance(payload, list):
        return {"evaluations": payload}
    if not isinstance(payload, dict):
        raise LLMError("LLM JSON response was not an object.")
    return payload


def call_llm(system_prompt: str, user_prompt: str) -> dict:
    settings = get_settings()
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key.strip():
        headers["Authorization"] = f"Bearer {settings.llm_api_key.strip()}"

    body: dict = {
        "model": settings.llm_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
    }
    try:
        response = requests.post(
            settings.chat_completions_url,
            headers=headers,
            json=body,
            timeout=settings.llm_timeout_seconds,
        )
        if response.status_code == 400 and "response_format" in response.text.lower():
            body.pop("response_format", None)
            response = requests.post(
                settings.chat_completions_url,
                headers=headers,
                json=body,
                timeout=settings.llm_timeout_seconds,
            )
        response.raise_for_status()
        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError(f"Unexpected LLM response structure: {exc}") from exc
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "?"
        message = ""
        if exc.response is not None:
            try:
                payload = exc.response.json()
                message = str((payload.get("error") or {}).get("message") or "")
            except (ValueError, AttributeError):
                message = ""
        if status == 401:
            raise LLMError(
                "LLM endpoint returned 401 Unauthorized. Set LLM_API_KEY in .env to a valid "
                "key for this endpoint — gpt-5.6-luna requires authentication — or switch "
                "LLM_MODEL to a model available without a key, then restart the app."
            ) from exc
        if status == 429:
            raise LLMError(
                f"LLM usage limit reached (429). {message or 'Add a valid LLM_API_KEY or retry later.'}"
            ) from exc
        raise LLMError(f"LLM endpoint returned {status}: {message or 'request rejected'}") from exc
    except requests.RequestException as exc:
        raise LLMError(f"LLM request failed: {exc}") from exc
    return _extract_json(content)


def validate_evaluations(
    payload: dict,
    candidates: list[VerifiedPosting],
    cv_graduation_year: int | None = None,
) -> tuple[list[AcceptedRole], int]:
    """Apply the user's inclusion rules deterministically after the LLM responds."""
    evaluations = payload.get("evaluations")
    if not isinstance(evaluations, list):
        raise LLMError("LLM response is missing an 'evaluations' array.")

    by_index = {index: item for index, item in enumerate(candidates)}
    by_url = {normalize_url(item.url): item for item in candidates if normalize_url(item.url)}
    accepted: list[AcceptedRole] = []
    skipped = 0

    for evaluation in evaluations:
        if not isinstance(evaluation, dict):
            skipped += 1
            continue
        candidate: VerifiedPosting | None = None
        try:
            index = int(evaluation.get("index"))
            candidate = by_index.get(index)
        except (TypeError, ValueError):
            pass
        if candidate is None:
            candidate = by_url.get(normalize_url(str(evaluation.get("url") or "")))
        if candidate is None:
            skipped += 1
            continue

        # Deterministic graduation-year gate overrides the LLM. A title such as
        # "2027 Summer Intern" is not an eligibility rule; only graduation/class
        # language in the posting body is considered.
        posting = candidate.posting
        posting_text = " ".join((posting.title, posting.snippet, candidate.page_text))
        required_years = posting_graduation_years(posting_text)
        if cv_graduation_year and required_years and cv_graduation_year not in required_years:
            skipped += 1
            continue

        raw_status = str(evaluation.get("eligibility_status") or "").strip().lower()
        if raw_status in ("ineligible", "not eligible", "ineligible_student", "no", "false"):
            status = "ineligible"
        elif raw_status in ("eligible", "yes", "true"):
            status = "eligible"
        else:
            status = "unstated"
        explicit_eligible = evaluation.get("eligible")
        if explicit_eligible is False or str(explicit_eligible).strip().lower() == "false":
            status = "ineligible"
        elif explicit_eligible is True and status == "unstated":
            status = "eligible"

        # Rule 1: explicit graduation-year / class-year mismatches are always rejected.
        if status == "ineligible":
            skipped += 1
            continue

        try:
            rank = int(evaluation.get("match_rank"))
        except (TypeError, ValueError):
            skipped += 1
            continue
        rank = max(1, min(10, rank))

        # Rule 2: unstated eligibility OR unverified posting date needs rank >= 8.
        if status == "unstated" and rank < 8:
            skipped += 1
            continue
        if not candidate.date_verified and rank < 8:
            skipped += 1
            continue

        reason = str(evaluation.get("reason") or "").strip()
        if not reason:
            skipped += 1
            continue
        if status == "unstated":
            reason += " Eligibility was not stated in the posting; included on strong match."
        if not candidate.date_verified:
            reason += " Posting date could not be verified; included on strong match."

        location = str(evaluation.get("location") or posting.location or "Not specified").strip()
        company = str(candidate.display_company or evaluation.get("company") or "").strip()
        if not company:
            host = posting.url.split("//")[-1].split("/")[0].lower()
            company = host.removeprefix("www.") or "Company not stated"
        title = clean_role_title(
            candidate.display_title or evaluation.get("role_name") or "Internship",
            company,
            location,
        ) or "Internship"
        haystack = " ".join((title, posting.snippet, candidate.page_text))
        category = normalize_category(evaluation.get("category"), haystack)

        posted_text = candidate.posted_text
        if not candidate.date_verified:
            posted_text = f"{posted_text}; included by rank {rank}+"

        accepted.append(
            AcceptedRole(
                verified=candidate,
                role_name=title,
                company=company[:200],
                location=location[:200],
                url=posting.url,
                match_rank=rank,
                reason=reason[:1200],
                category=category,
                posted_text=posted_text,
            )
        )
    return accepted, skipped


def evaluate(cv_text: str, candidates: list[VerifiedPosting]) -> tuple[list[AcceptedRole], int]:
    if not candidates:
        return [], 0
    payload = call_llm(SYSTEM_PROMPT, build_feedback_prompt(cv_text, candidates))
    return validate_evaluations(payload, candidates, graduation_year_from_cv(cv_text))

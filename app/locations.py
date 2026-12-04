"""Location gating for USA and Singapore opportunities."""

from __future__ import annotations

import re

# Case-insensitive country/city/region names.
_US_TEXT_PATTERNS = [
    r"\bunited states\b",
    r"\bUSA\b",
    r"\bU\.?S\.?A?\.?(?![A-Za-z])",
    r"\bAmerica\b",
    r"\bUS\b",
    r"\bremote\s*[-–—(]?\s*US\b",
    r"\bNew York\b|\bNYC\b",
    r"\bSan Francisco\b|\bBay Area\b",
    r"\bSeattle\b|\bBoston\b|\bAustin\b|\bChicago\b",
    r"\bLos Angeles\b|\bSan Diego\b|\bHouston\b|\bDenver\b",
    r"\bAlabama\b|\bAlaska\b|\bArizona\b|\bArkansas\b|\bCalifornia\b|\bColorado\b",
    r"\bConnecticut\b|\bDelaware\b|\bFlorida\b|\bGeorgia\b|\bHawaii\b|\bIdaho\b",
    r"\bIllinois\b|\bIndiana\b|\bIowa\b|\bKansas\b|\bKentucky\b|\bLouisiana\b",
    r"\bMaine\b|\bMaryland\b|\bMassachusetts\b|\bMichigan\b|\bMinnesota\b",
    r"\bMississippi\b|\bMissouri\b|\bMontana\b|\bNebraska\b|\bNevada\b",
    r"\bNew Hampshire\b|\bNew Jersey\b|\bNew Mexico\b|\bNew York\b|\bNorth Carolina\b",
    r"\bNorth Dakota\b|\bOhio\b|\bOklahoma\b|\bOregon\b|\bPennsylvania\b",
    r"\bRhode Island\b|\bSouth Carolina\b|\bSouth Dakota\b|\bTennessee\b|\bTexas\b",
    r"\bUtah\b|\bVermont\b|\bVirginia\b|\bWashington\b|\bWest Virginia\b",
    r"\bWisconsin\b|\bWyoming\b|\bDistrict of Columbia\b|\bWashington,? D\.?C\.?\b",
    r"\bCambridge\b|\bPalo Alto\b|\bMountain View\b|\bMenlo Park\b",
]

# State abbreviations are matched case-sensitively so ordinary words such as
# "in", "or", and "me" are not mistaken for Indiana, Oregon, and Maine.
_US_STATE_PATTERN = (
    r"\b(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|"
    r"NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b"
)

_SG_PATTERNS = [
    r"\bSingapore\b",
    r"\bS\.?G\.?(?![A-Za-z])",
    r"\bremote\s*[-–—(]?\s*SG\b",
]

_US_TEXT_RE = re.compile("|".join(_US_TEXT_PATTERNS), re.I)
_US_STATE_RE = re.compile(_US_STATE_PATTERN)
_SG_RE = re.compile("|".join(_SG_PATTERNS), re.I)


def region_label(location: str) -> str:
    text = (location or "").strip()
    if _SG_RE.search(text):
        return "Singapore"
    if _US_TEXT_RE.search(text) or _US_STATE_RE.search(text):
        return "USA"
    return "Other"


def is_target_location(location: str) -> bool:
    return region_label(location) != "Other"

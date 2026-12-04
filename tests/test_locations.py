import pytest

from app.locations import is_target_location, region_label


@pytest.mark.parametrize(
    "location, expected",
    [
        ("New York, NY", "USA"),
        ("Remote - US", "USA"),
        ("San Francisco, CA", "USA"),
        ("Singapore", "Singapore"),
        ("Remote (SG)", "Singapore"),
        ("London, UK", "Other"),
        ("Bangalore, India", "Other"),
        ("", "Other"),
        ("Internships in London", "Other"),
        ("Work from anywhere", "Other"),
    ],
)
def test_region_label(location, expected):
    assert region_label(location) == expected


@pytest.mark.parametrize(
    "location, expected",
    [
        ("Reston, Virginia", True),
        ("Boston, MA", True),
        ("Singapore", True),
        ("Toronto, Canada", False),
    ],
)
def test_is_target_location(location, expected):
    assert is_target_location(location) is expected

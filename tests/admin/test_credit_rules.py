"""v275 (spec v274 B3, B5): the Credit profile's field rules."""
import pytest

from swingbot.admin import credit_rules as rules
from swingbot.core.db.repositories.credit import PROFILE_FIELDS

EMPTY = {"name": None, "headline": None, "location": None, "bio": None,
         "email": None, "phone": None, "links": []}


def _field(body) -> str:
    with pytest.raises(rules.FieldError) as caught:
        rules.validate_profile(body)
    assert caught.value.message
    return caught.value.field


def test_limits_cover_every_text_field_in_profile_order():
    assert tuple(rules.TEXT_LIMITS) + ("links",) == PROFILE_FIELDS
    assert rules.TEXT_LIMITS == {"name": 80, "headline": 120, "location": 80, "bio": 2000,
                                 "email": 254, "phone": 32}
    assert rules.MAX_LINKS == 8


def test_an_empty_body_is_a_full_replacement_with_nothing_set():
    assert rules.validate_profile({}) == EMPTY


def test_text_is_stripped_and_blank_is_unset():
    clean = rules.validate_profile({"name": "  Ada  ", "bio": "one\ntwo", "headline": "   ",
                                    "location": None})
    assert clean["name"] == "Ada" and clean["bio"] == "one\ntwo"
    assert clean["headline"] is None and clean["location"] is None
    assert list(clean) == list(PROFILE_FIELDS)


def test_a_full_profile_passes_unchanged():
    body = {"name": "Ada Example", "headline": "Engineer", "location": "Berlin",
            "bio": "x" * 2000, "email": "ada@example.com", "phone": "+49 (30) 123-45",
            "links": [{"label": "GitHub", "url": "https://github.com/example"}] * 8}
    assert rules.validate_profile(body) == body


@pytest.mark.parametrize("field,limit", sorted(rules.TEXT_LIMITS.items()))
def test_each_text_field_is_capped(field, limit):
    value = "1" * (limit + 1) if field == "phone" else "a" * (limit + 1)
    if field == "email":
        value = "a" * (limit - 11) + "@example.com"
    assert _field({field: value}) == field


@pytest.mark.parametrize("email", ["ada", "ada@", "@example.com", "ada@example",
                                   "a da@example.com", "ada@@example.com"])
def test_a_bad_email_names_the_field(email):
    assert _field({"email": email}) == "email"


@pytest.mark.parametrize("phone", ["+49 30 1234 x5", "call me", "12;34", "1" * 33])
def test_a_bad_phone_names_the_field(phone):
    assert _field({"phone": phone}) == "phone"


@pytest.mark.parametrize("field", ["name", "bio", "email"])
def test_a_non_text_value_names_the_field(field):
    assert _field({field: 42}) == field


def test_an_unknown_key_is_named():
    assert _field({"name": "Ada", "avatar": "x"}) == "avatar"
    assert _field({"updated_at": None}) == "updated_at"


def test_a_body_that_is_not_an_object_is_refused():
    assert _field(["name"]) == "body"
    assert _field(None) == "body"


def test_nine_links_are_refused():
    link = {"label": "Site", "url": "https://example.com"}
    assert _field({"links": [link] * 9}) == "links"


@pytest.mark.parametrize("links,field", [
    ("https://example.com", "links"),
    ([["Site", "https://example.com"]], "links"),
    ([{"label": "Site"}], "links"),
    ([{"label": "Site", "url": "https://example.com", "icon": "x"}], "links"),
    ([{"label": "", "url": "https://example.com"}], "links.0.label"),
    ([{"label": "x" * 41, "url": "https://example.com"}], "links.0.label"),
    ([{"label": "Ok", "url": "https://a.example"},
      {"label": "Site", "url": "http://example.com"}], "links.1.url"),
    ([{"label": "Site", "url": "javascript:alert(1)"}], "links.0.url"),
    ([{"label": "Site", "url": "https://exa mple.com"}], "links.0.url"),
    ([{"label": "Site", "url": "https://e.com/" + "a" * 290}], "links.0.url"),
    ([{"label": 7, "url": "https://example.com"}], "links.0.label"),
])
def test_a_bad_link_names_its_row_and_part(links, field):
    assert _field({"links": links}) == field


def test_a_link_is_stripped():
    clean = rules.validate_profile({"links": [{"label": " GitHub ", "url": " https://g.com/x "}]})
    assert clean["links"] == [{"label": "GitHub", "url": "https://g.com/x"}]


# --- the CV file (spec v274 B5, B6) -------------------------------------------

def test_cv_limits():
    assert rules.CV_MAX_BYTES == 1992294 == int(1.9 * 1024 * 1024)
    assert rules.CV_MAX_BYTES < 2 * 1024 * 1024
    assert rules.PDF_MAGIC == b"%PDF-"
    assert rules.CV_MESSAGE == "CV must be a PDF of at most 1.9 MB"


@pytest.mark.parametrize("data", [
    b"%PDF-1.4\n%%EOF\n",
    b"%PDF-" + b"0" * (rules.CV_MAX_BYTES - 5),
], ids=["small", "at-the-cap"])
def test_a_pdf_within_the_cap_passes(data):
    assert rules.check_cv(data) is None


@pytest.mark.parametrize("data", [
    b"",
    b"PK\x03\x04 not a pdf",
    b" %PDF-1.4 leading space",
    b"%PDF-" + b"0" * (rules.CV_MAX_BYTES - 4),
], ids=["empty", "not-a-pdf", "leading-space", "over-the-cap"])
def test_empty_non_pdf_and_over_cap_files_are_refused(data):
    assert rules.check_cv(data) == rules.CV_MESSAGE


@pytest.mark.parametrize("field", sorted(rules.TEXT_LIMITS))
def test_a_nul_character_names_the_field(field):
    """jsonb cannot store U+0000: refuse it here, or the save 500s."""
    with pytest.raises(rules.FieldError) as err:
        rules.validate_profile({field: "a\x00b"})
    assert err.value.field == field


@pytest.mark.parametrize("part", ["label", "url"])
def test_a_nul_character_in_a_link_names_its_part(part):
    link = {"label": "GitHub", "url": "https://github.com/ada"}
    link[part] += "\x00x"
    with pytest.raises(rules.FieldError) as err:
        rules.validate_profile({"links": [link]})
    assert err.value.field == f"links.0.{part}"

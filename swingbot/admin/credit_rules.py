"""v275 (spec v274 B3, B5): what the Credit page's admin writes accept,
and check_cv() the CV upload's bytes.

Pure: no Flask, no database. The PUT view calls validate_profile() before the
repository (which stores what it is given); FieldError names the field the
client marks inline: a PROFILE_FIELDS key, "links.<i>.label|url", the unknown
key itself, or "body" for a body that is not a JSON object.
"""
from __future__ import annotations

import re
from typing import Any

from swingbot.core.db.repositories.credit import PROFILE_FIELDS

MAX_LINKS = 8
LINK_LABEL_MAX = 40
LINK_URL_MAX = 300

#: Characters per text field, in PROFILE_FIELDS order.
TEXT_LIMITS: dict[str, int] = {"name": 80, "headline": 120, "location": 80, "bio": 2000,
                               "email": 254, "phone": 32}

_LABELS = {"name": "Name", "headline": "Headline", "location": "Location", "bio": "Bio",
           "email": "Email", "phone": "Phone"}
_PATTERNS: dict[str, tuple[re.Pattern[str], str]] = {
    "email": (re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"), "Enter an email like name@example.com."),
    "phone": (re.compile(r"^[0-9 +()\-]{1,32}$"), "Use digits, spaces and + ( ) - only."),
}
_URL = re.compile(r"^https://\S+$")
_NUL = "\x00"  # jsonb cannot store it: the save would 500 instead of 400


class FieldError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def _text(field: str, value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise FieldError(field, f"{_LABELS[field]} must be text.")
    value = value.strip()
    if not value:
        return None
    if _NUL in value:
        raise FieldError(field, f"{_LABELS[field]} must not contain a null character.")
    if len(value) > TEXT_LIMITS[field]:
        raise FieldError(field, f"{_LABELS[field]} must be at most {TEXT_LIMITS[field]} characters.")
    pattern = _PATTERNS.get(field)
    if pattern is not None and not pattern[0].match(value):
        raise FieldError(field, pattern[1])
    return value


def _part(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _link(index: int, item: Any) -> dict[str, str]:
    if not isinstance(item, dict) or set(item) != {"label", "url"}:
        raise FieldError("links", f"Link {index + 1} needs exactly a label and a URL.")
    label, url = _part(item["label"]), _part(item["url"])
    for part, value in (("label", label), ("url", url)):
        if _NUL in value:
            raise FieldError(f"links.{index}.{part}", "Links must not contain a null character.")
    if not 1 <= len(label) <= LINK_LABEL_MAX:
        raise FieldError(f"links.{index}.label", f"Give each link a label of 1-{LINK_LABEL_MAX} characters.")
    if len(url) > LINK_URL_MAX or not _URL.match(url):
        raise FieldError(f"links.{index}.url",
                         f"Link URLs must start with https:// and be at most {LINK_URL_MAX} characters.")
    return {"label": label, "url": url}


def _links(value: Any) -> list[dict[str, str]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise FieldError("links", "Links must be a list.")
    if len(value) > MAX_LINKS:
        raise FieldError("links", f"At most {MAX_LINKS} links.")
    return [_link(index, item) for index, item in enumerate(value)]


def validate_profile(body: object) -> dict:
    """The clean profile for CreditRepository.save_profile(); raises FieldError."""
    if not isinstance(body, dict):
        raise FieldError("body", "Send the profile as a JSON object.")
    for key in body:
        if key not in PROFILE_FIELDS:
            raise FieldError(str(key), f"Unknown field {key!r}.")
    clean: dict[str, Any] = {field: _text(field, body.get(field)) for field in TEXT_LIMITS}
    clean["links"] = _links(body.get("links"))
    return clean


#: 1.9 MiB: under the app's 2 MiB request-body cap (MAX_CONTENT_LENGTH), with
#: ~100 KiB left for the multipart envelope, so a borderline file gets this
#: message instead of the generic 413. The client checks the same number.
CV_MAX_BYTES = 1992294
PDF_MAGIC = b"%PDF-"
CV_MESSAGE = "CV must be a PDF of at most 1.9 MB"


def check_cv(data: bytes) -> str | None:
    """None when `data` is a non-empty PDF within the cap. The declared
    content type and filename are never trusted: the bytes decide."""
    if not data or len(data) > CV_MAX_BYTES or not data.startswith(PDF_MAGIC):
        return CV_MESSAGE
    return None

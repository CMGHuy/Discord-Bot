"""v275 (spec v274 B5): the Credit page's API.

GET  /api/v1/credit     public  profile + CV metadata, never the bytes
GET  /api/v1/credit/cv  public  the PDF; ETag = sha256, 304 answered from metadata
PUT  /api/v1/credit     admin   full replacement, credit_rules.validate_profile
POST /api/v1/credit/cv  admin   multipart "file", credit_rules.check_cv

The public reads are their own view functions with no @require_auth;
swingbot.admin.access.PUBLIC_READS lets them through the access hook for
GET/HEAD only. The admin writes (PUT /credit, POST /credit/cv) are separate
views. Empty tables are a measured answer ("not filled in"), never an error.
"""
from __future__ import annotations

from flask import Response, jsonify, request

from swingbot.admin import credit_rules
from swingbot.core.db.repositories.credit import PROFILE_FIELDS, credit_repo

from . import api_v1, error, iso
from .auth import require_auth
from .conditional import if_none_match_hits

CV_FILENAME = "CV.pdf"

#: Spec v274 B6: the one path the site frames -- the Credit page's CV preview
#: iframe. The browser's PDF viewer needs a same-origin frame and no object-src
#: restriction; the CV is cached privately with revalidation (ETag) instead of
#: api_v1._no_store's no-store (which only setdefaults, so these win). v275 ships
#: ahead of v272: when v272's global header hook lands it must leave this set
#: in place on /api/v1/credit/cv.
PDF_CSP = "frame-ancestors 'self'"
CV_HEADERS: dict[str, str] = {
    "Cache-Control": "private, no-cache",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Content-Security-Policy": PDF_CSP,
}


def cv_payload(meta: dict | None) -> dict:
    if meta is None:
        return {"has_cv": False, "uploaded_at": None, "size_bytes": None}
    return {"has_cv": True, "uploaded_at": iso(meta["uploaded_at"]),
            "size_bytes": meta["size_bytes"]}


def credit_payload(profile: dict, meta: dict | None) -> dict:
    body = {field: profile.get(field) for field in PROFILE_FIELDS}
    body["links"] = list(profile.get("links") or [])
    body["updated_at"] = iso(profile.get("updated_at"))
    body["cv"] = cv_payload(meta)
    return body


@api_v1.route("/credit", methods=["GET"])
def credit_read():
    repo = credit_repo()
    return jsonify(credit_payload(repo.get_profile(), repo.get_cv_meta()))


def _cv_headers(response: Response, etag: str) -> Response:
    response.set_etag(etag)
    response.headers.update(CV_HEADERS)
    disposition = "attachment" if request.args.get("download") == "1" else "inline"
    response.headers["Content-Disposition"] = f'{disposition}; filename="{CV_FILENAME}"'
    return response


@api_v1.route("/credit/cv", methods=["GET"])
def credit_cv():
    """304 on a matching If-None-Match, and HEAD, from the metadata alone: the
    bytes (up to 1.9 MiB of bytea) are read only when the browser lacks them."""
    repo = credit_repo()
    meta = repo.get_cv_meta()
    if meta is None:
        return error("not_found", "No CV uploaded yet.", 404)
    # Weak comparison: a proxy may send the tag back as W/"<sha>".
    if if_none_match_hits(request.headers.get("If-None-Match"), f'"{meta["sha256"]}"'):
        return _cv_headers(Response(status=304), meta["sha256"])
    if request.method == "HEAD":
        head = Response(mimetype="application/pdf")
        head.content_length = meta["size_bytes"]
        return _cv_headers(head, meta["sha256"])
    content = repo.get_cv()
    if content is None:  # deleted between the two reads
        return error("not_found", "No CV uploaded yet.", 404)
    return _cv_headers(Response(content, mimetype="application/pdf"), meta["sha256"])


def field_error(field: str, message: str, status: int = 400):
    """The v1 error body (api_v1.error's shape) plus the field the client marks inline."""
    return jsonify({"error": {"code": "invalid", "message": message, "field": field}}), status


@api_v1.route("/credit", methods=["PUT"])
@require_auth
def credit_save():
    """Admin only: the access hook refuses a viewer's PUT before this runs."""
    try:
        clean = credit_rules.validate_profile(request.get_json(silent=True))
    except credit_rules.FieldError as exc:
        return field_error(exc.field, exc.message)
    repo = credit_repo()
    profile = repo.save_profile(clean)
    return jsonify(credit_payload(profile, repo.get_cv_meta()))


@api_v1.route("/credit/cv", methods=["POST"])
@require_auth
def credit_cv_upload():
    """Admin only (the access hook refuses a viewer). Multipart, one part
    `file`; a body past MAX_CONTENT_LENGTH (V275-1) is a JSON 413 before this reads."""
    upload = request.files.get("file")
    data = upload.read(credit_rules.CV_MAX_BYTES + 1) if upload is not None else b""
    problem = credit_rules.check_cv(data)
    if problem is not None:
        return field_error("file", problem)
    meta = credit_repo().put_cv(data)
    return jsonify(cv_payload(meta))

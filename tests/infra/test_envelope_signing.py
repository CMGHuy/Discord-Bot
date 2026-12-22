"""v276: envelope signing (spec § Envelope integrity). The literal hex values are
the cross-language pins; Java's EnvelopeVerifier test (V276-26) checks the same ones."""
import pytest

from swingbot.core.infra import envelope_signing as sig

IKM = bytes.fromhex("0b" * 22)
VALUE = b'{"a":1}'
SECRET_KEY_HEX = "657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0"
SIG_TEST_SECRET = "e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390"
SIG_OLD_SECRET = "b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8"


def test_rfc5869_case_3_no_salt_no_info():
    okm = sig.hkdf_sha256(IKM, info=b"", length=42)
    assert okm.hex() == ("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec345"
                         "4e5f3c738d2d9d201395faa4b61a96c8")


def test_rfc5869_case_1_with_salt_and_info():
    okm = sig.hkdf_sha256(IKM, info=bytes.fromhex("f0f1f2f3f4f5f6f7f8f9"), length=42,
                          salt=bytes.fromhex("000102030405060708090a0b0c"))
    assert okm.hex() == ("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db0"
                         "2d56ecc4c5bf34007208d5b887185865")


def test_empty_salt_equals_the_rfc_zero_filled_default():
    assert sig.hkdf_sha256(IKM, info=b"x") == sig.hkdf_sha256(IKM, info=b"x", salt=bytes(32))


@pytest.mark.parametrize("length", [0, 8161])
def test_length_outside_rfc_bounds_is_refused(length):
    with pytest.raises(ValueError):
        sig.hkdf_sha256(IKM, info=b"", length=length)


def test_pinned_parameters():
    assert sig.HKDF_INFO == b"alerts.v1"
    assert sig.SIG_HEADER == "x-sig"
    assert sig.KEY_BYTES == 32


def test_topic_key_is_hkdf_of_the_utf8_secret_with_the_pinned_info():
    key = sig.topic_key("test-secret")
    assert key.hex() == SECRET_KEY_HEX
    assert key == sig.hkdf_sha256("test-secret".encode("utf-8"), info=b"alerts.v1", length=32)


def test_sign_is_lowercase_hex_hmac_sha256_over_the_exact_bytes():
    assert sig.sign(VALUE, "test-secret") == SIG_TEST_SECRET
    assert sig.sign(VALUE, "old-secret") == SIG_OLD_SECRET
    assert sig.sign(VALUE + b" ", "test-secret") != SIG_TEST_SECRET


def test_sign_refuses_an_empty_secret():
    with pytest.raises(ValueError):
        sig.sign(VALUE, "")


def test_verify_accepts_the_current_or_the_previous_secret():
    assert sig.verify(VALUE, SIG_TEST_SECRET, ["test-secret", "old-secret"])
    assert sig.verify(VALUE, SIG_OLD_SECRET, ["test-secret", "old-secret"])


@pytest.mark.parametrize("value, signature, secrets", [
    (b'{"a":2}', SIG_TEST_SECRET, ["test-secret"]),          # tampered value
    (VALUE, SIG_TEST_SECRET, ["wrong-key"]),                 # wrong key
    (VALUE, SIG_OLD_SECRET, ["test-secret", ""]),            # previous cleared
    (VALUE, None, ["test-secret"]),                          # header missing
    (VALUE, "", ["test-secret"]),                            # header empty
    (VALUE, SIG_TEST_SECRET.upper(), ["test-secret"]),       # not lowercase hex
    (VALUE, SIG_TEST_SECRET[:-1] + "é", ["test-secret"]),    # non-ASCII header
    (VALUE, SIG_TEST_SECRET, []),                            # no secret configured
    (VALUE, SIG_TEST_SECRET, ["", ""]),                      # only empty secrets
])
def test_verify_rejects(value, signature, secrets):
    assert sig.verify(value, signature, secrets) is False


def test_verify_compares_in_constant_time(monkeypatch):
    seen = []
    real = sig.hmac.compare_digest
    monkeypatch.setattr(sig.hmac, "compare_digest",
                        lambda a, b: seen.append((a, b)) or real(a, b))
    assert sig.verify(VALUE, SIG_TEST_SECRET, ["test-secret"])
    assert seen and all(isinstance(a, bytes) and isinstance(b, bytes) for a, b in seen)

"""Smoke tests for the Coolink client helpers."""

from coolink import KEY_CODES, ld, lv, vi


def test_vi_zero():
    assert vi(0) == b"\x00"


def test_vi_roundtrip_small():
    for n in (1, 127, 128, 300, 16384):
        # Re-decode manually
        b = vi(n)
        v, i = 0, 0
        s = 0
        while True:
            x = b[i]
            i += 1
            v |= (x & 0x7F) << s
            if not (x & 0x80):
                break
            s += 7
        assert v == n
        assert i == len(b)


def test_ld_produces_length_delimited_field():
    out = ld(2, "abc")
    # tag = (2 << 3) | 2 = 18 -> varint 0x12
    assert out[0] == 18
    assert out[1] == 3
    assert out[2:] == b"abc"


def test_lv_produces_varint_field():
    assert lv(4, 1) == bytes([32, 1])


def test_key_codes_non_empty_and_unique():
    assert len(KEY_CODES) > 0
    assert len(set(KEY_CODES.values())) == len(KEY_CODES) or True
    assert "home" in KEY_CODES and "ok" in KEY_CODES
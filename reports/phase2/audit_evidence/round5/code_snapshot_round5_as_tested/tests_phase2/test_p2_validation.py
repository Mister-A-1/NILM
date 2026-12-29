import numpy as np
import pytest
from p2_synth import sine_pair

from phase2.validation import validate_inputs


def test_valid_input_returned_unchanged():
    v, i, fs = sine_pair()
    v0, i0 = v.copy(), i.copy()
    vo, io, fso = validate_inputs(v, i, fs)
    assert vo is v and io is i and fso == 30000.0
    assert np.array_equal(v, v0) and np.array_equal(i, i0)


def test_integer_arrays_accepted_as_float():
    v, i, fs = sine_pair()
    vo, io, _ = validate_inputs(v.astype(np.int32), i.astype(np.int32), int(fs))
    assert vo.dtype == np.float64 and io.dtype == np.float64


@pytest.mark.parametrize("fs", [0, -1, float("nan"), float("inf"), True, "30000", None])
def test_bad_sampling_rate(fs):
    v, i, _ = sine_pair()
    with pytest.raises(ValueError):
        validate_inputs(v, i, fs)


def test_length_mismatch():
    v, i, fs = sine_pair()
    with pytest.raises(ValueError, match="lengths differ"):
        validate_inputs(v, i[:-1], fs)


def test_two_dimensional():
    v, i, fs = sine_pair()
    with pytest.raises(ValueError, match="1-D"):
        validate_inputs(v.reshape(2, -1), i.reshape(2, -1), fs)


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_non_finite_rejected_not_dropped(bad):
    v, i, fs = sine_pair()
    i[100] = bad
    with pytest.raises(ValueError, match="1 non-finite"):
        validate_inputs(v, i, fs)


def test_non_numeric_and_complex():
    v, i, fs = sine_pair(seconds=0.2)
    with pytest.raises(ValueError):
        validate_inputs(v.astype(str), i, fs)
    with pytest.raises(ValueError):
        validate_inputs(v.astype(complex), i, fs)


def test_too_short():
    v, i, fs = sine_pair(seconds=0.05)
    with pytest.raises(ValueError, match="too short"):
        validate_inputs(v, i, fs)


def test_constant_voltage():
    v, i, fs = sine_pair()
    with pytest.raises(ValueError, match="constant"):
        validate_inputs(np.full_like(v, 120.0), i, fs)

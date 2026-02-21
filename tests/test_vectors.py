"""Tests for _vectors.py -- uses fake td_t* buffers, no libteide needed."""
import ctypes
import struct
import pytest

TD_I64 = 6
TD_F64 = 7
TD_BOOL = 1
TD_ATTR_SLICE = 0x10


def _make_vec_i64(values):
    """Build a fake td_t vector with i64 data in a ctypes buffer."""
    n = len(values)
    buf = (ctypes.c_byte * (32 + n * 8))()
    addr = ctypes.addressof(buf)
    ctypes.cast(addr + 18, ctypes.POINTER(ctypes.c_int8))[0] = TD_I64
    ctypes.cast(addr + 19, ctypes.POINTER(ctypes.c_uint8))[0] = 0
    ctypes.cast(addr + 24, ctypes.POINTER(ctypes.c_int64))[0] = n
    data = (ctypes.c_int64 * n).from_address(addr + 32)
    for i, v in enumerate(values):
        data[i] = v
    return buf, addr


def _make_vec_f64(values):
    """Build a fake td_t vector with f64 data."""
    n = len(values)
    buf = (ctypes.c_byte * (32 + n * 8))()
    addr = ctypes.addressof(buf)
    ctypes.cast(addr + 18, ctypes.POINTER(ctypes.c_int8))[0] = TD_F64
    ctypes.cast(addr + 19, ctypes.POINTER(ctypes.c_uint8))[0] = 0
    ctypes.cast(addr + 24, ctypes.POINTER(ctypes.c_int64))[0] = n
    data = (ctypes.c_double * n).from_address(addr + 32)
    for i, v in enumerate(values):
        data[i] = v
    return buf, addr


class TestVecLength:
    def test_i64_length(self):
        from teide._vectors import vec_length
        buf, addr = _make_vec_i64([10, 20, 30])
        assert vec_length(addr) == 3

    def test_empty_vec(self):
        from teide._vectors import vec_length
        buf, addr = _make_vec_i64([])
        assert vec_length(addr) == 0


class TestVecDataPtr:
    def test_i64_data_ptr(self):
        from teide._vectors import vec_data_ptr
        buf, addr = _make_vec_i64([10, 20, 30])
        data_addr = vec_data_ptr(addr, TD_I64)
        assert data_addr == addr + 32

    def test_f64_data_ptr(self):
        from teide._vectors import vec_data_ptr
        buf, addr = _make_vec_f64([1.0, 2.0])
        data_addr = vec_data_ptr(addr, TD_F64)
        assert data_addr == addr + 32


class TestVecAsMemoryview:
    def test_i64_memoryview(self):
        from teide._vectors import vec_as_memoryview
        buf, addr = _make_vec_i64([10, 20, 30])
        mv = vec_as_memoryview(addr, TD_I64)
        assert len(mv) == 3 * 8

    def test_f64_memoryview_roundtrip(self):
        from teide._vectors import vec_as_memoryview
        buf, addr = _make_vec_f64([1.5, 2.5, 3.5])
        mv = vec_as_memoryview(addr, TD_F64)
        vals = struct.unpack(f'{3}d', bytes(mv))
        assert vals == (1.5, 2.5, 3.5)

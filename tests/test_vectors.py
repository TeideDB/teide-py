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


# --- Write path tests (require libteide) ---

from tests.conftest import requires_lib


class TestVecFromSyms:
    def test_vec_from_syms_returns_pointer(self):
        """vec_from_syms should call sym_intern for each symbol and return a pointer."""
        from unittest.mock import MagicMock, call
        from teide._vectors import vec_from_syms, TD_SYM
        mock_lib = MagicMock()
        mock_lib.sym_intern.side_effect = [10, 20]
        mock_lib._lib.td_vec_from_raw.return_value = 0xDEAD
        result = vec_from_syms(mock_lib, ["abc", "def"])
        # Verify sym_intern was called with each symbol string
        mock_lib.sym_intern.assert_has_calls([call("abc"), call("def")])
        # Verify td_vec_from_raw was called with TD_SYM, the id array, and count
        args = mock_lib._lib.td_vec_from_raw.call_args
        assert args[0][0] == TD_SYM
        assert args[0][2] == 2
        assert result == 0xDEAD


@requires_lib
class TestVecFromBuffer:
    def test_i64_roundtrip(self):
        from teide import TeideLib, TD_I64
        from teide._vectors import vec_from_buffer, vec_length, vec_as_memoryview
        lib = TeideLib()
        lib.sym_init()
        lib.arena_init()
        try:
            data = struct.pack('3q', 10, 20, 30)
            ptr = vec_from_buffer(lib, data, TD_I64, 3)
            assert vec_length(ptr) == 3
            mv = vec_as_memoryview(ptr, TD_I64)
            assert struct.unpack('3q', bytes(mv)) == (10, 20, 30)
        finally:
            lib.pool_destroy()
            lib.sym_destroy()
            lib.arena_destroy_all()


@requires_lib
class TestTableFromColumns:
    def test_build_table(self):
        from teide import TeideLib, TD_I64, TD_F64
        from teide._vectors import vec_from_buffer, table_from_columns
        lib = TeideLib()
        lib.sym_init()
        lib.arena_init()
        try:
            col_a = vec_from_buffer(lib, struct.pack('3q', 1, 2, 3), TD_I64, 3)
            col_b = vec_from_buffer(lib, struct.pack('3d', 1.0, 2.0, 3.0), TD_F64, 3)
            tbl = table_from_columns(lib, [("a", col_a), ("b", col_b)])
            assert tbl is not None
            assert lib.table_ncols(tbl) == 2
            assert lib.table_nrows(tbl) == 3
        finally:
            lib.pool_destroy()
            lib.sym_destroy()
            lib.arena_destroy_all()

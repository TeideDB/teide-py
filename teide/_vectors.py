"""Low-level td_t* vector read/write bridge.

All adapters use these functions to read from / write into Teide vectors
without going through Python lists. Internal API -- not for end users.

td_t header layout (32 bytes):
  bytes 0-7:   parent ptr (void*) -- used for slices
  bytes 8-15:  offset (int64) -- slice start offset
  byte  18:    type (int8)
  byte  19:    attrs (uint8)
  bytes 24-31: len (int64)
  bytes 32+:   inline data
"""
import ctypes

from teide import TD_I64, TD_F64, TD_I32, TD_BOOL, TD_SYM, TD_U8, TD_I16, TD_DATE, TD_TIMESTAMP

TD_ATTR_SLICE = 0x10
_SYM_W_MASK = 0x03

_ELEM_SIZES = {
    TD_BOOL: 1, TD_U8: 1, TD_I16: 2, TD_I32: 4,
    TD_I64: 8, TD_F64: 8, TD_DATE: 4, TD_TIMESTAMP: 8,
}

_CTYPES_MAP = {
    TD_BOOL: ctypes.c_uint8, TD_U8: ctypes.c_uint8,
    TD_I16: ctypes.c_int16, TD_I32: ctypes.c_int32,
    TD_I64: ctypes.c_int64, TD_F64: ctypes.c_double,
    TD_DATE: ctypes.c_int32, TD_TIMESTAMP: ctypes.c_int64,
}


def _read_attrs(ptr):
    """Read attrs byte from td_t header (offset 19)."""
    return ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint8))[19]


def _elem_size(dtype, attrs=0):
    """Element size in bytes for a given dtype."""
    if dtype == TD_SYM:
        return 1 << (attrs & _SYM_W_MASK)
    return _ELEM_SIZES.get(dtype, 1)


def vec_length(ptr):
    """Read element count from td_t header."""
    type_byte = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int8))[18]
    if type_byte <= 0:
        return 0
    return ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int64))[3]


def vec_data_ptr(ptr, dtype):
    """Raw data address, resolving slices."""
    attrs = _read_attrs(ptr)
    if attrs & TD_ATTR_SLICE:
        parent = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0]
        offset = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int64))[1]
        return parent + 32 + offset * _elem_size(dtype, attrs)
    return ptr + 32


def vec_as_memoryview(ptr, dtype):
    """Zero-copy memoryview over the vector's data buffer."""
    n = vec_length(ptr)
    esz = _elem_size(dtype, _read_attrs(ptr))
    data_addr = vec_data_ptr(ptr, dtype)
    nbytes = n * esz
    arr = (ctypes.c_byte * nbytes).from_address(data_addr)
    return memoryview(arr)


def vec_from_buffer(lib, buf, dtype, n):
    """Allocate a td_t* vector and copy data from a bytes/memoryview buffer.

    Args:
        lib: TeideLib instance (needed for td_vec_from_raw).
        buf: bytes or memoryview with raw element data.
        dtype: Teide type constant (TD_I64, TD_F64, etc.).
        n: Number of elements.

    Returns:
        c_void_p pointing to newly allocated td_t* vector.
    """
    esz = _ELEM_SIZES[dtype]
    src = (ctypes.c_byte * (n * esz)).from_buffer_copy(buf)
    return lib._lib.td_vec_from_raw(dtype, src, n)


def vec_from_ptr(lib, addr, dtype, n):
    """Allocate a td_t* vector and copy data from a raw memory address.

    Args:
        lib: TeideLib instance.
        addr: Integer memory address of source data.
        dtype: Teide type constant.
        n: Number of elements.

    Returns:
        c_void_p pointing to newly allocated td_t* vector.
    """
    return lib._lib.td_vec_from_raw(dtype, ctypes.c_void_p(addr), n)


def vec_from_syms(lib, symbols):
    """Build a td_t* symbol vector by interning each string.

    Args:
        lib: TeideLib instance.
        symbols: list of str.

    Returns:
        c_void_p pointing to td_t* symbol vector.
    """
    n = len(symbols)
    ids = []
    for s in symbols:
        ids.append(lib.sym_intern(s))
    # td_sym_intern returns int64; td_vec_from_raw handles width compaction internally
    arr = (ctypes.c_int64 * n)(*ids)
    return lib._lib.td_vec_from_raw(TD_SYM, arr, n)


def table_from_columns(lib, columns):
    """Build a td_t* table from named column vectors.

    Args:
        lib: TeideLib instance.
        columns: list of (name_str, c_void_p) tuples.

    Returns:
        c_void_p pointing to the td_t* table.
    """
    ncols = len(columns)
    tbl = lib.table_new(ncols)
    for name, col_ptr in columns:
        name_id = lib.sym_intern(name)
        tbl = lib.table_add_col(tbl, name_id, col_ptr)
    return tbl

# libteide Full Python Wrap Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Wrap every public C function from `libteide/include/teide/td.h` that is not yet exposed in the Python `teide` package.

**Architecture:** All C bindings live in `TeideLib._setup_signatures()` (ctypes declarations) with convenience methods on `TeideLib`. High-level Pythonic API lives in `api.py` (`Expr`, `Query`, `Table`, `Context`). Constants live in `__init__.py`. The `_td_graph_t` struct mirror must match the actual C layout.

**Tech Stack:** Python 3.8+, ctypes, pytest. No new dependencies.

**Key files:**
- `teide/__init__.py` — `TeideLib` class, constants, `_td_graph_t` struct
- `teide/api.py` — `Expr`, `Query`, `Table`, `GroupBy`, `Context`, `_emit_expr()`
- `tests/test_smoke.py` — import/expression tests (no libteide needed)
- `tests/test_vectors.py` — vector/table tests
- New: `tests/test_api_expr.py` — expression tree construction tests
- New: `tests/test_bindings.py` — integration tests requiring libteide

**Testing strategy:** Pure expression-tree tests (no libteide needed) go in `test_smoke.py` / `test_api_expr.py`. Integration tests requiring the C library use `@requires_lib` from `conftest.py`.

---

## Task 1: Fix `_td_graph_t` struct layout + add missing type/opcode constants [DONE]

The current `_td_graph_t` is missing `tables` and `n_tables` fields, making `graph_set_filter_mask` write to the wrong offset. The C struct layout is:

```c
typedef struct td_graph {
    td_op_t*       nodes;       // 8 bytes
    uint32_t       node_count;  // 4 bytes
    uint32_t       node_cap;    // 4 bytes
    td_t*          table;       // 8 bytes
    td_t**         tables;      // 8 bytes
    uint16_t       n_tables;    // 2 bytes + 6 pad
    td_op_ext_t**  ext_nodes;   // 8 bytes
    uint32_t       ext_count;   // 4 bytes
    uint32_t       ext_cap;     // 4 bytes
    td_t*          selection;   // 8 bytes
} td_graph_t;
```

**Files:**
- Modify: `teide/__init__.py`
- Test: `tests/test_smoke.py`

### Step 1: Write failing test for new constants

Add to `tests/test_smoke.py`:

```python
def test_import_all_type_constants():
    from teide import (TD_LIST, TD_BOOL, TD_U8, TD_CHAR, TD_I16, TD_I32,
                       TD_I64, TD_F64, TD_DATE, TD_TIME, TD_TIMESTAMP,
                       TD_GUID, TD_TABLE, TD_SYM, TD_SEL)

def test_import_opcode_constants():
    from teide import (OP_SUM, OP_PROD, OP_MIN, OP_MAX, OP_COUNT, OP_AVG,
                       OP_FIRST, OP_LAST, OP_COUNT_DISTINCT, OP_STDDEV,
                       OP_STDDEV_POP, OP_VAR, OP_VAR_POP)

def test_import_extract_constants():
    from teide import (TD_EXTRACT_YEAR, TD_EXTRACT_MONTH, TD_EXTRACT_DAY,
                       TD_EXTRACT_HOUR, TD_EXTRACT_MINUTE, TD_EXTRACT_SECOND,
                       TD_EXTRACT_DOW, TD_EXTRACT_DOY, TD_EXTRACT_EPOCH)

def test_import_window_constants():
    from teide import (TD_WIN_ROW_NUMBER, TD_WIN_RANK, TD_WIN_DENSE_RANK,
                       TD_WIN_SUM, TD_WIN_AVG, TD_WIN_MIN, TD_WIN_MAX,
                       TD_WIN_COUNT, TD_WIN_LAG, TD_WIN_LEAD,
                       TD_WIN_FIRST_VALUE, TD_WIN_LAST_VALUE)

def test_import_frame_constants():
    from teide import (TD_FRAME_ROWS, TD_FRAME_RANGE,
                       TD_BOUND_UNBOUNDED_PRECEDING, TD_BOUND_CURRENT_ROW,
                       TD_BOUND_UNBOUNDED_FOLLOWING)
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_smoke.py -v`
Expected: FAIL with `ImportError`

### Step 3: Add constants and fix struct in `__init__.py`

Add after existing constants block (after `TD_SYM = 20`):

```python
TD_GUID = 12
TD_SEL = 16

# Opcode constants — reductions (extended)
OP_COUNT_DISTINCT = 58
OP_STDDEV = 59
OP_STDDEV_POP = 73
OP_VAR = 74
OP_VAR_POP = 75

# EXTRACT / DATE_TRUNC field identifiers
TD_EXTRACT_YEAR = 0
TD_EXTRACT_MONTH = 1
TD_EXTRACT_DAY = 2
TD_EXTRACT_HOUR = 3
TD_EXTRACT_MINUTE = 4
TD_EXTRACT_SECOND = 5
TD_EXTRACT_DOW = 6
TD_EXTRACT_DOY = 7
TD_EXTRACT_EPOCH = 8

# Window function kinds
TD_WIN_ROW_NUMBER = 0
TD_WIN_RANK = 1
TD_WIN_DENSE_RANK = 2
TD_WIN_NTILE = 3
TD_WIN_SUM = 4
TD_WIN_AVG = 5
TD_WIN_MIN = 6
TD_WIN_MAX = 7
TD_WIN_COUNT = 8
TD_WIN_LAG = 9
TD_WIN_LEAD = 10
TD_WIN_FIRST_VALUE = 11
TD_WIN_LAST_VALUE = 12
TD_WIN_NTH_VALUE = 13

# Frame types
TD_FRAME_ROWS = 0
TD_FRAME_RANGE = 1

# Frame bounds
TD_BOUND_UNBOUNDED_PRECEDING = 0
TD_BOUND_N_PRECEDING = 1
TD_BOUND_CURRENT_ROW = 2
TD_BOUND_N_FOLLOWING = 3
TD_BOUND_UNBOUNDED_FOLLOWING = 4

# Join types
TD_JOIN_INNER = 0
TD_JOIN_LEFT = 1
TD_JOIN_FULL = 2
```

Fix `_td_graph_t` to match the C layout:

```python
class _td_graph_t(ctypes.Structure):
    """Mirror of the C td_graph_t struct for direct field access."""
    _fields_ = [
        ('nodes', ctypes.c_void_p),       # td_op_t*
        ('node_count', ctypes.c_uint32),
        ('node_cap', ctypes.c_uint32),
        ('table', ctypes.c_void_p),        # td_t*
        ('tables', ctypes.c_void_p),       # td_t**
        ('n_tables', ctypes.c_uint16),
        ('_pad', ctypes.c_uint8 * 6),      # alignment padding
        ('ext_nodes', ctypes.c_void_p),    # td_op_ext_t**
        ('ext_count', ctypes.c_uint32),
        ('ext_cap', ctypes.c_uint32),
        ('selection', ctypes.c_void_p),    # td_t* (was incorrectly filter_mask)
    ]
```

Update `TeideLib.graph_set_filter_mask` to use the new field name `selection`:

```python
def graph_set_filter_mask(self, g, mask):
    self._lib.td_retain(mask)
    gs = _td_graph_t.from_address(g)
    gs.selection = mask
```

### Step 4: Run tests

Run: `pytest tests/test_smoke.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/__init__.py tests/test_smoke.py
git commit -m "fix: correct _td_graph_t layout, add missing type/opcode constants"
```

---

## Task 2: Error handling, memory system, and pool init signatures [DONE]

**Files:**
- Modify: `teide/__init__.py`
- Test: `tests/test_smoke.py`

### Step 1: Write failing test

Add to `tests/test_smoke.py`:

```python
def test_teidelib_has_memory_methods():
    """Verify TeideLib exposes memory management methods (signature check only)."""
    from teide import TeideLib
    for method in ['err_str', 'alloc_copy', 'cow', 'pool_init',
                   'mem_stats', 'heap_gc', 'heap_release_pages']:
        assert hasattr(TeideLib, method), f"TeideLib missing method: {method}"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_smoke.py::test_teidelib_has_memory_methods -v`
Expected: FAIL

### Step 3: Add signatures and methods to `TeideLib`

In `_setup_signatures()`, add:

```python
# ===== Error Handling =====
lib.td_err_str.argtypes = [ctypes.c_int32]
lib.td_err_str.restype = ctypes.c_char_p

# ===== Memory Extensions =====
lib.td_alloc_copy.argtypes = [c_td_p]
lib.td_alloc_copy.restype = c_td_p

lib.td_cow.argtypes = [c_td_p]
lib.td_cow.restype = c_td_p

lib.td_pool_init.argtypes = [ctypes.c_uint32]
lib.td_pool_init.restype = ctypes.c_int32  # td_err_t

lib.td_mem_stats.argtypes = [ctypes.c_void_p]
lib.td_mem_stats.restype = None

lib.td_heap_gc.argtypes = []
lib.td_heap_gc.restype = None

lib.td_heap_release_pages.argtypes = []
lib.td_heap_release_pages.restype = None
```

Add convenience methods:

```python
def err_str(self, code):
    s = self._lib.td_err_str(code)
    return s.decode('utf-8') if s else "unknown"

def alloc_copy(self, ptr):
    return self._lib.td_alloc_copy(ptr)

def cow(self, ptr):
    return self._lib.td_cow(ptr)

def pool_init(self, n_workers=0):
    """Initialize thread pool. 0 = auto-detect CPU count."""
    err = self._lib.td_pool_init(n_workers)
    if err != 0:
        raise RuntimeError(f"pool_init failed: {self.err_str(err)}")

def mem_stats(self):
    """Return memory statistics as a dict."""
    # td_mem_stats_t has 9 size_t fields
    buf = (ctypes.c_size_t * 9)()
    self._lib.td_mem_stats(ctypes.cast(buf, ctypes.c_void_p))
    return {
        'alloc_count': buf[0], 'free_count': buf[1],
        'bytes_allocated': buf[2], 'peak_bytes': buf[3],
        'slab_hits': buf[4], 'direct_count': buf[5],
        'direct_bytes': buf[6], 'sys_current': buf[7],
        'sys_peak': buf[8],
    }

def heap_gc(self):
    self._lib.td_heap_gc()

def heap_release_pages(self):
    self._lib.td_heap_release_pages()
```

### Step 4: Run tests

Run: `pytest tests/test_smoke.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/__init__.py tests/test_smoke.py
git commit -m "feat: add error handling, memory system, and pool init bindings"
```

---

## Task 3: Missing atom constructors

**Files:**
- Modify: `teide/__init__.py`
- Test: `tests/test_smoke.py`

### Step 1: Write failing test

Add to `tests/test_smoke.py`:

```python
def test_teidelib_has_atom_constructors():
    from teide import TeideLib
    for method in ['atom_u8', 'atom_char', 'atom_i16', 'atom_i32',
                   'atom_str', 'atom_sym', 'atom_date', 'atom_time',
                   'atom_timestamp', 'atom_guid']:
        assert hasattr(TeideLib, method), f"TeideLib missing: {method}"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_smoke.py::test_teidelib_has_atom_constructors -v`
Expected: FAIL

### Step 3: Add signatures and methods

In `_setup_signatures()`, add after existing atom constructors:

```python
lib.td_u8.argtypes = [ctypes.c_uint8]
lib.td_u8.restype = c_td_p

lib.td_char.argtypes = [ctypes.c_char]
lib.td_char.restype = c_td_p

lib.td_i16.argtypes = [ctypes.c_int16]
lib.td_i16.restype = c_td_p

lib.td_i32.argtypes = [ctypes.c_int32]
lib.td_i32.restype = c_td_p

lib.td_str.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
lib.td_str.restype = c_td_p

lib.td_sym.argtypes = [ctypes.c_int64]
lib.td_sym.restype = c_td_p

lib.td_date.argtypes = [ctypes.c_int64]
lib.td_date.restype = c_td_p

lib.td_time.argtypes = [ctypes.c_int64]
lib.td_time.restype = c_td_p

lib.td_timestamp.argtypes = [ctypes.c_int64]
lib.td_timestamp.restype = c_td_p

lib.td_guid.argtypes = [ctypes.POINTER(ctypes.c_uint8)]
lib.td_guid.restype = c_td_p
```

Add convenience methods:

```python
def atom_u8(self, val):
    return self._lib.td_u8(val)

def atom_char(self, val):
    return self._lib.td_char(val.encode('utf-8') if isinstance(val, str) else val)

def atom_i16(self, val):
    return self._lib.td_i16(val)

def atom_i32(self, val):
    return self._lib.td_i32(val)

def atom_str(self, val):
    b = val.encode('utf-8') if isinstance(val, str) else val
    return self._lib.td_str(b, len(b))

def atom_sym(self, sym_id):
    return self._lib.td_sym(sym_id)

def atom_date(self, val):
    return self._lib.td_date(val)

def atom_time(self, val):
    return self._lib.td_time(val)

def atom_timestamp(self, val):
    return self._lib.td_timestamp(val)

def atom_guid(self, byte_data):
    buf = (ctypes.c_uint8 * 16)(*byte_data)
    return self._lib.td_guid(buf)
```

### Step 4: Run tests

Run: `pytest tests/test_smoke.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/__init__.py tests/test_smoke.py
git commit -m "feat: add all missing atom constructor bindings"
```

---

## Task 4: Vector, List, String, Symbol, Table extensions

**Files:**
- Modify: `teide/__init__.py`
- Test: `tests/test_smoke.py`

### Step 1: Write failing test

Add to `tests/test_smoke.py`:

```python
def test_teidelib_has_vector_list_extensions():
    from teide import TeideLib
    for method in ['sym_vec_new', 'vec_set', 'vec_concat',
                   'vec_set_null', 'vec_is_null',
                   'str_cmp', 'sym_count',
                   'list_new', 'list_append', 'list_get', 'list_set',
                   'table_set_col_name', 'parted_nrows', 'table_schema']:
        assert hasattr(TeideLib, method), f"TeideLib missing: {method}"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_smoke.py::test_teidelib_has_vector_list_extensions -v`
Expected: FAIL

### Step 3: Add signatures and methods

In `_setup_signatures()`:

```python
# ===== Vector Extensions =====
lib.td_sym_vec_new.argtypes = [ctypes.c_uint8, ctypes.c_int64]
lib.td_sym_vec_new.restype = c_td_p

lib.td_vec_set.argtypes = [c_td_p, ctypes.c_int64, ctypes.c_void_p]
lib.td_vec_set.restype = c_td_p

lib.td_vec_concat.argtypes = [c_td_p, c_td_p]
lib.td_vec_concat.restype = c_td_p

lib.td_vec_set_null.argtypes = [c_td_p, ctypes.c_int64, ctypes.c_bool]
lib.td_vec_set_null.restype = None

lib.td_vec_is_null.argtypes = [c_td_p, ctypes.c_int64]
lib.td_vec_is_null.restype = ctypes.c_bool

# ===== String Extensions =====
lib.td_str_cmp.argtypes = [c_td_p, c_td_p]
lib.td_str_cmp.restype = ctypes.c_int

# ===== Symbol Extensions =====
lib.td_sym_count.argtypes = []
lib.td_sym_count.restype = ctypes.c_uint32

# ===== List API =====
lib.td_list_new.argtypes = [ctypes.c_int64]
lib.td_list_new.restype = c_td_p

lib.td_list_append.argtypes = [c_td_p, c_td_p]
lib.td_list_append.restype = c_td_p

lib.td_list_get.argtypes = [c_td_p, ctypes.c_int64]
lib.td_list_get.restype = c_td_p

lib.td_list_set.argtypes = [c_td_p, ctypes.c_int64, c_td_p]
lib.td_list_set.restype = c_td_p

# ===== Table Extensions =====
lib.td_table_set_col_name.argtypes = [c_td_p, ctypes.c_int64, ctypes.c_int64]
lib.td_table_set_col_name.restype = None

lib.td_parted_nrows.argtypes = [c_td_p]
lib.td_parted_nrows.restype = ctypes.c_int64

lib.td_table_schema.argtypes = [c_td_p]
lib.td_table_schema.restype = c_td_p
```

Add convenience methods:

```python
def sym_vec_new(self, sym_width, capacity):
    return self._lib.td_sym_vec_new(sym_width, capacity)

def vec_set(self, vec, idx, elem_ptr):
    return self._lib.td_vec_set(vec, idx, elem_ptr)

def vec_concat(self, a, b):
    return self._lib.td_vec_concat(a, b)

def vec_set_null(self, vec, idx, is_null=True):
    self._lib.td_vec_set_null(vec, idx, is_null)

def vec_is_null(self, vec, idx):
    return self._lib.td_vec_is_null(vec, idx)

def str_cmp(self, a, b):
    return self._lib.td_str_cmp(a, b)

def sym_count(self):
    return self._lib.td_sym_count()

def list_new(self, capacity):
    return self._lib.td_list_new(capacity)

def list_append(self, lst, item):
    return self._lib.td_list_append(lst, item)

def list_get(self, lst, idx):
    return self._lib.td_list_get(lst, idx)

def list_set(self, lst, idx, item):
    return self._lib.td_list_set(lst, idx, item)

def table_set_col_name(self, tbl, idx, name_id):
    self._lib.td_table_set_col_name(tbl, idx, name_id)

def parted_nrows(self, parted_col):
    return self._lib.td_parted_nrows(parted_col)

def table_schema(self, tbl):
    return self._lib.td_table_schema(tbl)
```

### Step 4: Run tests

Run: `pytest tests/test_smoke.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/__init__.py tests/test_smoke.py
git commit -m "feat: add vector, list, string, symbol, and table extension bindings"
```

---

## Task 5: Storage I/O bindings (CSV write, column files, metadata)

**Files:**
- Modify: `teide/__init__.py`
- Modify: `teide/api.py` (Context methods)
- Test: `tests/test_smoke.py`

### Step 1: Write failing test

Add to `tests/test_smoke.py`:

```python
def test_teidelib_has_storage_methods():
    from teide import TeideLib
    for method in ['write_csv', 'col_save', 'col_load', 'col_mmap',
                   'meta_save_d', 'meta_load_d']:
        assert hasattr(TeideLib, method), f"TeideLib missing: {method}"

def test_context_has_storage_methods():
    from teide.api import Context
    for method in ['write_csv', 'read_csv_opts', 'read_splayed',
                   'read_parted', 'col_save', 'col_load']:
        assert hasattr(Context, method), f"Context missing: {method}"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_smoke.py -k "storage" -v`
Expected: FAIL

### Step 3: Add signatures, TeideLib methods, and Context methods

In `_setup_signatures()`:

```python
# ===== CSV Write =====
lib.td_write_csv.argtypes = [c_td_p, ctypes.c_char_p]
lib.td_write_csv.restype = ctypes.c_int32  # td_err_t

# ===== Column File I/O =====
lib.td_col_save.argtypes = [c_td_p, ctypes.c_char_p]
lib.td_col_save.restype = ctypes.c_int32  # td_err_t

lib.td_col_load.argtypes = [ctypes.c_char_p]
lib.td_col_load.restype = c_td_p

lib.td_col_mmap.argtypes = [ctypes.c_char_p]
lib.td_col_mmap.restype = c_td_p

# ===== Metadata =====
lib.td_meta_save_d.argtypes = [c_td_p, ctypes.c_char_p]
lib.td_meta_save_d.restype = ctypes.c_int32  # td_err_t

lib.td_meta_load_d.argtypes = [ctypes.c_char_p]
lib.td_meta_load_d.restype = c_td_p
```

TeideLib methods:

```python
def write_csv(self, tbl, path):
    err = self._lib.td_write_csv(tbl, path.encode('utf-8'))
    if err != 0:
        raise RuntimeError(f"write_csv failed: {self.err_str(err)}")

def col_save(self, vec, path):
    err = self._lib.td_col_save(vec, path.encode('utf-8'))
    if err != 0:
        raise RuntimeError(f"col_save failed: {self.err_str(err)}")

def col_load(self, path):
    return self._lib.td_col_load(path.encode('utf-8'))

def col_mmap(self, path):
    return self._lib.td_col_mmap(path.encode('utf-8'))

def meta_save_d(self, schema, path):
    err = self._lib.td_meta_save_d(schema, path.encode('utf-8'))
    if err != 0:
        raise RuntimeError(f"meta_save_d failed: {self.err_str(err)}")

def meta_load_d(self, path):
    return self._lib.td_meta_load_d(path.encode('utf-8'))
```

In `api.py`, add to `Context` class:

```python
def write_csv(self, table, path):
    """Write a Table to a CSV file."""
    self._lib.write_csv(table._ptr, path)

def read_csv_opts(self, path, delimiter=',', header=True, col_types=None):
    """Read CSV with options."""
    import ctypes
    d = delimiter.encode('utf-8')[0] if isinstance(delimiter, str) else delimiter
    if col_types:
        n = len(col_types)
        arr = (ctypes.c_int8 * n)(*col_types)
        ptr = self._lib._lib.td_read_csv_opts(
            path.encode('utf-8'), d, header, arr, n)
    else:
        ptr = self._lib._lib.td_read_csv_opts(
            path.encode('utf-8'), d, header, None, 0)
    if not ptr or ptr < 32:
        raise RuntimeError(f"Failed to read CSV: {path}")
    return Table(self._lib, ptr)

def read_splayed(self, path, sym_path=None):
    """Load a splayed table, optionally with a symbol file."""
    ptr = self._lib.read_splayed(path, sym_path)
    if not ptr or ptr < 32:
        raise RuntimeError(f"Failed to load splayed table: {path}")
    return Table(self._lib, ptr)

def read_parted(self, db_root, table_name):
    """Load a date-partitioned table."""
    ptr = self._lib.read_parted(db_root, table_name)
    if not ptr or ptr < 32:
        raise RuntimeError(f"Failed to load partitioned table: {db_root}/{table_name}")
    return Table(self._lib, ptr)

def col_save(self, series, path):
    """Save a single column vector to a file."""
    self._lib.col_save(series._ptr, path)

def col_load(self, path):
    """Load a column vector from a file. Returns raw pointer."""
    ptr = self._lib.col_load(path)
    if not ptr or ptr < 32:
        raise RuntimeError(f"Failed to load column: {path}")
    return ptr
```

Also update `Context.mem_stats()` to use the real binding:

```python
def mem_stats(self):
    """Return memory statistics dict."""
    return self._lib.mem_stats()
```

### Step 4: Run tests

Run: `pytest tests/test_smoke.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/__init__.py teide/api.py tests/test_smoke.py
git commit -m "feat: add storage I/O bindings (CSV write, column files, metadata)"
```

---

## Task 6: String operation graph nodes

Binds: `td_like`, `td_ilike`, `td_upper`, `td_lower`, `td_strlen`, `td_substr`, `td_replace`, `td_trim_op`, `td_concat`

**Files:**
- Modify: `teide/__init__.py`
- Modify: `teide/api.py`
- Test: `tests/test_api_expr.py` (new file)

### Step 1: Write failing tests

Create `tests/test_api_expr.py`:

```python
"""Tests for Expr tree construction — no libteide needed."""

from teide.api import Expr, col, lit


class TestStringExprMethods:
    def test_like(self):
        e = col("name").like("A%")
        assert e.kind == "binop"
        assert e.kw["op"] == "like"

    def test_ilike(self):
        e = col("name").ilike("a%")
        assert e.kind == "binop"
        assert e.kw["op"] == "ilike"

    def test_upper(self):
        e = col("name").upper()
        assert e.kind == "unop"
        assert e.kw["op"] == "upper"

    def test_lower(self):
        e = col("name").lower()
        assert e.kind == "unop"
        assert e.kw["op"] == "lower"

    def test_strlen(self):
        e = col("name").strlen()
        assert e.kind == "unop"
        assert e.kw["op"] == "strlen"

    def test_trim(self):
        e = col("name").trim()
        assert e.kind == "unop"
        assert e.kw["op"] == "trim"

    def test_substr(self):
        e = col("name").substr(0, 5)
        assert e.kind == "ternary"
        assert e.kw["op"] == "substr"

    def test_replace(self):
        e = col("name").replace("old", "new")
        assert e.kind == "ternary"
        assert e.kw["op"] == "replace"

    def test_concat(self):
        e = col("a").concat(col("b"), col("c"))
        assert e.kind == "nary"
        assert e.kw["op"] == "concat"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_api_expr.py -v`
Expected: FAIL (no `like` method etc.)

### Step 3: Add ctypes signatures

In `_setup_signatures()`:

```python
# ===== String Ops =====
lib.td_like.argtypes = [c_graph_p, c_op_p, c_op_p]
lib.td_like.restype = c_op_p

lib.td_ilike.argtypes = [c_graph_p, c_op_p, c_op_p]
lib.td_ilike.restype = c_op_p

lib.td_upper.argtypes = [c_graph_p, c_op_p]
lib.td_upper.restype = c_op_p

lib.td_lower.argtypes = [c_graph_p, c_op_p]
lib.td_lower.restype = c_op_p

lib.td_strlen.argtypes = [c_graph_p, c_op_p]
lib.td_strlen.restype = c_op_p

lib.td_substr.argtypes = [c_graph_p, c_op_p, c_op_p, c_op_p]
lib.td_substr.restype = c_op_p

lib.td_replace.argtypes = [c_graph_p, c_op_p, c_op_p, c_op_p]
lib.td_replace.restype = c_op_p

lib.td_trim_op.argtypes = [c_graph_p, c_op_p]
lib.td_trim_op.restype = c_op_p

lib.td_concat.argtypes = [c_graph_p, ctypes.POINTER(c_op_p), ctypes.c_int]
lib.td_concat.restype = c_op_p
```

### Step 4: Add Expr methods in `api.py`

Add to `Expr` class:

```python
# --- String Operations ---
def like(self, pattern):
    return _binop("like", self, _wrap(pattern))

def ilike(self, pattern):
    return _binop("ilike", self, _wrap(pattern))

def upper(self):
    return Expr("unop", op="upper", arg=self)

def lower(self):
    return Expr("unop", op="lower", arg=self)

def strlen(self):
    return Expr("unop", op="strlen", arg=self)

def trim(self):
    return Expr("unop", op="trim", arg=self)

def substr(self, start, length):
    return Expr("ternary", op="substr", arg=self,
                arg2=_wrap(start), arg3=_wrap(length))

def replace(self, old, new):
    return Expr("ternary", op="replace", arg=self,
                arg2=_wrap(old), arg3=_wrap(new))

def concat(self, *others):
    return Expr("nary", op="concat", args=[self] + [_wrap(o) for o in others])
```

### Step 5: Add emission in `_emit_expr()`

Add to the `unop_map` dict:

```python
"upper": lib._lib.td_upper,
"lower": lib._lib.td_lower,
"strlen": lib._lib.td_strlen,
"trim": lib._lib.td_trim_op,
```

Add to the `binop_map` dict:

```python
"like": lib._lib.td_like,
"ilike": lib._lib.td_ilike,
```

Add new handlers in `_emit_expr()` after the `unop` case:

```python
elif kind == "ternary":
    arg1 = _emit_expr(lib, g, expr.kw["arg"])
    arg2 = _emit_expr(lib, g, expr.kw["arg2"])
    arg3 = _emit_expr(lib, g, expr.kw["arg3"])
    op = expr.kw["op"]
    ternary_map = {
        "substr": lib._lib.td_substr,
        "replace": lib._lib.td_replace,
    }
    fn = ternary_map.get(op)
    if not fn:
        raise ValueError(f"Unknown ternary op: {op}")
    return fn(g, arg1, arg2, arg3)

elif kind == "nary":
    op = expr.kw["op"]
    if op == "concat":
        args = [_emit_expr(lib, g, a) for a in expr.kw["args"]]
        n = len(args)
        arr = (ctypes.c_void_p * n)(*args)
        return lib._lib.td_concat(g, arr, n)
    raise ValueError(f"Unknown nary op: {op}")
```

### Step 6: Run tests

Run: `pytest tests/test_api_expr.py -v`
Expected: PASS

### Step 7: Commit

```bash
git add teide/__init__.py teide/api.py tests/test_api_expr.py
git commit -m "feat: add string operation graph nodes and Expr methods"
```

---

## Task 7: Date/time extraction and truncation

**Files:**
- Modify: `teide/__init__.py`
- Modify: `teide/api.py`
- Test: `tests/test_api_expr.py`

### Step 1: Write failing test

Add to `tests/test_api_expr.py`:

```python
class TestDateTimeExprMethods:
    def test_extract_year(self):
        from teide import TD_EXTRACT_YEAR
        e = col("ts").extract(TD_EXTRACT_YEAR)
        assert e.kind == "extract"
        assert e.kw["field"] == TD_EXTRACT_YEAR

    def test_date_trunc_month(self):
        from teide import TD_EXTRACT_MONTH
        e = col("ts").date_trunc(TD_EXTRACT_MONTH)
        assert e.kind == "date_trunc"
        assert e.kw["field"] == TD_EXTRACT_MONTH

    def test_extract_convenience_methods(self):
        for attr in ['year', 'month', 'day', 'hour', 'minute', 'second', 'dow', 'doy']:
            e = getattr(col("ts"), attr)()
            assert e.kind == "extract"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_api_expr.py::TestDateTimeExprMethods -v`
Expected: FAIL

### Step 3: Add signatures

In `_setup_signatures()`:

```python
# ===== Date/Time Ops =====
lib.td_extract.argtypes = [c_graph_p, c_op_p, ctypes.c_int64]
lib.td_extract.restype = c_op_p

lib.td_date_trunc.argtypes = [c_graph_p, c_op_p, ctypes.c_int64]
lib.td_date_trunc.restype = c_op_p
```

### Step 4: Add Expr methods

In `api.py`, add import at top:

```python
from teide import (TD_EXTRACT_YEAR, TD_EXTRACT_MONTH, TD_EXTRACT_DAY,
                   TD_EXTRACT_HOUR, TD_EXTRACT_MINUTE, TD_EXTRACT_SECOND,
                   TD_EXTRACT_DOW, TD_EXTRACT_DOY, TD_EXTRACT_EPOCH)
```

Add to `Expr` class:

```python
# --- Date/Time ---
def extract(self, field):
    return Expr("extract", arg=self, field=field)

def date_trunc(self, field):
    return Expr("date_trunc", arg=self, field=field)

# Convenience extractors
def year(self):   return self.extract(TD_EXTRACT_YEAR)
def month(self):  return self.extract(TD_EXTRACT_MONTH)
def day(self):    return self.extract(TD_EXTRACT_DAY)
def hour(self):   return self.extract(TD_EXTRACT_HOUR)
def minute(self): return self.extract(TD_EXTRACT_MINUTE)
def second(self): return self.extract(TD_EXTRACT_SECOND)
def dow(self):    return self.extract(TD_EXTRACT_DOW)
def doy(self):    return self.extract(TD_EXTRACT_DOY)
```

### Step 5: Add emission in `_emit_expr()`

```python
elif kind == "extract":
    arg = _emit_expr(lib, g, expr.kw["arg"])
    return lib._lib.td_extract(g, arg, expr.kw["field"])

elif kind == "date_trunc":
    arg = _emit_expr(lib, g, expr.kw["arg"])
    return lib._lib.td_date_trunc(g, arg, expr.kw["field"])
```

### Step 6: Run tests

Run: `pytest tests/test_api_expr.py -v`
Expected: PASS

### Step 7: Commit

```bash
git add teide/__init__.py teide/api.py tests/test_api_expr.py
git commit -m "feat: add date/time extract and truncation ops"
```

---

## Task 8: New reductions, cast, and conditional (if)

Binds: `td_count_distinct`, `td_stddev`, `td_stddev_pop`, `td_var`, `td_var_pop`, `td_cast`, `td_if`

**Files:**
- Modify: `teide/__init__.py`
- Modify: `teide/api.py`
- Test: `tests/test_api_expr.py`

### Step 1: Write failing test

Add to `tests/test_api_expr.py`:

```python
class TestNewReductions:
    def test_count_distinct(self):
        e = col("x").count_distinct()
        assert e.kind == "agg"

    def test_stddev(self):
        e = col("x").stddev()
        assert e.kind == "agg"

    def test_var(self):
        e = col("x").var()
        assert e.kind == "agg"

    def test_prod(self):
        e = col("x").prod()
        assert e.kind == "agg"


class TestCastAndIf:
    def test_cast(self):
        from teide import TD_F64
        e = col("x").cast(TD_F64)
        assert e.kind == "cast"
        assert e.kw["target_type"] == TD_F64

    def test_if_else(self):
        e = (col("x") > 0).if_else(col("a"), col("b"))
        assert e.kind == "if"


class TestMathUnary:
    def test_sqrt(self):
        e = col("x").sqrt()
        assert e.kind == "unop" and e.kw["op"] == "sqrt"

    def test_log(self):
        e = col("x").log()
        assert e.kind == "unop" and e.kw["op"] == "log"

    def test_exp(self):
        e = col("x").exp()
        assert e.kind == "unop" and e.kw["op"] == "exp"

    def test_ceil(self):
        e = col("x").ceil()
        assert e.kind == "unop" and e.kw["op"] == "ceil"

    def test_floor(self):
        e = col("x").floor()
        assert e.kind == "unop" and e.kw["op"] == "floor"

    def test_isnull(self):
        e = col("x").isnull()
        assert e.kind == "unop" and e.kw["op"] == "isnull"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_api_expr.py -k "NewReductions or CastAndIf or MathUnary" -v`
Expected: FAIL

### Step 3: Add signatures

In `_setup_signatures()`:

```python
# ===== New Reductions =====
for name in ['td_count_distinct', 'td_stddev', 'td_stddev_pop',
             'td_var', 'td_var_pop']:
    fn = getattr(lib, name)
    fn.argtypes = [c_graph_p, c_op_p]
    fn.restype = c_op_p

# ===== Cast =====
lib.td_cast.argtypes = [c_graph_p, c_op_p, ctypes.c_int8]
lib.td_cast.restype = c_op_p

# ===== Conditional =====
lib.td_if.argtypes = [c_graph_p, c_op_p, c_op_p, c_op_p]
lib.td_if.restype = c_op_p
```

### Step 4: Add Expr methods

In `api.py`, add imports:

```python
from teide import OP_COUNT_DISTINCT, OP_STDDEV, OP_STDDEV_POP, OP_VAR, OP_VAR_POP
```

Add to `Expr` class:

```python
# --- Math Unary ---
def sqrt(self):   return Expr("unop", op="sqrt", arg=self)
def log(self):    return Expr("unop", op="log", arg=self)
def exp(self):    return Expr("unop", op="exp", arg=self)
def ceil(self):   return Expr("unop", op="ceil", arg=self)
def floor(self):  return Expr("unop", op="floor", arg=self)
def isnull(self): return Expr("unop", op="isnull", arg=self)

# --- Aggregations (extended) ---
def prod(self):           return Expr("agg", op=OP_PROD, arg=self)
def count_distinct(self): return Expr("agg", op=OP_COUNT_DISTINCT, arg=self)
def stddev(self):         return Expr("agg", op=OP_STDDEV, arg=self)
def stddev_pop(self):     return Expr("agg", op=OP_STDDEV_POP, arg=self)
def var(self):            return Expr("agg", op=OP_VAR, arg=self)
def var_pop(self):        return Expr("agg", op=OP_VAR_POP, arg=self)

# --- Cast ---
def cast(self, target_type):
    return Expr("cast", arg=self, target_type=target_type)

# --- Conditional ---
def if_else(self, then_expr, else_expr):
    return Expr("if", cond=self, then_val=_wrap(then_expr), else_val=_wrap(else_expr))
```

### Step 5: Update `_emit_expr()`

Add to `unop_map`:

```python
"sqrt":   lib._lib.td_sqrt_op,
"log":    lib._lib.td_log_op,
"exp":    lib._lib.td_exp_op,
"ceil":   lib._lib.td_ceil_op,
"floor":  lib._lib.td_floor_op,
"isnull": lib._lib.td_isnull,
```

Add to `agg_map`:

```python
OP_PROD:           lib._lib.td_prod,
OP_COUNT_DISTINCT: lib._lib.td_count_distinct,
OP_STDDEV:         lib._lib.td_stddev,
OP_STDDEV_POP:     lib._lib.td_stddev_pop,
OP_VAR:            lib._lib.td_var,
OP_VAR_POP:        lib._lib.td_var_pop,
```

Add new `kind` handlers:

```python
elif kind == "cast":
    arg = _emit_expr(lib, g, expr.kw["arg"])
    return lib._lib.td_cast(g, arg, expr.kw["target_type"])

elif kind == "if":
    cond = _emit_expr(lib, g, expr.kw["cond"])
    then_val = _emit_expr(lib, g, expr.kw["then_val"])
    else_val = _emit_expr(lib, g, expr.kw["else_val"])
    return lib._lib.td_if(g, cond, then_val, else_val)
```

### Step 6: Run tests

Run: `pytest tests/test_api_expr.py -v`
Expected: PASS

### Step 7: Commit

```bash
git add teide/__init__.py teide/api.py tests/test_api_expr.py
git commit -m "feat: add new reductions, cast, conditional, and math unary ops"
```

---

## Task 9: Structural ops — select, distinct, alias, materialize, tail

Binds: `td_select`, `td_distinct`, `td_alias`, `td_materialize`, `td_tail` (tail already has signature, missing from Query)

**Files:**
- Modify: `teide/__init__.py`
- Modify: `teide/api.py`
- Test: `tests/test_api_expr.py`

### Step 1: Write failing test

Add to `tests/test_api_expr.py`:

```python
class TestQueryOperations:
    def test_tail_method_exists(self):
        """Query should have a tail() method."""
        from teide.api import Query
        assert hasattr(Query, 'tail')

    def test_distinct_method_exists(self):
        from teide.api import Query
        assert hasattr(Query, 'distinct')

    def test_select_does_not_raise(self):
        """select() should be implemented, not raise NotImplementedError."""
        from teide.api import Query
        # Just verify it records the op rather than raising
        from unittest.mock import MagicMock
        q = Query.__new__(Query)
        q._lib = MagicMock()
        q._ptr = 0xDEAD
        q._ops = []
        result = q.select(col("x"), col("y"))
        assert result is q
        assert q._ops[-1][0] == "select"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_api_expr.py::TestQueryOperations -v`
Expected: FAIL

### Step 3: Add signatures

In `_setup_signatures()`:

```python
# ===== Structural Ops =====
lib.td_select.argtypes = [c_graph_p, c_op_p,
                           ctypes.POINTER(c_op_p), ctypes.c_uint8]
lib.td_select.restype = c_op_p

lib.td_distinct.argtypes = [c_graph_p,
                              ctypes.POINTER(c_op_p), ctypes.c_uint8]
lib.td_distinct.restype = c_op_p

lib.td_alias.argtypes = [c_graph_p, c_op_p, ctypes.c_char_p]
lib.td_alias.restype = c_op_p

lib.td_materialize.argtypes = [c_graph_p, c_op_p]
lib.td_materialize.restype = c_op_p

lib.td_fuse_pass.argtypes = [c_graph_p, c_op_p]
lib.td_fuse_pass.restype = None
```

Add TeideLib methods:

```python
def select(self, g, input_op, cols):
    n = len(cols)
    arr = (c_op_p * n)(*cols)
    return self._lib.td_select(g, input_op, arr, n)

def distinct(self, g, keys):
    n = len(keys)
    arr = (c_op_p * n)(*keys)
    return self._lib.td_distinct(g, arr, n)

def alias_op(self, g, input_op, name):
    return self._lib.td_alias(g, input_op, name.encode('utf-8'))

def materialize(self, g, input_op):
    return self._lib.td_materialize(g, input_op)

def tail(self, g, input_op, n):
    return self._lib.td_tail(g, input_op, n)

def fuse_pass(self, g, root):
    self._lib.td_fuse_pass(g, root)
```

### Step 4: Update Query class in `api.py`

Add `tail` and `distinct` methods:

```python
def tail(self, n):
    self._ops.append(("tail", n))
    return self

def distinct(self, *cols):
    self._ops.append(("distinct", list(cols)))
    return self
```

Replace the `select` method (remove NotImplementedError):

```python
def select(self, *exprs):
    self._ops.append(("select", list(exprs)))
    return self
```

Add handling in `_execute_ops()`:

```python
elif op[0] == "tail":
    n = op[1]
    if current is None:
        current = lib.const_table(g, self._ptr)
    if filter_pred is not None:
        current = lib._lib.td_filter(g, current, filter_pred)
        filter_pred = None
    current = lib.tail(g, current, n)

elif op[0] == "distinct":
    col_names = op[1]
    key_nodes = [lib.scan(g, name) for name in col_names]
    n = len(key_nodes)
    keys_arr = (ctypes.c_void_p * n)(*key_nodes)
    pinned.append(keys_arr)
    current = lib._lib.td_distinct(g, keys_arr, n)

elif op[0] == "select":
    exprs = op[1]
    if current is None:
        current = lib.const_table(g, self._ptr)
    if filter_pred is not None:
        current = lib._lib.td_filter(g, current, filter_pred)
        filter_pred = None
    col_nodes = [_emit_expr(lib, g, e) for e in exprs]
    n = len(col_nodes)
    cols_arr = (ctypes.c_void_p * n)(*col_nodes)
    pinned.append(cols_arr)
    current = lib._lib.td_select(g, current, cols_arr, n)
```

Also add `tail` and `distinct` entry points on `Table`:

```python
def tail(self, n=10):
    return Query(self._lib, self._ptr).tail(n).collect()

def distinct(self, *cols):
    return Query(self._lib, self._ptr).distinct(*cols)
```

### Step 5: Run tests

Run: `pytest tests/test_api_expr.py -v`
Expected: PASS

### Step 6: Commit

```bash
git add teide/__init__.py teide/api.py tests/test_api_expr.py
git commit -m "feat: add select, distinct, alias, materialize, tail ops"
```

---

## Task 10: Window functions and ASOF join

**Files:**
- Modify: `teide/__init__.py`
- Modify: `teide/api.py`
- Test: `tests/test_api_expr.py`

### Step 1: Write failing test

Add to `tests/test_api_expr.py`:

```python
class TestWindowAndAsof:
    def test_table_has_asof_join(self):
        from teide.api import Table
        assert hasattr(Table, 'asof_join')

    def test_query_has_window(self):
        from teide.api import Query
        assert hasattr(Query, 'window')

    def test_window_expr(self):
        """Expr should support window function construction."""
        from teide import TD_WIN_ROW_NUMBER
        e = col("x").window_func(TD_WIN_ROW_NUMBER)
        assert e.kind == "window_func"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_api_expr.py::TestWindowAndAsof -v`
Expected: FAIL

### Step 3: Add signatures

In `_setup_signatures()`:

```python
# ===== ASOF Join =====
lib.td_asof_join.argtypes = [c_graph_p,
                              c_op_p, c_op_p,   # left, right tables
                              c_op_p,            # time_key
                              ctypes.POINTER(c_op_p), ctypes.c_uint8,  # eq_keys, n_eq_keys
                              ctypes.c_uint8]    # join_type
lib.td_asof_join.restype = c_op_p

# ===== Window =====
lib.td_window_op.argtypes = [
    c_graph_p, c_op_p,                                  # graph, table
    ctypes.POINTER(c_op_p), ctypes.c_uint8,             # part_keys, n_part
    ctypes.POINTER(c_op_p), ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8,  # order, descs, n_order
    ctypes.POINTER(ctypes.c_uint8),                     # func_kinds
    ctypes.POINTER(c_op_p),                             # func_inputs
    ctypes.POINTER(ctypes.c_int64),                     # func_params
    ctypes.c_uint8,                                     # n_funcs
    ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8,    # frame_type, start, end
    ctypes.c_int64, ctypes.c_int64,                     # start_n, end_n
]
lib.td_window_op.restype = c_op_p
```

### Step 4: Add TeideLib convenience methods

```python
def asof_join(self, g, left_table, right_table, time_key,
              eq_keys=None, join_type=0):
    n_eq = len(eq_keys) if eq_keys else 0
    eq_arr = (c_op_p * n_eq)(*eq_keys) if eq_keys else None
    return self._lib.td_asof_join(g, left_table, right_table, time_key,
                                   eq_arr, n_eq, join_type)

def window(self, g, table_node, part_keys, order_keys, order_descs,
           func_kinds, func_inputs, func_params,
           frame_type=0, frame_start=0, frame_end=4,
           frame_start_n=0, frame_end_n=0):
    n_part = len(part_keys)
    n_order = len(order_keys)
    n_funcs = len(func_kinds)
    pk = (c_op_p * n_part)(*part_keys) if n_part else None
    ok = (c_op_p * n_order)(*order_keys) if n_order else None
    od = (ctypes.c_uint8 * n_order)(*order_descs) if n_order else None
    fk = (ctypes.c_uint8 * n_funcs)(*func_kinds)
    fi = (c_op_p * n_funcs)(*func_inputs)
    fp = (ctypes.c_int64 * n_funcs)(*func_params)
    return self._lib.td_window_op(g, table_node,
                                   pk, n_part, ok, od, n_order,
                                   fk, fi, fp, n_funcs,
                                   frame_type, frame_start, frame_end,
                                   frame_start_n, frame_end_n)
```

### Step 5: Add high-level API

Add to `Expr`:

```python
def window_func(self, kind, param=0):
    """Mark this expression as a window function input."""
    return Expr("window_func", kind=kind, arg=self, param=param)
```

Add to `Table`:

```python
def asof_join(self, right, time_col, on=None, how="inner"):
    """ASOF join with another table on a time/ordered column.

    Args:
        right: Table to join with.
        time_col: Name of the time/ordered column.
        on: Optional equality key column(s) for partitioning.
        how: "inner" or "left".
    """
    if isinstance(on, str):
        on = [on]
    join_type = {"inner": 0, "left": 1}.get(how, 0)
    lib = self._lib
    g = lib.graph_new(self._ptr)
    try:
        left_table = lib.const_table(g, self._ptr)
        right_table = lib.const_table(g, right._ptr)
        time_key = lib.scan(g, time_col)
        eq_keys = [lib.scan(g, k) for k in on] if on else None
        result_node = lib.asof_join(g, left_table, right_table,
                                     time_key, eq_keys, join_type)
        root = lib.optimize(g, result_node)
        result_ptr = lib.execute(g, root)
        if not result_ptr or result_ptr < 32:
            raise RuntimeError(f"ASOF join failed (error code {result_ptr})")
        return Table(lib, result_ptr)
    finally:
        lib.graph_free(g)
```

Add to `Query`:

```python
def window(self, partition_by, order_by, funcs, order_desc=None,
           frame_type=None, frame_start=None, frame_end=None,
           frame_start_n=0, frame_end_n=0):
    """Add a window operation.

    Args:
        partition_by: list of column name strings
        order_by: list of column name strings
        funcs: list of Expr with kind="window_func"
        order_desc: list of bool (default all False)
        frame_type/start/end: frame specification (defaults to ROWS UNBOUNDED)
    """
    self._ops.append(("window", {
        "partition_by": list(partition_by) if partition_by else [],
        "order_by": list(order_by) if order_by else [],
        "funcs": list(funcs),
        "order_desc": order_desc,
        "frame_type": frame_type if frame_type is not None else 0,
        "frame_start": frame_start if frame_start is not None else 0,
        "frame_end": frame_end if frame_end is not None else 4,
        "frame_start_n": frame_start_n,
        "frame_end_n": frame_end_n,
    }))
    return self
```

Add window handling in `_execute_ops()`:

```python
elif op[0] == "window":
    spec = op[1]
    if current is None:
        current = lib.const_table(g, self._ptr)
    if filter_pred is not None:
        current = lib._lib.td_filter(g, current, filter_pred)
        filter_pred = None

    part_keys = [lib.scan(g, n) for n in spec["partition_by"]]
    order_keys = [lib.scan(g, n) for n in spec["order_by"]]
    order_descs = spec["order_desc"] or [False] * len(order_keys)
    order_descs = [1 if d else 0 for d in order_descs]

    func_kinds = []
    func_inputs = []
    func_params = []
    for f in spec["funcs"]:
        if f.kind != "window_func":
            raise ValueError("window() requires Expr.window_func() expressions")
        func_kinds.append(f.kw["kind"])
        func_inputs.append(_emit_expr(lib, g, f.kw["arg"]))
        func_params.append(f.kw.get("param", 0))

    n_part = len(part_keys)
    n_order = len(order_keys)
    n_funcs = len(func_kinds)

    pk = (ctypes.c_void_p * n_part)(*part_keys) if n_part else None
    ok = (ctypes.c_void_p * n_order)(*order_keys) if n_order else None
    od = (ctypes.c_uint8 * n_order)(*order_descs) if n_order else None
    fk = (ctypes.c_uint8 * n_funcs)(*func_kinds)
    fi = (ctypes.c_void_p * n_funcs)(*func_inputs)
    fp = (ctypes.c_int64 * n_funcs)(*func_params)
    pinned.extend([pk, ok, od, fk, fi, fp])

    current = lib._lib.td_window_op(
        g, current, pk, n_part, ok, od, n_order,
        fk, fi, fp, n_funcs,
        spec["frame_type"], spec["frame_start"], spec["frame_end"],
        spec["frame_start_n"], spec["frame_end_n"])
```

### Step 6: Run tests

Run: `pytest tests/test_api_expr.py -v`
Expected: PASS

### Step 7: Commit

```bash
git add teide/__init__.py teide/api.py tests/test_api_expr.py
git commit -m "feat: add window functions and ASOF join"
```

---

## Task 11: Multi-table support

Binds: `td_graph_add_table`, `td_scan_table`

**Files:**
- Modify: `teide/__init__.py`
- Test: `tests/test_smoke.py`

### Step 1: Write failing test

Add to `tests/test_smoke.py`:

```python
def test_teidelib_has_multi_table_methods():
    from teide import TeideLib
    assert hasattr(TeideLib, 'graph_add_table')
    assert hasattr(TeideLib, 'scan_table')
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_smoke.py::test_teidelib_has_multi_table_methods -v`
Expected: FAIL

### Step 3: Add signatures and methods

In `_setup_signatures()`:

```python
# ===== Multi-Table =====
lib.td_graph_add_table.argtypes = [c_graph_p, c_td_p]
lib.td_graph_add_table.restype = ctypes.c_uint16

lib.td_scan_table.argtypes = [c_graph_p, ctypes.c_uint16, ctypes.c_char_p]
lib.td_scan_table.restype = c_op_p
```

Add convenience methods:

```python
def graph_add_table(self, g, tbl):
    return self._lib.td_graph_add_table(g, tbl)

def scan_table(self, g, table_id, col_name):
    return self._lib.td_scan_table(g, table_id,
                                    col_name.encode('utf-8'))
```

### Step 4: Run tests

Run: `pytest tests/test_smoke.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/__init__.py tests/test_smoke.py
git commit -m "feat: add multi-table graph support"
```

---

## Task 12: Graph relationship API (CSR)

Binds: `td_rel_build`, `td_rel_from_edges`, `td_rel_save`, `td_rel_load`, `td_rel_mmap`, `td_rel_free`

**Files:**
- Modify: `teide/__init__.py`
- Test: `tests/test_smoke.py`

### Step 1: Write failing test

Add to `tests/test_smoke.py`:

```python
def test_teidelib_has_relationship_methods():
    from teide import TeideLib
    for method in ['rel_build', 'rel_from_edges', 'rel_save',
                   'rel_load', 'rel_mmap', 'rel_free']:
        assert hasattr(TeideLib, method), f"TeideLib missing: {method}"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_smoke.py::test_teidelib_has_relationship_methods -v`
Expected: FAIL

### Step 3: Add signatures and methods

In `_setup_signatures()`, use `c_td_p` for `td_rel_t*` (opaque pointer):

```python
# ===== CSR / Relationship API =====
c_rel_p = ctypes.c_void_p  # td_rel_t*

lib.td_rel_build.argtypes = [c_td_p, ctypes.c_char_p,
                               ctypes.c_int64, ctypes.c_bool]
lib.td_rel_build.restype = c_rel_p

lib.td_rel_from_edges.argtypes = [c_td_p,
                                    ctypes.c_char_p, ctypes.c_char_p,
                                    ctypes.c_int64, ctypes.c_int64,
                                    ctypes.c_bool]
lib.td_rel_from_edges.restype = c_rel_p

lib.td_rel_save.argtypes = [c_rel_p, ctypes.c_char_p]
lib.td_rel_save.restype = ctypes.c_int32  # td_err_t

lib.td_rel_load.argtypes = [ctypes.c_char_p]
lib.td_rel_load.restype = c_rel_p

lib.td_rel_mmap.argtypes = [ctypes.c_char_p]
lib.td_rel_mmap.restype = c_rel_p

lib.td_rel_free.argtypes = [c_rel_p]
lib.td_rel_free.restype = None
```

Add convenience methods:

```python
def rel_build(self, from_table, fk_col, n_target_nodes, sort_targets=False):
    return self._lib.td_rel_build(from_table,
                                   fk_col.encode('utf-8'),
                                   n_target_nodes, sort_targets)

def rel_from_edges(self, edge_table, src_col, dst_col,
                   n_src_nodes, n_dst_nodes, sort_targets=False):
    return self._lib.td_rel_from_edges(
        edge_table,
        src_col.encode('utf-8'), dst_col.encode('utf-8'),
        n_src_nodes, n_dst_nodes, sort_targets)

def rel_save(self, rel, path):
    err = self._lib.td_rel_save(rel, path.encode('utf-8'))
    if err != 0:
        raise RuntimeError(f"rel_save failed: {self.err_str(err)}")

def rel_load(self, path):
    return self._lib.td_rel_load(path.encode('utf-8'))

def rel_mmap(self, path):
    return self._lib.td_rel_mmap(path.encode('utf-8'))

def rel_free(self, rel):
    self._lib.td_rel_free(rel)
```

### Step 4: Run tests

Run: `pytest tests/test_smoke.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/__init__.py tests/test_smoke.py
git commit -m "feat: add CSR relationship API bindings"
```

---

## Task 13: Graph traversal ops

Binds: `td_expand`, `td_var_expand`, `td_shortest_path`, `td_wco_join`

**Files:**
- Modify: `teide/__init__.py`
- Test: `tests/test_smoke.py`

### Step 1: Write failing test

Add to `tests/test_smoke.py`:

```python
def test_teidelib_has_graph_traversal_methods():
    from teide import TeideLib
    for method in ['expand', 'var_expand', 'shortest_path', 'wco_join']:
        assert hasattr(TeideLib, method), f"TeideLib missing: {method}"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_smoke.py::test_teidelib_has_graph_traversal_methods -v`
Expected: FAIL

### Step 3: Add signatures and methods

In `_setup_signatures()`:

```python
# ===== Graph Traversal =====
lib.td_expand.argtypes = [c_graph_p, c_op_p, ctypes.c_void_p, ctypes.c_uint8]
lib.td_expand.restype = c_op_p

lib.td_var_expand.argtypes = [c_graph_p, c_op_p, ctypes.c_void_p,
                               ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8,
                               ctypes.c_bool]
lib.td_var_expand.restype = c_op_p

lib.td_shortest_path.argtypes = [c_graph_p, c_op_p, c_op_p,
                                   ctypes.c_void_p, ctypes.c_uint8]
lib.td_shortest_path.restype = c_op_p

lib.td_wco_join.argtypes = [c_graph_p,
                              ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint8,
                              ctypes.c_uint8]
lib.td_wco_join.restype = c_op_p
```

Add convenience methods:

```python
def expand(self, g, src_nodes, rel, direction=0):
    """1-hop CSR neighbor expansion. direction: 0=fwd, 1=rev, 2=both."""
    return self._lib.td_expand(g, src_nodes, rel, direction)

def var_expand(self, g, start_nodes, rel, direction=0,
               min_depth=1, max_depth=3, track_path=False):
    """Variable-length BFS/DFS traversal."""
    return self._lib.td_var_expand(g, start_nodes, rel, direction,
                                    min_depth, max_depth, track_path)

def shortest_path(self, g, src, dst, rel, max_depth=10):
    """BFS shortest path between source and destination nodes."""
    return self._lib.td_shortest_path(g, src, dst, rel, max_depth)

def wco_join(self, g, rels, n_vars):
    """Worst-case optimal join (LFTJ)."""
    n = len(rels)
    arr = (ctypes.c_void_p * n)(*rels)
    return self._lib.td_wco_join(g, arr, n, n_vars)
```

### Step 4: Run tests

Run: `pytest tests/test_smoke.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/__init__.py tests/test_smoke.py
git commit -m "feat: add graph traversal ops (expand, var_expand, shortest_path, wco_join)"
```

---

## Task 14: Add min2/max2 to Expr + _emit_expr binop map

The C functions `td_min2`/`td_max2` have signatures but no Expr methods or emission paths.

**Files:**
- Modify: `teide/api.py`
- Test: `tests/test_api_expr.py`

### Step 1: Write failing test

Add to `tests/test_api_expr.py`:

```python
class TestMinMaxBinary:
    def test_min2(self):
        e = col("a").min2(col("b"))
        assert e.kind == "binop"
        assert e.kw["op"] == "min2"

    def test_max2(self):
        e = col("a").max2(col("b"))
        assert e.kind == "binop"
        assert e.kw["op"] == "max2"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_api_expr.py::TestMinMaxBinary -v`
Expected: FAIL

### Step 3: Add Expr methods and emission

Add to `Expr` class:

```python
def min2(self, other): return _binop("min2", self, _wrap(other))
def max2(self, other): return _binop("max2", self, _wrap(other))
```

Add to `binop_map` in `_emit_expr()`:

```python
"min2": lib._lib.td_min2,
"max2": lib._lib.td_max2,
```

### Step 4: Run tests

Run: `pytest tests/test_api_expr.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/api.py tests/test_api_expr.py
git commit -m "feat: add min2/max2 element-wise binary ops to Expr"
```

---

## Task 15: Update `_DTYPE_NAMES`, `Series`, and `Table.__str__` for new types

The `_DTYPE_NAMES` dict in `api.py` is missing several types. `Series._get_val` and `Series.to_list` need support for `TD_I16`, `TD_U8`, `TD_DATE`, `TD_TIME`, `TD_TIMESTAMP`.

**Files:**
- Modify: `teide/api.py`
- Test: `tests/test_api_expr.py`

### Step 1: Write failing test

Add to `tests/test_api_expr.py`:

```python
class TestDtypeNames:
    def test_all_types_have_names(self):
        from teide.api import _DTYPE_NAMES
        from teide import (TD_BOOL, TD_U8, TD_CHAR, TD_I16, TD_I32, TD_I64,
                           TD_F64, TD_DATE, TD_TIME, TD_TIMESTAMP, TD_GUID, TD_SYM)
        for t in [TD_BOOL, TD_U8, TD_CHAR, TD_I16, TD_I32, TD_I64, TD_F64,
                  TD_DATE, TD_TIME, TD_TIMESTAMP, TD_GUID, TD_SYM]:
            assert t in _DTYPE_NAMES, f"Missing dtype name for type {t}"
```

### Step 2: Run test to verify it fails

Run: `pytest tests/test_api_expr.py::TestDtypeNames -v`
Expected: FAIL

### Step 3: Update `_DTYPE_NAMES` and `Series`

In `api.py`, update imports:

```python
from teide import (TeideLib, TD_I64, TD_F64, TD_I32, TD_I16, TD_U8, TD_CHAR,
                   TD_BOOL, TD_SYM, TD_TABLE, TD_DATE, TD_TIME, TD_TIMESTAMP, TD_GUID)
```

Update `_DTYPE_NAMES`:

```python
_DTYPE_NAMES = {
    TD_BOOL: "bool", TD_U8: "u8", TD_CHAR: "char",
    TD_I16: "i16", TD_I32: "i32", TD_I64: "i64", TD_F64: "f64",
    TD_DATE: "date", TD_TIME: "time", TD_TIMESTAMP: "timestamp",
    TD_GUID: "guid", TD_SYM: "sym",
}
```

Add to `Series._get_val()` (after the existing dtype checks):

```python
elif self.dtype == TD_I16:
    return (ctypes.c_int16 * 1).from_address(data_ptr + i * 2)[0]
elif self.dtype == TD_U8:
    return (ctypes.c_uint8 * 1).from_address(data_ptr + i)[0]
elif self.dtype == TD_DATE:
    return (ctypes.c_int32 * 1).from_address(data_ptr + i * 4)[0]
elif self.dtype in (TD_TIME, TD_TIMESTAMP):
    return (ctypes.c_int64 * 1).from_address(data_ptr + i * 8)[0]
```

Add to `Series.to_list()`:

```python
elif self.dtype == TD_I16:
    arr = (ctypes.c_int16 * n).from_address(data_ptr)
    return [arr[i] for i in range(n)]
elif self.dtype == TD_U8:
    arr = (ctypes.c_uint8 * n).from_address(data_ptr)
    return [arr[i] for i in range(n)]
elif self.dtype == TD_DATE:
    arr = (ctypes.c_int32 * n).from_address(data_ptr)
    return [arr[i] for i in range(n)]
elif self.dtype in (TD_TIME, TD_TIMESTAMP):
    arr = (ctypes.c_int64 * n).from_address(data_ptr)
    return [arr[i] for i in range(n)]
```

Add to `Series.to_numpy()`:

```python
elif self.dtype == TD_I16:
    return np.ctypeslib.as_array(
        (ctypes.c_int16 * n).from_address(data_ptr))
elif self.dtype == TD_U8:
    return np.ctypeslib.as_array(
        (ctypes.c_uint8 * n).from_address(data_ptr))
elif self.dtype == TD_DATE:
    return np.ctypeslib.as_array(
        (ctypes.c_int32 * n).from_address(data_ptr))
elif self.dtype in (TD_TIME, TD_TIMESTAMP):
    return np.ctypeslib.as_array(
        (ctypes.c_int64 * n).from_address(data_ptr))
```

Update `_is_numeric`:

```python
def _is_numeric(dtype):
    return dtype in (TD_I16, TD_I32, TD_I64, TD_F64, TD_U8, TD_DATE, TD_TIME, TD_TIMESTAMP)
```

### Step 4: Run tests

Run: `pytest tests/test_api_expr.py -v`
Expected: PASS

### Step 5: Commit

```bash
git add teide/api.py tests/test_api_expr.py
git commit -m "feat: add dtype names and Series support for all types"
```

---

## Task 16: Final integration smoke test + update `__init__.py` re-exports

Verify the full public API is coherent.

**Files:**
- Modify: `teide/__init__.py` (re-exports)
- Test: `tests/test_smoke.py`

### Step 1: Write integration test

Add to `tests/test_smoke.py`:

```python
def test_full_expr_api():
    """Verify all Expr methods are callable and return Expr objects."""
    from teide.api import col, lit, Expr
    from teide import TD_F64, TD_EXTRACT_YEAR, TD_WIN_ROW_NUMBER

    x = col("x")

    # Arithmetic
    assert isinstance(x + 1, Expr)
    assert isinstance(x - 1, Expr)
    assert isinstance(x * 2, Expr)
    assert isinstance(x / 2, Expr)
    assert isinstance(x % 3, Expr)

    # Comparison
    assert isinstance(x > 0, Expr)
    assert isinstance(x < 0, Expr)
    assert isinstance(x == 0, Expr)
    assert isinstance(x != 0, Expr)

    # Logical
    assert isinstance((x > 0) & (x < 10), Expr)
    assert isinstance((x > 0) | (x < 10), Expr)
    assert isinstance(~(x > 0), Expr)

    # Unary math
    assert isinstance((-x), Expr)
    assert isinstance(x.sqrt(), Expr)
    assert isinstance(x.log(), Expr)
    assert isinstance(x.exp(), Expr)
    assert isinstance(x.ceil(), Expr)
    assert isinstance(x.floor(), Expr)
    assert isinstance(x.isnull(), Expr)

    # Aggregations
    assert isinstance(x.sum(), Expr)
    assert isinstance(x.mean(), Expr)
    assert isinstance(x.min(), Expr)
    assert isinstance(x.max(), Expr)
    assert isinstance(x.count(), Expr)
    assert isinstance(x.first(), Expr)
    assert isinstance(x.last(), Expr)
    assert isinstance(x.prod(), Expr)
    assert isinstance(x.count_distinct(), Expr)
    assert isinstance(x.stddev(), Expr)
    assert isinstance(x.var(), Expr)

    # String
    s = col("name")
    assert isinstance(s.like("A%"), Expr)
    assert isinstance(s.ilike("a%"), Expr)
    assert isinstance(s.upper(), Expr)
    assert isinstance(s.lower(), Expr)
    assert isinstance(s.strlen(), Expr)
    assert isinstance(s.trim(), Expr)
    assert isinstance(s.substr(0, 5), Expr)
    assert isinstance(s.replace("a", "b"), Expr)
    assert isinstance(s.concat(col("b")), Expr)

    # Date/time
    ts = col("ts")
    assert isinstance(ts.year(), Expr)
    assert isinstance(ts.month(), Expr)
    assert isinstance(ts.day(), Expr)
    assert isinstance(ts.hour(), Expr)
    assert isinstance(ts.extract(TD_EXTRACT_YEAR), Expr)
    assert isinstance(ts.date_trunc(TD_EXTRACT_YEAR), Expr)

    # Cast / conditional
    assert isinstance(x.cast(TD_F64), Expr)
    assert isinstance((x > 0).if_else(x, lit(0)), Expr)

    # Binary min/max
    assert isinstance(x.min2(col("y")), Expr)
    assert isinstance(x.max2(col("y")), Expr)

    # Window
    assert isinstance(x.window_func(TD_WIN_ROW_NUMBER), Expr)

    # Alias
    assert isinstance(x.alias("result"), Expr)
```

### Step 2: Update re-exports in `__init__.py`

Add to the bottom of `__init__.py` (extend existing re-export line):

```python
from teide.api import Context, col, lit, Expr, Table, Series, Query, GroupBy  # noqa: E402,F401
```

This is already close; just add `GroupBy` if missing.

### Step 3: Run full test suite

Run: `pytest tests/ -v`
Expected: ALL PASS

### Step 4: Commit

```bash
git add teide/__init__.py tests/test_smoke.py
git commit -m "feat: complete libteide wrap — integration tests and re-exports"
```

---

## Summary of all gaps filled

| Category | Functions wrapped |
|----------|-----------------|
| Error handling | `td_err_str` |
| Memory system | `td_alloc_copy`, `td_cow`, `td_pool_init`, `td_mem_stats`, `td_heap_gc`, `td_heap_release_pages` |
| Atom constructors | `td_u8`, `td_char`, `td_i16`, `td_i32`, `td_str`, `td_sym`, `td_date`, `td_time`, `td_timestamp`, `td_guid` |
| Vector/List | `td_sym_vec_new`, `td_vec_set`, `td_vec_concat`, `td_vec_set_null`, `td_vec_is_null`, `td_list_new/append/get/set` |
| String | `td_str_cmp`, `td_like`, `td_ilike`, `td_upper`, `td_lower`, `td_strlen`, `td_substr`, `td_replace`, `td_trim_op`, `td_concat` |
| Symbol | `td_sym_count` |
| Table | `td_table_set_col_name`, `td_parted_nrows`, `td_table_schema` |
| Date/time | `td_extract`, `td_date_trunc` |
| Reductions | `td_count_distinct`, `td_stddev`, `td_stddev_pop`, `td_var`, `td_var_pop` |
| Structural | `td_select`, `td_distinct`, `td_alias`, `td_materialize`, `td_cast`, `td_if` |
| Window/ASOF | `td_window_op`, `td_asof_join` |
| Multi-table | `td_graph_add_table`, `td_scan_table` |
| Graph/CSR | `td_rel_build`, `td_rel_from_edges`, `td_rel_save/load/mmap/free`, `td_expand`, `td_var_expand`, `td_shortest_path`, `td_wco_join` |
| Storage I/O | `td_write_csv`, `td_col_save/load/mmap`, `td_meta_save_d/load_d` |
| Optimizer | `td_fuse_pass` |
| Struct fix | `_td_graph_t` corrected to match C layout |
| Constants | `TD_GUID`, `TD_SEL`, `OP_COUNT_DISTINCT`, `OP_STDDEV*`, `OP_VAR*`, `TD_EXTRACT_*`, `TD_WIN_*`, `TD_FRAME_*`, `TD_BOUND_*`, `TD_JOIN_*` |

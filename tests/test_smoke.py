"""Basic import tests -- no libteide required."""
import pytest


def test_import_teide_core():
    from teide import TD_I64, TD_F64, TD_BOOL, TD_SYM


def test_import_expr_api():
    from teide.api import Expr, col, lit
    e = col("x") + lit(1)
    assert e.kind == "binop"


def test_import_compat():
    from teide._compat import require
    with pytest.raises(ImportError, match="pip install teide"):
        require("nonexistent_package_xyz", "fake")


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


def test_teidelib_has_memory_methods():
    """Verify TeideLib exposes memory management methods as callable."""
    from teide import TeideLib
    for method in ['err_str', 'alloc_copy', 'cow', 'pool_init',
                   'mem_stats', 'heap_gc', 'heap_release_pages']:
        attr = getattr(TeideLib, method, None)
        assert attr is not None, f"TeideLib missing method: {method}"
        assert callable(attr), f"TeideLib.{method} is not callable"


def test_pool_init_rejects_negative():
    """Verify pool_init validates n_workers is non-negative."""
    from teide import TeideLib
    import pytest
    lib = object.__new__(TeideLib)  # create without __init__ (no C lib needed)
    with pytest.raises(ValueError, match="non-negative"):
        lib.pool_init(-1)
    with pytest.raises(ValueError, match="non-negative"):
        lib.pool_init(-100)

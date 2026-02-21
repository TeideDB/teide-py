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

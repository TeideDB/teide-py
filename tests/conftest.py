"""Shared fixtures for teide tests.

Most adapter tests work with raw ctypes buffers and don't require
libteide. Tests that need the C library should be marked with
@pytest.mark.requires_lib and will be skipped if libteide is not found.
"""
import ctypes
import pytest


def _lib_available():
    try:
        from teide import TeideLib
        TeideLib()
        return True
    except OSError:
        return False


requires_lib = pytest.mark.skipif(
    not _lib_available(),
    reason="libteide shared library not found"
)

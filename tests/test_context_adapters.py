"""Test Context adapter convenience methods."""


class TestContextKdb:
    def test_kdb_method_exists(self):
        """Context.kdb() should exist."""
        from teide.api import Context
        assert hasattr(Context, 'kdb')

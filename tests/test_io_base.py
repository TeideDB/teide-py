"""Tests for adapter base classes."""
import pytest


class TestBaseAdapter:
    def test_read_raises_not_implemented(self):
        from teide.io._base import BaseAdapter
        adapter = BaseAdapter.__new__(BaseAdapter)
        with pytest.raises(NotImplementedError):
            adapter.read("source")

    def test_write_raises_not_implemented(self):
        from teide.io._base import BaseAdapter
        adapter = BaseAdapter.__new__(BaseAdapter)
        with pytest.raises(NotImplementedError):
            adapter.write(None, "dest")

    def test_close_is_noop(self):
        from teide.io._base import BaseAdapter
        adapter = BaseAdapter.__new__(BaseAdapter)
        adapter.close()


class TestStreamAdapter:
    def test_subscribe_raises_not_implemented(self):
        from teide.io._base import StreamAdapter
        adapter = StreamAdapter.__new__(StreamAdapter)
        with pytest.raises(NotImplementedError):
            adapter.subscribe(lambda x: x)

    def test_unsubscribe_raises_not_implemented(self):
        from teide.io._base import StreamAdapter
        adapter = StreamAdapter.__new__(StreamAdapter)
        with pytest.raises(NotImplementedError):
            adapter.unsubscribe()

    def test_is_subclass_of_base(self):
        from teide.io._base import BaseAdapter, StreamAdapter
        assert issubclass(StreamAdapter, BaseAdapter)

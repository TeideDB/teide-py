"""Adapter protocol base classes."""


class BaseAdapter:
    """Base class for batch IO adapters.

    Subclasses implement read() and write() operating on raw
    c_void_p (td_t*) pointers. The caller wraps results in
    Table at the boundary.
    """

    def __init__(self, lib):
        self._lib = lib

    def read(self, source, **opts):
        """External source -> td_t* table pointer (c_void_p)."""
        raise NotImplementedError

    def write(self, table_ptr, dest, **opts):
        """td_t* table pointer -> external destination."""
        raise NotImplementedError

    def close(self):
        """Release adapter resources."""
        pass


class StreamAdapter(BaseAdapter):
    """Base class for adapters that receive async data pushes."""

    def subscribe(self, callback, **opts):
        """Register callback(c_void_p) for incoming table data."""
        raise NotImplementedError

    def unsubscribe(self):
        """Stop receiving data."""
        raise NotImplementedError

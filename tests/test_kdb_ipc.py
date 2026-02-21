"""Tests for kdb+ IPC wire protocol -- pure byte manipulation, no network."""
import struct
import pytest


def _ipc_header(msg_type, length):
    """Build 8-byte IPC header: little-endian, msg_type, compressed=0, 0, total_length."""
    return struct.pack('<BBBBI', 1, msg_type, 0, 0, length)


class TestDeserializeAtoms:
    def test_long_atom(self):
        from teide.io.kdb import deserialize
        # kdb+ long atom: type=-7, value=42
        payload = struct.pack('<b', -7) + struct.pack('<q', 42)
        msg = _ipc_header(2, 8 + len(payload)) + payload
        result = deserialize(memoryview(msg))
        assert result == 42

    def test_float_atom(self):
        from teide.io.kdb import deserialize
        payload = struct.pack('<b', -9) + struct.pack('<d', 3.14)
        msg = _ipc_header(2, 8 + len(payload)) + payload
        result = deserialize(memoryview(msg))
        assert abs(result - 3.14) < 1e-10

    def test_bool_atom(self):
        from teide.io.kdb import deserialize
        payload = struct.pack('<b', -1) + struct.pack('<B', 1)
        msg = _ipc_header(2, 8 + len(payload)) + payload
        result = deserialize(memoryview(msg))
        assert result is True

    def test_symbol_atom(self):
        from teide.io.kdb import deserialize
        # kdb+ symbol atom: type=-11, null-terminated string
        payload = struct.pack('<b', -11) + b"hello\x00"
        msg = _ipc_header(2, 8 + len(payload)) + payload
        result = deserialize(memoryview(msg))
        assert result == "hello"


class TestDeserializeVectors:
    def test_long_vector(self):
        from teide.io.kdb import deserialize
        # kdb+ long vector: type=7, attrs=0, length=3, data=[10,20,30]
        payload = struct.pack('<bBI', 7, 0, 3) + struct.pack('<3q', 10, 20, 30)
        msg = _ipc_header(2, 8 + len(payload)) + payload
        result = deserialize(memoryview(msg))
        assert result == [10, 20, 30]

    def test_float_vector(self):
        from teide.io.kdb import deserialize
        payload = struct.pack('<bBI', 9, 0, 2) + struct.pack('<2d', 1.5, 2.5)
        msg = _ipc_header(2, 8 + len(payload)) + payload
        result = deserialize(memoryview(msg))
        assert len(result) == 2
        assert abs(result[0] - 1.5) < 1e-10

    def test_symbol_vector(self):
        from teide.io.kdb import deserialize
        # kdb+ symbol vector: type=11, attrs=0, length=2, null-terminated strings
        syms = b"abc\x00def\x00"
        payload = struct.pack('<bBI', 11, 0, 2) + syms
        msg = _ipc_header(2, 8 + len(payload)) + payload
        result = deserialize(memoryview(msg))
        assert result == ["abc", "def"]


class TestDeserializeTable:
    def test_simple_table(self):
        """Deserialize a kdb+ table with 2 columns: x (long), y (float)."""
        from teide.io.kdb import deserialize

        # Column names: symbol vector ["x", "y"]
        sym_vec = struct.pack('<bBI', 11, 0, 2) + b"x\x00y\x00"

        # Column x: long vector [1, 2, 3]
        col_x = struct.pack('<bBI', 7, 0, 3) + struct.pack('<3q', 1, 2, 3)

        # Column y: float vector [1.0, 2.0, 3.0]
        col_y = struct.pack('<bBI', 9, 0, 3) + struct.pack('<3d', 1.0, 2.0, 3.0)

        # General list wrapping the columns: type=0, attrs=0, length=2
        col_list = struct.pack('<bBI', 0, 0, 2) + col_x + col_y

        # Dict: type=99, keys, values
        dict_body = struct.pack('<b', 99) + sym_vec + col_list

        # Table: type=98, 0x01, then the dict
        table_body = struct.pack('<bB', 98, 1) + dict_body

        msg = _ipc_header(2, 8 + len(table_body)) + table_body
        result = deserialize(memoryview(msg))

        assert isinstance(result, dict)
        assert list(result.keys()) == ["x", "y"]
        assert result["x"] == [1, 2, 3]
        assert len(result["y"]) == 3


# ---------------------------------------------------------------------------
# MockLib for deserialize_to_teide tests
# ---------------------------------------------------------------------------

class _MockInnerLib:
    """Mock for lib._lib that records td_vec_from_raw calls."""

    def __init__(self):
        self.calls = []
        self._next_ptr = 0xA000

    def td_vec_from_raw(self, dtype, src, n):
        # src is a ctypes array; grab raw bytes for later assertions
        import ctypes
        nbytes = ctypes.sizeof(src)
        raw = bytes(ctypes.cast(src, ctypes.POINTER(ctypes.c_byte * nbytes)).contents)
        ptr = self._next_ptr
        self._next_ptr += 1
        self.calls.append(('td_vec_from_raw', dtype, raw, n, ptr))
        return ptr


class MockLib:
    """Fake TeideLib that records calls for testing deserialize_to_teide."""

    def __init__(self):
        self._lib = _MockInnerLib()
        self._sym_counter = 100
        self._sym_map = {}
        self.calls = []  # records (method, *args)
        self._tbl_ptr = 0xB000

    def sym_intern(self, s):
        if s not in self._sym_map:
            self._sym_map[s] = self._sym_counter
            self._sym_counter += 1
        sid = self._sym_map[s]
        self.calls.append(('sym_intern', s, sid))
        return sid

    def table_new(self, ncols):
        ptr = self._tbl_ptr
        self._tbl_ptr += 1
        self.calls.append(('table_new', ncols, ptr))
        return ptr

    def table_add_col(self, tbl, name_id, col_ptr):
        self.calls.append(('table_add_col', tbl, name_id, col_ptr))
        return tbl  # return same table ptr


def _build_table_msg(*columns):
    """Build a complete IPC message containing a table.

    Each column is (name_str, kdb_type, data_bytes).
    """
    # Column names: symbol vector
    names_payload = b''
    for name, _, _ in columns:
        names_payload += name.encode('utf-8') + b'\x00'
    sym_vec = struct.pack('<bBI', 11, 0, len(columns)) + names_payload

    # Column vectors
    col_vecs = b''
    for _, ktype, data in columns:
        col_vecs += struct.pack('<bBI', ktype, 0, len(data) // {
            1: 1, 4: 1, 5: 2, 6: 4, 7: 8, 8: 4, 9: 8, 11: 1, 12: 8, 14: 4
        }.get(ktype, 1)) + data

    # General list wrapping columns
    col_list = struct.pack('<bBI', 0, 0, len(columns)) + col_vecs

    # Dict: type=99, keys (sym_vec), values (col_list)
    dict_body = struct.pack('<b', 99) + sym_vec + col_list

    # Table: type=98, flip=0x01, then dict
    table_body = struct.pack('<bB', 98, 1) + dict_body

    return _ipc_header(2, 8 + len(table_body)) + table_body


def _build_table_msg_sym(*columns):
    """Build IPC message for a table with mixed types including symbols.

    Each column is (name_str, kdb_type, raw_data) for numeric types,
    or (name_str, 11, [str_list]) for symbol columns.
    """
    # Column names: symbol vector
    names_payload = b''
    for name, _, _ in columns:
        names_payload += name.encode('utf-8') + b'\x00'
    sym_vec = struct.pack('<bBI', 11, 0, len(columns)) + names_payload

    # Column vectors
    col_vecs = b''
    for _, ktype, data in columns:
        if ktype == 11:
            # symbol vector: data is list of strings
            sym_data = b''
            for s in data:
                sym_data += s.encode('utf-8') + b'\x00'
            col_vecs += struct.pack('<bBI', 11, 0, len(data)) + sym_data
        else:
            elem_size = {1: 1, 4: 1, 5: 2, 6: 4, 7: 8, 8: 4, 9: 8, 12: 8, 14: 4}[ktype]
            n = len(data) // elem_size
            col_vecs += struct.pack('<bBI', ktype, 0, n) + data

    # General list wrapping columns
    col_list = struct.pack('<bBI', 0, 0, len(columns)) + col_vecs

    # Dict: type=99
    dict_body = struct.pack('<b', 99) + sym_vec + col_list

    # Table: type=98, flip=0x01
    table_body = struct.pack('<bB', 98, 1) + dict_body

    return _ipc_header(2, 8 + len(table_body)) + table_body


class TestDeserializeToTeide:
    """Tests for deserialize_to_teide() using MockLib."""

    def test_deserialize_to_teide_non_table_fallback(self):
        """Atom input falls back to deserialize(), returns Python int."""
        from teide.io.kdb import deserialize_to_teide
        # kdb+ long atom: type=-7, value=42
        payload = struct.pack('<b', -7) + struct.pack('<q', 42)
        msg = _ipc_header(2, 8 + len(payload)) + payload
        lib = MockLib()
        result = deserialize_to_teide(msg, lib)
        assert result == 42
        # No lib calls should have been made
        assert lib.calls == []
        assert lib._lib.calls == []

    def test_deserialize_to_teide_long_columns(self):
        """Table with 2 KJ (long) columns; verify vec_from_buffer called with correct bytes."""
        from teide.io.kdb import deserialize_to_teide, KJ
        from teide import TD_I64

        col_a_data = struct.pack('<3q', 10, 20, 30)
        col_b_data = struct.pack('<3q', 40, 50, 60)
        msg = _build_table_msg(('a', KJ, col_a_data), ('b', KJ, col_b_data))

        lib = MockLib()
        result = deserialize_to_teide(msg, lib)

        # Should have called td_vec_from_raw for each column
        raw_calls = lib._lib.calls
        assert len(raw_calls) == 2
        # Column a
        assert raw_calls[0][1] == TD_I64  # dtype
        assert raw_calls[0][2] == col_a_data  # raw bytes
        assert raw_calls[0][3] == 3  # n elements
        # Column b
        assert raw_calls[1][1] == TD_I64
        assert raw_calls[1][2] == col_b_data
        assert raw_calls[1][3] == 3

        # Should have created a table
        table_new_calls = [c for c in lib.calls if c[0] == 'table_new']
        assert len(table_new_calls) == 1
        assert table_new_calls[0][1] == 2  # ncols

        # Should have added 2 columns
        add_col_calls = [c for c in lib.calls if c[0] == 'table_add_col']
        assert len(add_col_calls) == 2

    def test_deserialize_to_teide_float32_promotion(self):
        """Table with KE column; verify float64 bytes produced."""
        from teide.io.kdb import deserialize_to_teide, KE
        from teide import TD_F64

        # 2 float32 values
        col_data = struct.pack('<2f', 1.5, 2.5)
        msg = _build_table_msg(('price', KE, col_data))

        lib = MockLib()
        result = deserialize_to_teide(msg, lib)

        raw_calls = lib._lib.calls
        assert len(raw_calls) == 1
        assert raw_calls[0][1] == TD_F64  # promoted to f64
        assert raw_calls[0][3] == 2  # n elements

        # Verify the promoted bytes are correct float64 values
        promoted_bytes = raw_calls[0][2]
        assert len(promoted_bytes) == 16  # 2 * 8 bytes
        vals = struct.unpack('<2d', promoted_bytes)
        assert abs(vals[0] - 1.5) < 1e-6
        assert abs(vals[1] - 2.5) < 1e-6

    def test_deserialize_to_teide_symbol_column(self):
        """Table with KS column; verify sym_intern called per symbol."""
        from teide.io.kdb import deserialize_to_teide

        msg = _build_table_msg_sym(('sym', 11, ['AAPL', 'MSFT', 'GOOG']))

        lib = MockLib()
        result = deserialize_to_teide(msg, lib)

        # sym_intern should be called for each symbol value + column name
        intern_calls = [c for c in lib.calls if c[0] == 'sym_intern']
        # Column name 'sym' + 3 symbol values
        sym_values = [c[1] for c in intern_calls]
        assert 'AAPL' in sym_values
        assert 'MSFT' in sym_values
        assert 'GOOG' in sym_values
        assert 'sym' in sym_values

        # td_vec_from_raw called once for the symbol vector
        raw_calls = lib._lib.calls
        assert len(raw_calls) == 1

    def test_deserialize_to_teide_mixed_types(self):
        """Table with KJ + KF + KS columns."""
        from teide.io.kdb import deserialize_to_teide, KJ, KF
        from teide import TD_I64, TD_F64, TD_SYM

        col_id = struct.pack('<2q', 1, 2)
        col_px = struct.pack('<2d', 100.5, 200.75)

        msg = _build_table_msg_sym(
            ('id', KJ, col_id),
            ('px', KF, col_px),
            ('sym', 11, ['AA', 'BB']),
        )

        lib = MockLib()
        result = deserialize_to_teide(msg, lib)

        raw_calls = lib._lib.calls
        # 3 columns: id (zero-copy), px (zero-copy), sym (via vec_from_syms)
        assert len(raw_calls) == 3

        # id column: TD_I64
        assert raw_calls[0][1] == TD_I64
        assert raw_calls[0][2] == col_id
        assert raw_calls[0][3] == 2

        # px column: TD_F64
        assert raw_calls[1][1] == TD_F64
        assert raw_calls[1][2] == col_px
        assert raw_calls[1][3] == 2

        # sym column: TD_SYM
        assert raw_calls[2][1] == TD_SYM
        assert raw_calls[2][3] == 2

        # Table created with 3 columns
        table_new_calls = [c for c in lib.calls if c[0] == 'table_new']
        assert table_new_calls[0][1] == 3
        add_col_calls = [c for c in lib.calls if c[0] == 'table_add_col']
        assert len(add_col_calls) == 3

    def test_deserialize_to_teide_unsupported_column_type(self):
        """Table with KC (char vector, type 10) column raises ValueError."""
        from teide.io.kdb import deserialize_to_teide, KC

        # Build a table with a single KC column containing 3 chars "abc"
        char_data = b'abc'

        # Column names: symbol vector
        sym_vec = struct.pack('<bBI', 11, 0, 1) + b"name\x00"

        # Column vector: char vector type=10, attrs=0, length=3, data
        col_vec = struct.pack('<bBI', KC, 0, 3) + char_data

        # General list wrapping columns
        col_list = struct.pack('<bBI', 0, 0, 1) + col_vec

        # Dict: type=99
        dict_body = struct.pack('<b', 99) + sym_vec + col_list

        # Table: type=98, flip=0x01
        table_body = struct.pack('<bB', 98, 1) + dict_body

        msg = _ipc_header(2, 8 + len(table_body)) + table_body

        lib = MockLib()
        with pytest.raises(ValueError, match="Unsupported kdb\\+ column type"):
            deserialize_to_teide(msg, lib)

    def test_deserialize_to_teide_empty_table(self):
        """0-row table."""
        from teide.io.kdb import deserialize_to_teide, KJ, KF

        msg = _build_table_msg(
            ('x', KJ, b''),
            ('y', KF, b''),
        )

        lib = MockLib()
        result = deserialize_to_teide(msg, lib)

        raw_calls = lib._lib.calls
        assert len(raw_calls) == 2
        # Both columns have 0 elements
        assert raw_calls[0][3] == 0
        assert raw_calls[1][3] == 0

        # Table still created
        table_new_calls = [c for c in lib.calls if c[0] == 'table_new']
        assert len(table_new_calls) == 1


class TestSerialize:
    def test_serialize_string(self):
        from teide.io.kdb import serialize
        msg = serialize("select from trade", msg_type=1)
        assert len(msg) > 8
        assert msg[0] == 1  # little-endian
        assert msg[1] == 1  # sync

    def test_serialize_async(self):
        from teide.io.kdb import serialize
        msg = serialize("show 42", msg_type=0)
        assert msg[1] == 0  # async


# ---------------------------------------------------------------------------
# KDBAdapter wiring tests -- verify deserialize_to_teide is used when lib set
# ---------------------------------------------------------------------------

class TestKDBAdapterWiring:
    """Tests that KDBAdapter.sync/subscribe/read use deserialize_to_teide when lib is set."""

    def _make_adapter(self, lib):
        """Create a KDBAdapter with mocked socket (no real connection)."""
        from unittest.mock import patch, MagicMock
        from teide.io.kdb import KDBAdapter

        with patch.object(KDBAdapter, '__init__', lambda self, *a, **kw: None):
            adapter = KDBAdapter.__new__(KDBAdapter)
        # Manually set required attributes
        adapter._lib = lib
        adapter._sock = MagicMock()
        adapter._sock_lock = __import__('threading').Lock()
        adapter._sub_thread = None
        adapter._sub_running = False
        return adapter

    def test_sync_uses_deserialize_to_teide_when_lib_set(self):
        """sync() should call deserialize_to_teide when self._lib is not None."""
        from unittest.mock import patch, MagicMock
        from teide.io.kdb import KDBAdapter

        lib = MockLib()
        adapter = self._make_adapter(lib)

        # Build a fake IPC response (long atom = 42)
        payload = struct.pack('<b', -7) + struct.pack('<q', 42)
        fake_response = _ipc_header(2, 8 + len(payload)) + payload
        adapter._recv_message = MagicMock(return_value=fake_response)

        with patch('teide.io.kdb.deserialize_to_teide') as mock_dt:
            mock_dt.return_value = 42
            result = adapter.sync("select from trade")
            mock_dt.assert_called_once()
            # Verify it was called with a memoryview of the response and lib
            call_args = mock_dt.call_args
            assert bytes(call_args[0][0]) == fake_response
            assert call_args[0][1] is lib

    def test_sync_uses_deserialize_when_lib_is_none(self):
        """sync() should call deserialize (not deserialize_to_teide) when lib is None."""
        from unittest.mock import patch, MagicMock
        from teide.io.kdb import KDBAdapter

        adapter = self._make_adapter(None)

        payload = struct.pack('<b', -7) + struct.pack('<q', 42)
        fake_response = _ipc_header(2, 8 + len(payload)) + payload
        adapter._recv_message = MagicMock(return_value=fake_response)

        with patch('teide.io.kdb.deserialize_to_teide') as mock_dt, \
             patch('teide.io.kdb.deserialize') as mock_d:
            mock_d.return_value = 42
            result = adapter.sync("select from trade")
            mock_dt.assert_not_called()
            mock_d.assert_called_once()

    def test_sub_loop_uses_deserialize_to_teide_when_lib_set(self):
        """_sub_loop() should call deserialize_to_teide when self._lib is not None."""
        from unittest.mock import patch, MagicMock
        from teide.io.kdb import KDBAdapter

        lib = MockLib()
        adapter = self._make_adapter(lib)

        payload = struct.pack('<b', -7) + struct.pack('<q', 99)
        fake_msg = _ipc_header(0, 8 + len(payload)) + payload

        # Make _recv_message return one message, then raise to stop loop
        call_count = [0]
        def recv_side_effect():
            call_count[0] += 1
            if call_count[0] == 1:
                return fake_msg
            raise ConnectionError("done")

        adapter._recv_message = MagicMock(side_effect=recv_side_effect)
        adapter._sub_running = True

        received = []

        with patch('teide.io.kdb.deserialize_to_teide') as mock_dt:
            mock_dt.return_value = 99
            adapter._sub_loop(lambda r: received.append(r))
            mock_dt.assert_called_once()
            call_args = mock_dt.call_args
            assert bytes(call_args[0][0]) == fake_msg
            assert call_args[0][1] is lib

        assert received == [99]

    def test_sub_loop_uses_deserialize_when_lib_is_none(self):
        """_sub_loop() should call deserialize when lib is None."""
        from unittest.mock import patch, MagicMock
        from teide.io.kdb import KDBAdapter

        adapter = self._make_adapter(None)

        payload = struct.pack('<b', -7) + struct.pack('<q', 99)
        fake_msg = _ipc_header(0, 8 + len(payload)) + payload

        call_count = [0]
        def recv_side_effect():
            call_count[0] += 1
            if call_count[0] == 1:
                return fake_msg
            raise ConnectionError("done")

        adapter._recv_message = MagicMock(side_effect=recv_side_effect)
        adapter._sub_running = True

        received = []

        with patch('teide.io.kdb.deserialize_to_teide') as mock_dt, \
             patch('teide.io.kdb.deserialize') as mock_d:
            mock_d.return_value = 99
            adapter._sub_loop(lambda r: received.append(r))
            mock_dt.assert_not_called()
            mock_d.assert_called_once()

        assert received == [99]

    def test_read_returns_table_when_lib_set_and_result_is_int(self):
        """read() should wrap integer result in Table when lib is not None."""
        from unittest.mock import patch, MagicMock
        from teide.io.kdb import KDBAdapter

        lib = MockLib()
        adapter = self._make_adapter(lib)

        # Make sync() return an integer (table pointer)
        adapter.sync = MagicMock(return_value=0xB000)

        with patch('teide.api.Table') as MockTable:
            MockTable.return_value = "fake_table"
            result = adapter.read("select from trade")
            MockTable.assert_called_once_with(lib, 0xB000)
            assert result == "fake_table"

    def test_read_returns_raw_when_lib_is_none(self):
        """read() should return raw result when lib is None."""
        from unittest.mock import MagicMock
        from teide.io.kdb import KDBAdapter

        adapter = self._make_adapter(None)
        adapter.sync = MagicMock(return_value={"x": [1, 2, 3]})

        result = adapter.read("select from trade")
        assert result == {"x": [1, 2, 3]}

    def test_read_returns_raw_when_result_is_not_int(self):
        """read() should return non-int result as-is even when lib is set."""
        from unittest.mock import MagicMock
        from teide.io.kdb import KDBAdapter

        lib = MockLib()
        adapter = self._make_adapter(lib)
        adapter.sync = MagicMock(return_value="hello")

        result = adapter.read("select from trade")
        assert result == "hello"

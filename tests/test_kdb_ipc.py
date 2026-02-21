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

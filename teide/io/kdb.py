"""kdb+ IPC protocol adapter -- serialize/deserialize and KDBAdapter.

Implements the kdb+ IPC binary wire protocol for communication with
kdb+/q processes. Provides pure-Python serialization and deserialization
of kdb+ types plus a KDBAdapter class for sync/async queries and
pub-sub streaming.

IPC wire format:
  Header (8 bytes):
    byte 0: endianness (1 = little-endian)
    byte 1: message type (0 = async, 1 = sync, 2 = response)
    byte 2: compressed flag
    byte 3: unused
    bytes 4-7: total message length (uint32, LE)

  Payload types:
    Atom (negative type byte): 1-byte type, then value bytes
    Vector (positive type byte): 1-byte type, 1-byte attrs, 4-byte length, data
    Symbol vector (type 11): null-terminated UTF-8 strings
    Char vector (type 10): raw bytes decoded as string
    General list (type 0): nested serialized objects
    Dict (type 99): keys object + values object
    Table (type 98): flip byte (0x01) + dict (col_names -> col_vectors)
"""

import getpass
import socket
import struct
import threading

from teide.io._base import StreamAdapter
from teide._vectors import vec_from_buffer, vec_from_syms, table_from_columns

# ---------------------------------------------------------------------------
# kdb+ type codes
# ---------------------------------------------------------------------------
# Atoms use negative codes; vectors use positive codes.
KB = 1    # boolean
KG = 4    # byte
KH = 5    # short
KI = 6    # int
KJ = 7    # long
KE = 8    # real (float32)
KF = 9    # float (float64)
KC = 10   # char
KS = 11   # symbol
KP = 12   # timestamp
KD = 14   # date

# Special compound types
XT = 98   # table (flip)
XD = 99   # dict

# ---------------------------------------------------------------------------
# Type mapping: kdb+ type code -> Teide type constant
# ---------------------------------------------------------------------------
from teide import TD_BOOL, TD_U8, TD_I16, TD_I32, TD_I64, TD_F64, TD_TIMESTAMP, TD_DATE, TD_SYM, TD_CHAR  # noqa: E402

KDB_TO_TEIDE = {
    KB:  TD_BOOL,
    KG:  TD_U8,
    KH:  TD_I16,
    KI:  TD_I32,
    KJ:  TD_I64,
    KE:  TD_F64,     # promote real -> f64
    KF:  TD_F64,
    KC:  TD_CHAR,
    KS:  TD_SYM,
    KP:  TD_TIMESTAMP,
    KD:  TD_DATE,
}

# Element sizes in bytes for kdb+ vector types
_KDB_ELEM_SIZES = {
    KB: 1, KG: 1, KH: 2, KI: 4, KJ: 8, KE: 4, KF: 8, KP: 8, KD: 4,
}

# Types that can be zero-copied directly (same binary layout between kdb+ and Teide)
_ZERO_COPY_TYPES = {KB, KG, KH, KI, KJ, KF, KP, KD}

# ---------------------------------------------------------------------------
# Struct formats for atom deserialization (by absolute kdb+ type code)
# ---------------------------------------------------------------------------
_ATOM_FMT = {
    KB: ('B', 1),    # boolean: 1 byte unsigned
    KG: ('B', 1),    # byte
    KH: ('h', 2),    # short
    KI: ('i', 4),    # int
    KJ: ('q', 8),    # long
    KE: ('f', 4),    # real (float32)
    KF: ('d', 8),    # float (float64)
    KC: ('c', 1),    # char (1 byte)
    KP: ('q', 8),    # timestamp (int64 nanos)
    KD: ('i', 4),    # date (int32 days since 2000.01.01)
}

# Struct formats for vector element deserialization
_VEC_ELEM_FMT = {
    KB: ('B', 1),
    KG: ('B', 1),
    KH: ('h', 2),
    KI: ('i', 4),
    KJ: ('q', 8),
    KE: ('f', 4),
    KF: ('d', 8),
    KC: ('c', 1),
    KP: ('q', 8),
    KD: ('i', 4),
}


# ---------------------------------------------------------------------------
# Deserialization
# ---------------------------------------------------------------------------

def deserialize(buf):
    """Deserialize a complete kdb+ IPC message.

    Args:
        buf: bytes-like or memoryview containing the full IPC message
             (8-byte header + payload).

    Returns:
        Python object: int, float, bool, str, list, or dict (for tables).
    """
    data = bytes(buf)

    # Skip 8-byte header
    _, obj = _read_object(data, 8)
    return obj


def _read_object(data, offset):
    """Read one kdb+ serialized object starting at offset.

    Returns:
        (new_offset, python_value)
    """
    type_byte = struct.unpack_from('<b', data, offset)[0]
    offset += 1

    if type_byte == XT:  # table
        return _read_table(data, offset)
    elif type_byte == XD:  # dict
        return _read_dict(data, offset)
    elif type_byte < 0:  # atom
        return _read_atom(data, offset, -type_byte)
    elif type_byte == 0:  # general list
        return _read_general_list(data, offset)
    elif type_byte > 0:  # typed vector
        return _read_vector(data, offset, type_byte)
    else:
        raise ValueError(f"Unknown kdb+ type byte: {type_byte}")


def _read_atom(data, offset, abs_type):
    """Read an atom value. abs_type is the positive type code."""
    if abs_type == KS:
        # Symbol atom: null-terminated UTF-8 string
        end = data.index(0, offset)
        return end + 1, data[offset:end].decode('utf-8')
    if abs_type == KC:
        # char atom: single byte -> string
        return offset + 1, chr(data[offset])
    if abs_type not in _ATOM_FMT:
        raise ValueError(f"Unsupported kdb+ atom type: -{abs_type}")
    fmt_char, size = _ATOM_FMT[abs_type]
    if abs_type == KB:
        val = struct.unpack_from('<B', data, offset)[0]
        return offset + 1, bool(val)
    val = struct.unpack_from(f'<{fmt_char}', data, offset)[0]
    return offset + size, val


def _read_vector(data, offset, vec_type):
    """Read a typed vector. vec_type is the positive type code."""
    # attrs (1 byte) + length (4 bytes)
    attrs = struct.unpack_from('<B', data, offset)[0]
    offset += 1
    n = struct.unpack_from('<I', data, offset)[0]
    offset += 4

    if vec_type == KS:
        # Symbol vector: n null-terminated strings
        return _read_symbol_vector(data, offset, n)
    elif vec_type == KC:
        # Char vector: n bytes -> decoded string
        raw = data[offset:offset + n]
        return offset + n, raw.decode('utf-8', errors='replace')
    else:
        # Numeric vector
        fmt_char, elem_size = _VEC_ELEM_FMT[vec_type]
        total_size = n * elem_size
        fmt = f'<{n}{fmt_char}'
        values = list(struct.unpack_from(fmt, data, offset))
        if vec_type == KB:
            values = [bool(v) for v in values]
        return offset + total_size, values


def _read_symbol_vector(data, offset, n):
    """Read n null-terminated symbol strings."""
    symbols = []
    for _ in range(n):
        end = data.index(0, offset)
        sym = data[offset:end].decode('utf-8')
        symbols.append(sym)
        offset = end + 1
    return offset, symbols


def _read_general_list(data, offset):
    """Read a general list (type 0): attrs, length, then n objects."""
    attrs = struct.unpack_from('<B', data, offset)[0]
    offset += 1
    n = struct.unpack_from('<I', data, offset)[0]
    offset += 4

    items = []
    for _ in range(n):
        offset, obj = _read_object(data, offset)
        items.append(obj)
    return offset, items


def _read_dict(data, offset):
    """Read a dict (type 99): keys object, values object."""
    offset, keys = _read_object(data, offset)
    offset, values = _read_object(data, offset)

    if isinstance(keys, list) and isinstance(values, list) and len(keys) == len(values):
        return offset, dict(zip(keys, values))
    return offset, {"keys": keys, "values": values}


def _read_table(data, offset):
    """Read a table (type 98): flip byte, then dict of col_names -> col_vectors."""
    # Skip flip byte (0x01)
    offset += 1
    offset, table_dict = _read_object(data, offset)
    return offset, table_dict


# ---------------------------------------------------------------------------
# Zero-copy deserialization to Teide vectors
# ---------------------------------------------------------------------------

def _read_symbol_vector_raw(data, offset):
    """Parse a symbol vector including its own header.

    Reads: type byte (11), attrs byte, 4-byte length, then n
    null-terminated strings.

    Returns:
        (new_offset, list_of_str)
    """
    t = struct.unpack_from('<b', data, offset)[0]
    if t != KS:
        raise ValueError(f"Expected symbol vector (type {KS}), got {t}")
    offset += 1  # type byte
    offset += 1  # attrs byte
    n = struct.unpack_from('<I', data, offset)[0]
    offset += 4
    symbols = []
    for _ in range(n):
        end = data.index(0, offset)
        symbols.append(data[offset:end].decode('utf-8'))
        offset = end + 1
    return offset, symbols


def _read_vector_to_teide(data, offset, lib):
    """Parse one column vector and build a td_t* vector.

    Dispatches to zero-copy, promote, or intern path based on kdb+ type.

    Returns:
        (new_offset, c_void_p)
    """
    vec_type = struct.unpack_from('<b', data, offset)[0]
    offset += 1  # type byte
    offset += 1  # attrs byte
    n = struct.unpack_from('<I', data, offset)[0]
    offset += 4

    if vec_type in _ZERO_COPY_TYPES:
        # Zero-copy path: raw bytes directly usable
        elem_size = _KDB_ELEM_SIZES[vec_type]
        nbytes = n * elem_size
        raw = data[offset:offset + nbytes]
        teide_type = KDB_TO_TEIDE[vec_type]
        ptr = vec_from_buffer(lib, raw, teide_type, n)
        return offset + nbytes, ptr

    elif vec_type == KE:
        # Promote path: float32 -> float64
        nbytes_in = n * 4
        raw_f32 = data[offset:offset + nbytes_in]
        # Unpack float32 values and re-pack as float64
        if n > 0:
            f32_vals = struct.unpack_from(f'<{n}f', raw_f32, 0)
            promoted = struct.pack(f'<{n}d', *f32_vals)
        else:
            promoted = b''
        ptr = vec_from_buffer(lib, promoted, TD_F64, n)
        return offset + nbytes_in, ptr

    elif vec_type == KS:
        # Intern path: symbol strings
        symbols = []
        sym_offset = offset
        for _ in range(n):
            end = data.index(0, sym_offset)
            symbols.append(data[sym_offset:end].decode('utf-8'))
            sym_offset = end + 1
        ptr = vec_from_syms(lib, symbols)
        return sym_offset, ptr

    else:
        raise ValueError(f"Unsupported kdb+ column type for Teide conversion: {vec_type}")


def _read_columns_to_teide(data, offset, lib):
    """Parse a general list of column vectors, dispatch each to _read_vector_to_teide.

    Expects to read: type byte (0), attrs byte, 4-byte count, then n column vectors.

    Returns:
        (new_offset, list_of_c_void_p)
    """
    t = struct.unpack_from('<b', data, offset)[0]
    if t != 0:
        raise ValueError(f"Expected general list (type 0), got {t}")
    offset += 1
    offset += 1  # attrs
    ncols = struct.unpack_from('<I', data, offset)[0]
    offset += 4

    col_ptrs = []
    for _ in range(ncols):
        offset, ptr = _read_vector_to_teide(data, offset, lib)
        col_ptrs.append(ptr)
    return offset, col_ptrs


def deserialize_to_teide(buf, lib):
    """Deserialize a kdb+ IPC message directly to Teide td_t* structures.

    For table payloads, parses the kdb+ wire format and builds td_t* column
    vectors via zero-copy (or promotion) paths, then assembles a td_t* table.
    For non-table payloads, falls back to the pure-Python deserialize().

    Args:
        buf: bytes-like or memoryview containing the full IPC message.
        lib: TeideLib instance (must not be None).

    Returns:
        For tables: integer pointer (c_void_p) to td_t* table.
        For non-tables: Python object from deserialize().
    """
    data = bytes(buf)

    # Check type byte at offset 8 (right after the 8-byte header)
    type_byte = struct.unpack_from('<b', data, 8)[0]

    if type_byte != XT:
        # Not a table -- fall back to pure-Python deserialization
        return deserialize(data)

    # Table structure: type=98, flip=0x01, type=99, sym_vec, col_list
    offset = 8
    offset += 1  # skip type byte (98)

    flip = data[offset]
    if flip != 0x01:
        raise ValueError(f"Expected flip byte 0x01, got {flip:#x}")
    offset += 1

    # Dict (type=99): validate and skip dict type byte
    dict_type = struct.unpack_from('<b', data, offset)[0]
    if dict_type != XD:
        raise ValueError(f"Expected dict type {XD}, got {dict_type}")
    offset += 1

    # Keys: symbol vector of column names
    offset, col_names = _read_symbol_vector_raw(data, offset)

    # Values: general list of column vectors
    offset, col_ptrs = _read_columns_to_teide(data, offset, lib)

    # Build the table
    return table_from_columns(lib, list(zip(col_names, col_ptrs)))


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def serialize(expr, msg_type=1):
    """Serialize a q expression string as a kdb+ IPC message.

    The expression is encoded as a char vector (type 10) in the payload.

    Args:
        expr: String containing the q expression.
        msg_type: 0 for async, 1 for sync, 2 for response.

    Returns:
        bytes: Complete IPC message (header + payload).
    """
    encoded = expr.encode('utf-8')
    n = len(encoded)

    # Char vector payload: type(1) + attrs(1) + length(4) + data(n)
    payload = struct.pack('<bBI', KC, 0, n) + encoded

    # Total message length = 8 (header) + len(payload)
    total_len = 8 + len(payload)

    # Header: endianness(1=LE), msg_type, compressed(0), unused(0), total_len
    header = struct.pack('<BBBBI', 1, msg_type, 0, 0, total_len)

    return header + payload


# ---------------------------------------------------------------------------
# KDBAdapter
# ---------------------------------------------------------------------------

class KDBAdapter(StreamAdapter):
    """Adapter for communicating with a kdb+/q process via IPC.

    Provides sync and async query methods plus pub-sub streaming.

    Args:
        lib: TeideLib instance (or None for pure-Python mode).
        host_port: String in "host:port" format.
    """

    def __init__(self, lib, host_port):
        super().__init__(lib)
        host, port_str = host_port.rsplit(':', 1)
        self._host = host
        self._port = int(port_str)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._sock.connect((self._host, self._port))
            self._handshake()
        except Exception:
            self._sock.close()
            raise
        self._sock_lock = threading.Lock()
        self._sub_thread = None
        self._sub_running = False

    def _handshake(self):
        """Perform kdb+ IPC handshake.

        Sends "username\\x03\\x00" and reads a single-byte response.
        """
        user = getpass.getuser()
        self._sock.sendall(f"{user}\x03\x00".encode('utf-8'))
        resp = self._sock.recv(1)
        if not resp:
            raise ConnectionError("kdb+ handshake failed: no response")

    def _recv_message(self):
        """Read a complete IPC message from the socket.

        Returns:
            bytes: Full message including header.
        """
        # Read 8-byte header
        header = self._recv_exact(8)
        total_len = struct.unpack_from('<I', header, 4)[0]
        remaining = total_len - 8
        if remaining > 0:
            body = self._recv_exact(remaining)
        else:
            body = b''
        return header + body

    def _recv_exact(self, n):
        """Read exactly n bytes from the socket."""
        chunks = []
        received = 0
        while received < n:
            chunk = self._sock.recv(n - received)
            if not chunk:
                raise ConnectionError("Connection closed while reading")
            chunks.append(chunk)
            received += len(chunk)
        return b''.join(chunks)

    def sync(self, expr):
        """Send a synchronous query and return the deserialized result.

        Args:
            expr: q expression string.

        Returns:
            Deserialized Python object, or td_t* pointer when lib is set
            and the response is a table.
        """
        msg = serialize(expr, msg_type=1)
        with self._sock_lock:
            self._sock.sendall(msg)
            response = self._recv_message()
        if self._lib is not None:
            return deserialize_to_teide(memoryview(response), self._lib)
        return deserialize(memoryview(response))

    def asyn(self, expr):
        """Send an asynchronous (fire-and-forget) query.

        Args:
            expr: q expression string.
        """
        msg = serialize(expr, msg_type=0)
        with self._sock_lock:
            self._sock.sendall(msg)

    def read(self, source, **opts):
        """Read data from a kdb+ source expression.

        When lib is set and the result is a table pointer (int), wraps it
        in a Table object. Otherwise returns the raw deserialized result.
        """
        result = self.sync(source)
        if self._lib is not None and isinstance(result, int):
            from teide.api import Table
            return Table(self._lib, result)
        return result

    def subscribe(self, callback, **opts):
        """Start a background thread that reads incoming async messages.

        Each received message is deserialized and passed to callback.

        Args:
            callback: Callable that receives one argument (the deserialized message).
        """
        if self._sub_thread is not None:
            return

        self._sub_running = True
        self._sub_thread = threading.Thread(
            target=self._sub_loop,
            args=(callback,),
            daemon=True,
        )
        self._sub_thread.start()

    def _sub_loop(self, callback):
        """Background loop reading async messages from kdb+."""
        while self._sub_running:
            try:
                with self._sock_lock:
                    msg = self._recv_message()
                if self._lib is not None:
                    result = deserialize_to_teide(memoryview(msg), self._lib)
                else:
                    result = deserialize(memoryview(msg))
                callback(result)
            except (ConnectionError, OSError):
                break

    def unsubscribe(self):
        """Stop the background subscription thread."""
        self._sub_running = False
        if self._sub_thread is not None:
            self._sub_thread.join(timeout=2.0)
            if self._sub_thread.is_alive():
                # Thread stuck in recv — shut down socket read side to unblock
                try:
                    self._sock.shutdown(socket.SHUT_RD)
                except OSError:
                    pass
                self._sub_thread.join(timeout=1.0)
            self._sub_thread = None

    def close(self):
        """Unsubscribe and close the TCP socket."""
        self.unsubscribe()
        try:
            self._sock.close()
        except OSError:
            pass

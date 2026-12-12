"""Minimal NTFS USN journal reader used by :mod:`zipmod_index`.

The reader deliberately fails closed.  A changed journal id, a cursor below
``LowestValidUsn``, an unsupported USN record version, or an indexed-root
directory rename/delete raises ``FullReindexRequired`` in the caller instead
of guessing.
"""

from __future__ import annotations

import ctypes
import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional


@dataclass(frozen=True)
class JournalCheckpoint:
    journal_id: int
    next_usn: int
    lowest_valid_usn: int
    volume_serial: str


@dataclass(frozen=True)
class UsnEvent:
    action: str  # UPSERT, DELETE, or REINDEX_REQUIRED
    path: Optional[str]
    file_reference: Optional[int] = None
    reason: int = 0


@dataclass(frozen=True)
class UsnBatch:
    journal_id: int
    next_usn: int
    lowest_valid_usn: int
    volume_serial: str
    events: tuple[UsnEvent, ...]


class UsnUnavailable(RuntimeError):
    pass


class WindowsUsnJournal:
    """Read NTFS USN V2 records with Win32 ``DeviceIoControl``.

    Parent directories are resolved by NTFS file id.  This avoids walking the
    archive tree during normal incremental updates.  Directory rename/delete
    records are reported as ``REINDEX_REQUIRED`` because descendants do not
    necessarily receive individual records.
    """

    FSCTL_QUERY_USN_JOURNAL = 0x000900F4
    FSCTL_READ_USN_JOURNAL = 0x000900BB
    FILE_ATTRIBUTE_DIRECTORY = 0x10
    USN_REASON_RENAME_OLD_NAME = 0x00001000
    USN_REASON_RENAME_NEW_NAME = 0x00002000
    USN_REASON_FILE_DELETE = 0x00000200
    USN_REASON_CLOSE = 0x80000000
    REASON_MASK = 0xFFFFFFFF
    _MISSING_FILE_ID_ERRORS = frozenset({2, 3, 87, 303, 1168})

    def __init__(self, buffer_size: int = 1024 * 1024) -> None:
        self.buffer_size = max(64 * 1024, int(buffer_size))

    @staticmethod
    def _volume_path(root: str | os.PathLike[str]) -> str:
        drive = Path(root).resolve().drive
        if not drive:
            raise UsnUnavailable(f"root has no Windows drive: {root}")
        return rf"\\.\{drive}"

    @staticmethod
    def _win_api():
        if os.name != "nt":
            raise UsnUnavailable("NTFS USN journal is available only on Windows")
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.CreateFileW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
        ]
        kernel32.DeviceIoControl.restype = ctypes.c_int
        kernel32.OpenFileById.restype = ctypes.c_void_p
        kernel32.GetFinalPathNameByHandleW.restype = ctypes.c_uint32
        return kernel32

    def _open_volume(self, root: str | os.PathLike[str]):
        kernel32 = self._win_api()
        handle = kernel32.CreateFileW(
            self._volume_path(root),
            0x80000000,  # GENERIC_READ
            0x00000001 | 0x00000002,
            None,
            3,  # OPEN_EXISTING
            0,
            None,
        )
        if handle in (None, ctypes.c_void_p(-1).value):
            raise UsnUnavailable(f"cannot open NTFS volume: winerror={ctypes.get_last_error()}")
        return kernel32, handle

    @staticmethod
    def _close(kernel32, handle) -> None:
        if handle not in (None, ctypes.c_void_p(-1).value):
            kernel32.CloseHandle(ctypes.c_void_p(handle))

    def _query(self, kernel32, handle) -> JournalCheckpoint:
        out = ctypes.create_string_buffer(56)
        returned = ctypes.c_uint32()
        ok = kernel32.DeviceIoControl(
            ctypes.c_void_p(handle),
            self.FSCTL_QUERY_USN_JOURNAL,
            None,
            0,
            out,
            len(out),
            ctypes.byref(returned),
            None,
        )
        if not ok or returned.value < 56:
            raise UsnUnavailable(f"cannot query USN journal: winerror={ctypes.get_last_error()}")
        journal_id, _first, next_usn, lowest, _max, _size, _delta = struct.unpack_from(
            "<QqqqqQQ", out.raw
        )
        serial = self._volume_serial(kernel32, handle)
        return JournalCheckpoint(journal_id, next_usn, lowest, serial)

    @staticmethod
    def _volume_serial(kernel32, handle) -> str:
        # A stable volume identity is also available from GetVolumeInformation;
        # the volume handle path itself is sufficient to obtain it without a walk.
        final = ctypes.create_unicode_buffer(32768)
        n = kernel32.GetFinalPathNameByHandleW(ctypes.c_void_p(handle), final, len(final), 0)
        return final.value if n else "unknown-volume"

    def checkpoint(self, root: str | os.PathLike[str]) -> JournalCheckpoint:
        kernel32, handle = self._open_volume(root)
        try:
            return self._query(kernel32, handle)
        finally:
            self._close(kernel32, handle)

    def _path_for_parent(self, kernel32, volume_handle, file_reference: int) -> Optional[str]:
        descriptor = ctypes.create_string_buffer(24)
        struct.pack_into("<IIQ", descriptor, 0, 24, 0, file_reference)
        child = kernel32.OpenFileById(
            ctypes.c_void_p(volume_handle),
            descriptor,
            0x00000080,  # FILE_READ_ATTRIBUTES
            0x00000001 | 0x00000002 | 0x00000004,
            None,
            0x02000000,  # FILE_FLAG_BACKUP_SEMANTICS
        )
        if child in (None, ctypes.c_void_p(-1).value):
            error = ctypes.get_last_error()
            if error in self._MISSING_FILE_ID_ERRORS:
                return None
            raise UsnUnavailable(
                f"cannot resolve USN parent file id {file_reference}: winerror={error}"
            )
        try:
            buf = ctypes.create_unicode_buffer(32768)
            n = kernel32.GetFinalPathNameByHandleW(ctypes.c_void_p(child), buf, len(buf), 0)
            if not n:
                error = ctypes.get_last_error()
                if error in self._MISSING_FILE_ID_ERRORS:
                    return None
                raise UsnUnavailable(
                    f"cannot resolve USN parent path for file id {file_reference}: winerror={error}"
                )
            if n >= len(buf):
                raise UsnUnavailable(
                    f"USN parent path exceeds the supported length for file id {file_reference}"
                )
            value = buf.value
            if value.startswith("\\\\?\\UNC\\"):
                return "\\\\" + value[8:]
            if value.startswith("\\\\?\\"):
                return value[4:]
            return value
        finally:
            self._close(kernel32, child)

    @classmethod
    def _scoped_v2_event(
        cls,
        root_path: str,
        parent: Optional[str],
        name: str,
        file_reference: int,
        reason: int,
        attributes: int,
    ) -> Optional[UsnEvent]:
        """Project one V2 record into the indexed root, if it belongs there.

        USN is volume-wide.  A deleted directory's parent file id may no longer
        be openable by the time the journal is consumed, so an unresolved
        parent is not evidence that the record belongs to every root on the
        volume.  Dropping that unscoped record remains safe for directory
        invalidation: a rename/delete that intersects ``root_path`` also emits
        a record for the highest affected directory entry, whose parent is the
        indexed root or a surviving ancestor inside it.  That resolvable
        boundary record returns ``REINDEX_REQUIRED`` below.  Journal gaps are
        handled separately by the journal-id and ``LowestValidUsn`` checks.
        """

        if parent is None:
            return None
        path = os.path.join(parent, name)
        root_norm = os.path.normcase(os.path.abspath(root_path))
        norm = os.path.normcase(os.path.abspath(path))
        try:
            in_root = os.path.commonpath((root_norm, norm)) == root_norm
        except ValueError:
            in_root = False
        if not in_root:
            return None
        if attributes & cls.FILE_ATTRIBUTE_DIRECTORY:
            unsafe = cls.USN_REASON_RENAME_OLD_NAME | cls.USN_REASON_RENAME_NEW_NAME | cls.USN_REASON_FILE_DELETE
            if reason & unsafe:
                return UsnEvent("REINDEX_REQUIRED", path, file_reference, reason)
            return None
        if Path(path).suffix.lower() not in (".zip", ".zipmod"):
            return None
        action = "DELETE" if reason & (cls.USN_REASON_FILE_DELETE | cls.USN_REASON_RENAME_OLD_NAME) else "UPSERT"
        return UsnEvent(action, path, file_reference, reason)

    @classmethod
    def _needs_parent_resolution(cls, name: str, reason: int, attributes: int) -> bool:
        if attributes & cls.FILE_ATTRIBUTE_DIRECTORY:
            unsafe = cls.USN_REASON_RENAME_OLD_NAME | cls.USN_REASON_RENAME_NEW_NAME | cls.USN_REASON_FILE_DELETE
            return bool(reason & unsafe)
        return name.lower().endswith((".zip", ".zipmod"))

    def read(
        self,
        root: str | os.PathLike[str],
        journal_id: int,
        start_usn: int,
    ) -> UsnBatch:
        kernel32, handle = self._open_volume(root)
        try:
            state = self._query(kernel32, handle)
            if state.journal_id != int(journal_id) or int(start_usn) < state.lowest_valid_usn:
                return UsnBatch(
                    state.journal_id,
                    state.next_usn,
                    state.lowest_valid_usn,
                    state.volume_serial,
                    (UsnEvent("REINDEX_REQUIRED", None),),
                )

            cursor = int(start_usn)
            events: list[UsnEvent] = []
            root_path = os.path.normcase(os.path.abspath(os.fspath(root)))
            while cursor < state.next_usn:
                request = struct.pack(
                    "<qIIQQQ", cursor, self.REASON_MASK, 0, 0, 0, state.journal_id
                )
                output = ctypes.create_string_buffer(self.buffer_size)
                returned = ctypes.c_uint32()
                ok = kernel32.DeviceIoControl(
                    ctypes.c_void_p(handle),
                    self.FSCTL_READ_USN_JOURNAL,
                    request,
                    len(request),
                    output,
                    len(output),
                    ctypes.byref(returned),
                    None,
                )
                if not ok:
                    raise UsnUnavailable(f"cannot read USN journal: winerror={ctypes.get_last_error()}")
                if returned.value < 8:
                    break
                next_cursor = struct.unpack_from("<q", output.raw, 0)[0]
                offset = 8
                while offset + 8 <= returned.value:
                    record_len, major, _minor = struct.unpack_from("<IHH", output.raw, offset)
                    if record_len < 60 or offset + record_len > returned.value:
                        raise UsnUnavailable("malformed USN record")
                    if major != 2:
                        events.append(UsnEvent("REINDEX_REQUIRED", None))
                        offset += record_len
                        continue
                    (
                        _length,
                        _major,
                        _minor,
                        frn,
                        parent_frn,
                        _usn,
                        _timestamp,
                        reason,
                        _source,
                        _security,
                        attributes,
                        name_len,
                        name_offset,
                    ) = struct.unpack_from("<IHHQQqqIIIIHH", output.raw, offset)
                    name_start = offset + name_offset
                    name = output.raw[name_start : name_start + name_len].decode("utf-16-le")
                    if not self._needs_parent_resolution(name, reason, attributes):
                        offset += record_len
                        continue
                    parent = self._path_for_parent(kernel32, handle, parent_frn)
                    event = self._scoped_v2_event(
                        root_path,
                        parent,
                        name,
                        frn,
                        reason,
                        attributes,
                    )
                    if event is not None:
                        events.append(event)
                    offset += record_len
                if next_cursor <= cursor:
                    break
                cursor = next_cursor
            final_state = self._query(kernel32, handle)
            return UsnBatch(
                final_state.journal_id,
                cursor,
                final_state.lowest_valid_usn,
                final_state.volume_serial,
                tuple(events),
            )
        finally:
            self._close(kernel32, handle)

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import os
import struct
from typing import BinaryIO
import zlib


EOCD_SIG = 0x06054B50
ZIP64_EOCD_SIG = 0x06064B50
ZIP64_LOCATOR_SIG = 0x07064B50
CD_FILE_HEADER_SIG = 0x02014B50
LOCAL_FILE_HEADER_SIG = 0x04034B50
MAX_EOCD_SEARCH = 22 + 65535

EOCD_STRUCT = struct.Struct("<IHHHHIIH")
ZIP64_LOCATOR_STRUCT = struct.Struct("<IIQI")
CD_FIXED_STRUCT = struct.Struct("<I6H3I5H2I")
LOCAL_FIXED_STRUCT = struct.Struct("<IHHHHHIIIHH")

ZIP64_EXTRA_ID = 0x0001
MAX_16 = 0xFFFF
MAX_32 = 0xFFFFFFFF


class ZipFormatError(RuntimeError):
    """Raised when the ZIP file format is invalid or unsupported."""


class UnsupportedEntryError(RuntimeError):
    """Raised when a ZIP entry cannot be handled with fast extraction."""


@dataclass(frozen=True)
class ZipEntry:
    name: str
    compression_method: int
    compressed_size: int
    uncompressed_size: int
    crc32: int
    local_header_offset: int
    flags: int

    @property
    def is_dir(self) -> bool:
        return self.name.endswith("/") or self.name.endswith("\\")

    @property
    def is_encrypted(self) -> bool:
        return bool(self.flags & 0x0001)

    @property
    def is_stored(self) -> bool:
        return self.compression_method == 0

    @property
    def quick_extractable(self) -> bool:
        return self.is_stored and not self.is_encrypted and not self.is_dir

    @property
    def supports_inflate(self) -> bool:
        return self.compression_method == 8 and not self.is_encrypted and not self.is_dir

    @property
    def extractable(self) -> bool:
        return self.quick_extractable or self.supports_inflate

    @property
    def extraction_mode(self) -> str:
        if self.quick_extractable:
            return "copy"
        if self.supports_inflate:
            return "inflate"
        return "unsupported"


def _find_eocd_offset(fp: BinaryIO) -> int:
    fp.seek(0, os.SEEK_END)
    file_size = fp.tell()
    if file_size < EOCD_STRUCT.size:
        raise ZipFormatError("File is too small to be a ZIP archive.")

    read_size = min(file_size, MAX_EOCD_SEARCH)
    fp.seek(file_size - read_size)
    data = fp.read(read_size)
    idx = data.rfind(b"PK\x05\x06")
    if idx < 0:
        raise ZipFormatError("EOCD record not found. Not a valid ZIP file.")
    return file_size - read_size + idx


def _read_zip64_eocd(fp: BinaryIO, eocd_offset: int) -> tuple[int, int, int]:
    locator_offset = eocd_offset - ZIP64_LOCATOR_STRUCT.size
    if locator_offset < 0:
        raise ZipFormatError("ZIP64 locator is missing.")

    fp.seek(locator_offset)
    raw = fp.read(ZIP64_LOCATOR_STRUCT.size)
    if len(raw) != ZIP64_LOCATOR_STRUCT.size:
        raise ZipFormatError("Failed to read ZIP64 locator.")

    sig, _disk_no, zip64_eocd_offset, _disks = ZIP64_LOCATOR_STRUCT.unpack(raw)
    if sig != ZIP64_LOCATOR_SIG:
        raise ZipFormatError("ZIP64 locator signature mismatch.")

    fp.seek(zip64_eocd_offset)
    header = fp.read(12)
    if len(header) != 12:
        raise ZipFormatError("Failed to read ZIP64 EOCD header.")
    sig64, size64 = struct.unpack("<IQ", header)
    if sig64 != ZIP64_EOCD_SIG:
        raise ZipFormatError("ZIP64 EOCD signature mismatch.")

    body = fp.read(size64)
    if len(body) != size64:
        raise ZipFormatError("Incomplete ZIP64 EOCD body.")
    if size64 < 44:
        raise ZipFormatError("Invalid ZIP64 EOCD size.")

    # version_made, version_needed, disk_no, cd_start_disk, entries_disk, entries_total, cd_size, cd_offset
    _vm, _vn, _dn, _cdsd, _ed, total_entries, cd_size, cd_offset = struct.unpack(
        "<HHIIQQQQ", body[:44]
    )
    return cd_offset, cd_size, total_entries


def _read_eocd(fp: BinaryIO, eocd_offset: int) -> tuple[int, int, int]:
    fp.seek(eocd_offset)
    raw = fp.read(EOCD_STRUCT.size)
    if len(raw) != EOCD_STRUCT.size:
        raise ZipFormatError("Failed to read EOCD.")

    sig, _disk_no, _disk_cd, _entries_disk, entries_total, cd_size, cd_offset, _comment_len = (
        EOCD_STRUCT.unpack(raw)
    )
    if sig != EOCD_SIG:
        raise ZipFormatError("EOCD signature mismatch.")

    if entries_total == MAX_16 or cd_size == MAX_32 or cd_offset == MAX_32:
        return _read_zip64_eocd(fp, eocd_offset)

    return cd_offset, cd_size, entries_total


def _decode_name(raw_name: bytes, flags: int) -> str:
    if flags & 0x800:
        return raw_name.decode("utf-8", errors="replace")

    cp437_name = raw_name.decode("cp437", errors="replace")
    if not any(b >= 0x80 for b in raw_name):
        return cp437_name

    try:
        gb_name = raw_name.decode("gb18030", errors="strict")
    except UnicodeDecodeError:
        return cp437_name

    mojibake_chars = set(
        "┌┐└┘├┤┬┴┼─│╔╗╚╝╠╣╦╩╬═║░▒▓█▄▌▐■·"
        "ßΓπΣσμτΦΘΩδ∞φε∩≡±≥≤⌠⌡÷≈°∙√ⁿ²"
    )

    def _cjk_count(text: str) -> int:
        return sum(
            1
            for ch in text
            if (
                "\u4e00" <= ch <= "\u9fff"
                or "\u3400" <= ch <= "\u4dbf"
                or "\u3000" <= ch <= "\u303f"
            )
        )

    cp_noise = sum(1 for ch in cp437_name if ch in mojibake_chars)
    gb_noise = sum(1 for ch in gb_name if ch in mojibake_chars)
    cp_cjk = _cjk_count(cp437_name)
    gb_cjk = _cjk_count(gb_name)

    if gb_cjk > cp_cjk and cp_noise >= gb_noise:
        return gb_name

    return cp437_name


def _parse_zip64_extra(
    extra: bytes,
    needs_uncompressed: bool,
    needs_compressed: bool,
    needs_local_offset: bool,
) -> tuple[int | None, int | None, int | None]:
    pos = 0
    found = None
    while pos + 4 <= len(extra):
        header_id, data_size = struct.unpack_from("<HH", extra, pos)
        pos += 4
        field = extra[pos : pos + data_size]
        pos += data_size
        if header_id == ZIP64_EXTRA_ID:
            found = field
            break

    if found is None:
        return None, None, None

    idx = 0
    uncompressed = None
    compressed = None
    local_offset = None

    if needs_uncompressed:
        if idx + 8 > len(found):
            raise ZipFormatError("ZIP64 extra field missing uncompressed size.")
        uncompressed = struct.unpack_from("<Q", found, idx)[0]
        idx += 8
    if needs_compressed:
        if idx + 8 > len(found):
            raise ZipFormatError("ZIP64 extra field missing compressed size.")
        compressed = struct.unpack_from("<Q", found, idx)[0]
        idx += 8
    if needs_local_offset:
        if idx + 8 > len(found):
            raise ZipFormatError("ZIP64 extra field missing local header offset.")
        local_offset = struct.unpack_from("<Q", found, idx)[0]

    return uncompressed, compressed, local_offset


def inspect_zip(zip_path: Path) -> list[ZipEntry]:
    with zip_path.open("rb") as fp:
        eocd_offset = _find_eocd_offset(fp)
        cd_offset, _cd_size, total_entries = _read_eocd(fp, eocd_offset)

        entries: list[ZipEntry] = []
        fp.seek(cd_offset)

        for _ in range(total_entries):
            raw = fp.read(CD_FIXED_STRUCT.size)
            if len(raw) != CD_FIXED_STRUCT.size:
                raise ZipFormatError("Unexpected EOF in central directory.")

            (
                sig,
                _vm,
                _vn,
                flags,
                method,
                _mtime,
                _mdate,
                crc32,
                compressed_32,
                uncompressed_32,
                name_len,
                extra_len,
                comment_len,
                _disk_start,
                _internal_attr,
                _external_attr,
                local_offset_32,
            ) = CD_FIXED_STRUCT.unpack(raw)

            if sig != CD_FILE_HEADER_SIG:
                raise ZipFormatError("Central directory signature mismatch.")

            raw_name = fp.read(name_len)
            extra = fp.read(extra_len)
            _comment = fp.read(comment_len)

            if len(raw_name) != name_len or len(extra) != extra_len:
                raise ZipFormatError("Incomplete central directory entry.")

            name = _decode_name(raw_name, flags)

            needs_uncompressed = uncompressed_32 == MAX_32
            needs_compressed = compressed_32 == MAX_32
            needs_local_offset = local_offset_32 == MAX_32

            uncompressed = uncompressed_32
            compressed = compressed_32
            local_offset = local_offset_32

            if needs_uncompressed or needs_compressed or needs_local_offset:
                z64_u, z64_c, z64_o = _parse_zip64_extra(
                    extra,
                    needs_uncompressed=needs_uncompressed,
                    needs_compressed=needs_compressed,
                    needs_local_offset=needs_local_offset,
                )
                if needs_uncompressed:
                    if z64_u is None:
                        raise ZipFormatError("Missing ZIP64 uncompressed size.")
                    uncompressed = z64_u
                if needs_compressed:
                    if z64_c is None:
                        raise ZipFormatError("Missing ZIP64 compressed size.")
                    compressed = z64_c
                if needs_local_offset:
                    if z64_o is None:
                        raise ZipFormatError("Missing ZIP64 local header offset.")
                    local_offset = z64_o

            entries.append(
                ZipEntry(
                    name=name,
                    compression_method=method,
                    compressed_size=compressed,
                    uncompressed_size=uncompressed,
                    crc32=crc32,
                    local_header_offset=local_offset,
                    flags=flags,
                )
            )

        return entries


def _safe_rel_path(name: str) -> Path:
    normalized = name.replace("\\", "/")
    p = PurePosixPath(normalized)
    if p.is_absolute():
        raise ZipFormatError(f"Unsafe absolute path in ZIP entry: {name}")

    parts: list[str] = []
    for part in p.parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise ZipFormatError(f"Unsafe parent traversal in ZIP entry: {name}")
        if ":" in part:
            raise ZipFormatError(f"Unsafe drive-like path in ZIP entry: {name}")
        parts.append(part)

    return Path(*parts)


def _entry_data_offset(fp: BinaryIO, entry: ZipEntry) -> int:
    fp.seek(entry.local_header_offset)
    raw = fp.read(LOCAL_FIXED_STRUCT.size)
    if len(raw) != LOCAL_FIXED_STRUCT.size:
        raise ZipFormatError("Failed to read local file header.")

    (
        sig,
        _ver_needed,
        _flags,
        _method,
        _mtime,
        _mdate,
        _crc32,
        _compressed,
        _uncompressed,
        name_len,
        extra_len,
    ) = LOCAL_FIXED_STRUCT.unpack(raw)

    if sig != LOCAL_FILE_HEADER_SIG:
        raise ZipFormatError(f"Invalid local file header for entry: {entry.name}")

    return entry.local_header_offset + LOCAL_FIXED_STRUCT.size + name_len + extra_len


def _copy_range(
    fp: BinaryIO,
    start: int,
    size: int,
    out_path: Path,
    *,
    overwrite: bool,
    chunk_size: int,
) -> tuple[int, int]:
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"Target file exists: {out_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)

    remaining = size
    total_written = 0
    crc = 0
    fp.seek(start)
    with out_path.open("wb") as out:
        while remaining:
            to_read = min(chunk_size, remaining)
            block = fp.read(to_read)
            if not block:
                raise ZipFormatError("Unexpected EOF while copying stored data.")
            out.write(block)
            remaining -= len(block)
            total_written += len(block)
            crc = zlib.crc32(block, crc)

    return crc & MAX_32, total_written


def _inflate_range(
    fp: BinaryIO,
    start: int,
    compressed_size: int,
    out_path: Path,
    *,
    overwrite: bool,
    chunk_size: int,
) -> tuple[int, int]:
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"Target file exists: {out_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)

    remaining = compressed_size
    total_written = 0
    crc = 0
    fp.seek(start)
    decompressor = zlib.decompressobj(-zlib.MAX_WBITS)

    try:
        with out_path.open("wb") as out:
            while remaining:
                to_read = min(chunk_size, remaining)
                block = fp.read(to_read)
                if not block:
                    raise ZipFormatError("Unexpected EOF while inflating DEFLATE data.")
                remaining -= len(block)
                data = decompressor.decompress(block)
                if data:
                    out.write(data)
                    total_written += len(data)
                    crc = zlib.crc32(data, crc)

            tail = decompressor.flush()
            if tail:
                out.write(tail)
                total_written += len(tail)
                crc = zlib.crc32(tail, crc)
    except zlib.error as exc:
        raise ZipFormatError(f"Failed to inflate DEFLATE entry: {exc}") from exc

    if not decompressor.eof:
        raise ZipFormatError("DEFLATE stream ended unexpectedly.")

    return crc & MAX_32, total_written


def _validate_entry_integrity(entry: ZipEntry, *, actual_crc32: int, actual_size: int) -> None:
    if actual_size != entry.uncompressed_size:
        raise ZipFormatError(
            f"Uncompressed size mismatch for {entry.name}: expected={entry.uncompressed_size}, actual={actual_size}"
        )
    if actual_crc32 != entry.crc32:
        raise ZipFormatError(
            f"CRC32 mismatch for {entry.name}: expected={entry.crc32:08x}, actual={actual_crc32:08x}"
        )


def extract_entries(
    zip_path: Path,
    output_dir: Path,
    *,
    overwrite: bool = False,
    largest_only: bool = False,
    chunk_size: int = 8 * 1024 * 1024,
) -> tuple[list[Path], list[ZipEntry]]:
    entries = inspect_zip(zip_path)
    candidates = [e for e in entries if e.extractable]
    if largest_only and candidates:
        candidates = [max(candidates, key=lambda x: x.uncompressed_size)]

    extracted: list[Path] = []
    skipped = [e for e in entries if e not in candidates and not e.is_dir]

    with zip_path.open("rb") as fp:
        for entry in candidates:
            rel = _safe_rel_path(entry.name)
            target = output_dir / rel
            data_offset = _entry_data_offset(fp, entry)
            if entry.quick_extractable:
                actual_crc32, actual_size = _copy_range(
                    fp,
                    data_offset,
                    entry.compressed_size,
                    target,
                    overwrite=overwrite,
                    chunk_size=chunk_size,
                )
            elif entry.supports_inflate:
                actual_crc32, actual_size = _inflate_range(
                    fp,
                    data_offset,
                    entry.compressed_size,
                    target,
                    overwrite=overwrite,
                    chunk_size=chunk_size,
                )
            else:
                raise UnsupportedEntryError(f"Unsupported compression method: {entry.compression_method}")
            _validate_entry_integrity(entry, actual_crc32=actual_crc32, actual_size=actual_size)
            extracted.append(target)

    return extracted, skipped


def unwrap_single_file(
    zip_path: Path,
    output_file: Path | None = None,
    *,
    overwrite: bool = False,
    chunk_size: int = 8 * 1024 * 1024,
) -> Path:
    entries = inspect_zip(zip_path)
    candidates = [e for e in entries if e.extractable]
    if len(candidates) != 1:
        raise UnsupportedEntryError(
            f"Expected exactly 1 extractable non-encrypted file, got {len(candidates)}."
        )

    entry = candidates[0]
    if output_file is None:
        output_file = zip_path.with_name(Path(_safe_rel_path(entry.name)).name)

    with zip_path.open("rb") as fp:
        data_offset = _entry_data_offset(fp, entry)
        if entry.quick_extractable:
            actual_crc32, actual_size = _copy_range(
                fp,
                data_offset,
                entry.compressed_size,
                output_file,
                overwrite=overwrite,
                chunk_size=chunk_size,
            )
        elif entry.supports_inflate:
            actual_crc32, actual_size = _inflate_range(
                fp,
                data_offset,
                entry.compressed_size,
                output_file,
                overwrite=overwrite,
                chunk_size=chunk_size,
            )
        else:
            raise UnsupportedEntryError(f"Unsupported compression method: {entry.compression_method}")
        _validate_entry_integrity(entry, actual_crc32=actual_crc32, actual_size=actual_size)

    return output_file


def extract_entries_fast(
    zip_path: Path,
    output_dir: Path,
    *,
    overwrite: bool = False,
    largest_only: bool = False,
    chunk_size: int = 8 * 1024 * 1024,
) -> tuple[list[Path], list[ZipEntry]]:
    # Backward-compatible alias.
    return extract_entries(
        zip_path,
        output_dir,
        overwrite=overwrite,
        largest_only=largest_only,
        chunk_size=chunk_size,
    )


def unwrap_single_stored_file(
    zip_path: Path,
    output_file: Path | None = None,
    *,
    overwrite: bool = False,
    chunk_size: int = 8 * 1024 * 1024,
) -> Path:
    # Backward-compatible alias.
    return unwrap_single_file(
        zip_path,
        output_file=output_file,
        overwrite=overwrite,
        chunk_size=chunk_size,
    )

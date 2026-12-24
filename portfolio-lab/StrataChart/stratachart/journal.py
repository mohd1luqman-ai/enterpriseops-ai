"""StrataChart v4.3 Layer 2: Append-only CRC32-framed event journal with crash recovery."""
from __future__ import annotations
import hashlib
import json
import os
import zlib
from pathlib import Path
from typing import Dict, Iterator, List, Tuple


class AppendOnlyJournal:
    """Line-framed NDJSON journal: <seq>|<crc32_hex>|<json_payload>\n.

    Provides crash-safe tail recovery (ignores truncated or CRC-invalid trailing records),
    deterministic SHA-256 replay digest, and explicit fsync durability mode.
    """

    def __init__(self, path: str | Path, fsync_mode: str = "BATCH"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fsync_mode = fsync_mode.upper()
        self.next_seq = 0
        self._fh = None
        if self.path.exists():
            stats = self.recover_index()
            self.next_seq = stats["last_seq"] + 1 if stats["valid_records"] > 0 else 0

    def open(self) -> None:
        if self._fh is None:
            # Separate a torn tail from the next frame without deleting evidence.
            if self.path.exists() and self.path.stat().st_size:
                with self.path.open("rb+") as f:
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":
                        f.seek(0, os.SEEK_END)
                        f.write(b"\n")
            self._fh = open(self.path, "a", encoding="utf-8", buffering=1)

    def close(self) -> None:
        if self._fh is not None:
            self._fh.flush()
            os.fsync(self._fh.fileno())
            self._fh.close()
            self._fh = None

    def append(self, record: Dict) -> int:
        self.open()
        payload = json.dumps(record, sort_keys=True, separators=(",", ":"))
        crc = zlib.crc32(payload.encode("utf-8")) & 0xFFFFFFFF
        seq = self.next_seq
        line = f"{seq}|{crc:08x}|{payload}\n"
        self._fh.write(line)
        if self.fsync_mode == "STRICT":
            self._fh.flush()
            os.fsync(self._fh.fileno())
        self.next_seq += 1
        return seq

    def iter_valid(self) -> Iterator[Tuple[int, Dict]]:
        if not self.path.exists():
            return
        with open(self.path, "r", encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                raw = raw.rstrip("\n")
                if not raw:
                    continue
                parts = raw.split("|", 2)
                if len(parts) != 3:
                    continue
                seq_s, crc_s, payload = parts
                try:
                    seq = int(seq_s)
                    expected_crc = int(crc_s, 16)
                except ValueError:
                    continue
                actual_crc = zlib.crc32(payload.encode("utf-8")) & 0xFFFFFFFF
                if actual_crc != expected_crc:
                    continue
                try:
                    obj = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                yield seq, obj

    def recover_index(self) -> Dict:
        valid = 0
        corrupt = 0
        last_seq = -1
        h = hashlib.sha256()
        if self.path.exists():
            with open(self.path, "r", encoding="utf-8", errors="replace") as fh:
                for raw in fh:
                    raw = raw.rstrip("\n")
                    if not raw:
                        continue
                    parts = raw.split("|", 2)
                    if len(parts) != 3:
                        corrupt += 1
                        continue
                    seq_s, crc_s, payload = parts
                    try:
                        seq = int(seq_s)
                        expected_crc = int(crc_s, 16)
                    except ValueError:
                        corrupt += 1
                        continue
                    if (zlib.crc32(payload.encode("utf-8")) & 0xFFFFFFFF) != expected_crc:
                        corrupt += 1
                        continue
                    try:
                        json.loads(payload)
                    except json.JSONDecodeError:
                        corrupt += 1
                        continue
                    valid += 1
                    last_seq = seq
                    h.update(payload.encode("utf-8"))
        return {"valid_records": valid, "corrupt_skipped": corrupt, "last_seq": last_seq, "replay_sha256": h.hexdigest()}

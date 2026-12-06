"""Records of analyses, reused while every file they entered is unchanged.

A record holds what one analysis showed and the size and modification time
of every file the preprocessor entered.  It is reused when its key matches
and each of those files kept its stamp.  The key covers the command, what
the unit is analyzed for, the tool with its code and its Clang, the whole
configuration and the environment variables Clang reads, so nothing a result
depends on can change behind a reused record.

Records are deflated JSON.  Nothing in a record is code: a damaged or foreign
record only counts as a miss.  An analysis is kept when it succeeded and no
entered file changed while it ran.
"""

from dataclasses import fields, is_dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import zlib

from .. import tool_version


# Environment variables Clang reads when it looks for a header.
INCLUDE_PATHS = (
    "CPATH",
    "CPLUS_INCLUDE_PATH",
    "C_INCLUDE_PATH",
    "OBJC_INCLUDE_PATH",
    "OBJCPLUS_INCLUDE_PATH",
)
# Profile directories that nobody used for this long are removed.
KEEP_DAYS = 30
# A file changed while its unit was parsed may have been read before or after
# the change.  Stamps taken afterwards would vouch for content the unit may
# not have seen, so a unit that entered such a file is kept by a later run.
_QUIET = 1.0
_HEADER = 4
_HEX = frozenset("0123456789abcdef")


def _spelling(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _plain(value):
    """Give `value` one spelling that does not depend on iteration order.

    A configuration holds sets, dictionaries with tuple keys and compiled
    patterns.  Each gets a spelling here, so equal values give equal digests
    in every process; a type without a spelling is reported, not guessed.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, re.Pattern):
        return ["pattern", value.pattern, value.flags]
    if isinstance(value, Path):
        return ["path", str(value)]
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: _plain(getattr(value, item.name)) for item in fields(value)}
    if isinstance(value, dict):
        return {_spelling(_plain(name)): _plain(item) for name, item in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted((_plain(item) for item in value), key=_spelling)
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    raise TypeError(f"{type(value).__name__} has no spelling for a digest")


def digest(value) -> str:
    """The fingerprint of `value`; equal values give equal digests in every process."""
    return hashlib.sha256(_spelling(_plain(value)).encode("utf-8")).hexdigest()


def _code() -> str:
    """The fingerprint of the source files of the tool.

    A record tells what this code collected.  A rebuilt tool may keep its
    version number, so the version alone cannot vouch for old records.  From
    a zip archive the sources are not files, and the fingerprint is empty.
    """
    package = Path(__file__).resolve().parent
    fingerprint = hashlib.sha256()
    try:
        sources = sorted(package.rglob("*.py"))
        for source in sources:
            fingerprint.update(source.relative_to(package).as_posix().encode("utf-8"))
            fingerprint.update(b"\0")
            fingerprint.update(source.read_bytes())
    except OSError:
        return ""
    return fingerprint.hexdigest() if sources else ""


def profile(config, request, analyzer) -> str:
    """What every record of a run depends on beyond the command itself.

    `request` says what every unit is analyzed for; the configuration is
    `config` on its own.
    """
    return digest(
        [
            tool_version(),
            _code(),
            analyzer.version,
            analyzer.resource_dir,
            analyzer.target,
            {name: os.environ.get(name) for name in INCLUDE_PATHS},
            config,
            request,
        ]
    )


def dumps(value) -> bytes:
    """`value` as deflated JSON: the form a result takes between processes."""
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=True)
    return zlib.compress(text.encode("utf-8"), 6)


def loads(data: bytes):
    return json.loads(zlib.decompress(data))


def pack(body: bytes, header: dict) -> bytes:
    """A record: its deflated `header` behind its length, then the body."""
    meta = zlib.compress(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    return len(meta).to_bytes(_HEADER, "big") + meta + body


def unpack(record: bytes) -> tuple[dict, bytes]:
    """The header and the body of a record; `ValueError` when it is not one."""
    size = int.from_bytes(record[:_HEADER], "big")
    if size > len(record) - _HEADER:
        raise ValueError("the record is shorter than its header says")
    header = json.loads(zlib.decompress(record[_HEADER : _HEADER + size]))
    if not isinstance(header, dict):
        raise ValueError("the record header is not an object")
    return header, record[_HEADER + size :]


def stamps(files, started: float) -> dict | None:
    """Size and modification time of `files`; None when one changed around `started`."""
    found = {}
    for name in files:
        try:
            stat = os.stat(name)
        except OSError:
            return None
        if stat.st_mtime >= started - _QUIET:
            return None
        found[name] = [stat.st_mtime_ns, stat.st_size]
    return found


def _is_profile(name: str) -> bool:
    return len(name) == 16 and set(name) <= _HEX


class Store:
    """The cache of a run: its records below a root, keyed by a shared profile."""

    def __init__(self, root, profile: str):
        self.root = Path(root)
        # Records of one profile sit in one directory, so a stale profile goes as a whole.
        self.directory = self.root / "check" / profile[:16]
        self.profile = profile
        self.usable = False

    def open(self) -> None:
        """Create the directory and remove profiles nobody used for KEEP_DAYS.

        A cache that cannot be opened only means that every analysis is parsed.
        """
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            return
        self.usable = True
        now = time.time()
        try:
            for directory in self.directory.parent.iterdir():
                if directory == self.directory or not _is_profile(directory.name):
                    continue
                if now - directory.stat().st_mtime > KEEP_DAYS * 86400:
                    shutil.rmtree(directory, ignore_errors=True)
        except OSError:
            pass

    def close(self) -> None:
        """Mark the profile as used today, so that it is not removed as stale."""
        if not self.usable:
            return
        try:
            os.utime(self.directory, None)
        except OSError:
            pass

    def key(self, kind: str, *parts) -> str:
        """The key of one record: the profile, its kind and what was analyzed."""
        return digest([self.profile, kind, *parts])

    def load(self, key: str) -> bytes | None:
        """The body stored under `key`, when every file it entered kept its stamp."""
        if not self.usable:
            return None
        try:
            header, body = unpack((self.directory / f"{key}.record").read_bytes())
            for name, stamp in header["files"].items():
                stat = os.stat(name)
                if [stat.st_mtime_ns, stat.st_size] != stamp:
                    return None
        except (OSError, ValueError, KeyError, TypeError, AttributeError, zlib.error):
            # Absent, damaged or unreadable: there is nothing to reuse.
            return None
        return body

    def store(self, key: str, body: bytes, files: dict) -> None:
        """Keep `body` with the stamps of `files`.

        A cache that cannot be written is only a cache.
        """
        if not self.usable:
            return
        temporary = None
        try:
            descriptor, temporary = tempfile.mkstemp(dir=self.directory, suffix=".tmp")
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(pack(body, {"files": files}))
            # A reader finds the old record or the new one, never part of either.
            os.replace(temporary, self.directory / f"{key}.record")
        except OSError:
            pass
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)

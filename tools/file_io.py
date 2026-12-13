"""Windows-safe text and generated output helpers for the offline CLI."""
from contextlib import contextmanager
import codecs
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def decode_text(raw: bytes) -> str:
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16")
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gb18030")


@contextmanager
def atomic_output(path: Path):
    """Publish completed output; keep the original if writing or replacing fails."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}-", suffix=path.suffix, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        yield temporary
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_text_atomic(path: Path, text: str) -> None:
    with atomic_output(path) as temporary:
        temporary.write_text(text, encoding="utf-8", newline="\n")


@contextmanager
def generated_file_lock(path: Path):
    """Serialize read/modify/write. OS releases the lock if its process exits."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lockfile = path.with_name(f".{path.name}.lock")
    with lockfile.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield

def keil_deadline(args: list[str]) -> int:
    """Mirror the supported Keil --timeout value; leave invalid input for argparse."""
    for index, item in enumerate(args):
        if item.startswith("--timeout="):
            value = item.split("=", 1)[1]
        elif item == "--timeout" and index + 1 < len(args):
            value = args[index + 1]
        else:
            continue
        try:
            requested = int(value)
        except ValueError:
            return 90
        return requested if 1 <= requested <= 600 else 90
    return 90

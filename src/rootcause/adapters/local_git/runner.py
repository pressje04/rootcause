"""Two private Git batch channels, sharing one acquisition budget."""

import hashlib
import os
import re
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from types import TracebackType
from typing import Self

from rootcause.application.repository import AvailabilityReason as A
from rootcause.application.repository import RepositoryFailureReason as F

from .registration import Budget, GitReadLimits, Stop

TEMP_ROOT = Path("/private/tmp" if sys.platform == "darwin" else "/tmp")


class Channel:
    def __init__(self, exe: Path, home: Path, store: Path, b: Budget, check: bool):
        self.b = b
        b.charge("processes")
        # Both channels remain open until the operation finishes.
        b.end = min(b.end, time.monotonic() + b.limits.process_seconds)
        self.end = b.end
        env = dict(
            PATH="/usr/bin:/bin",
            HOME=str(home),
            XDG_CONFIG_HOME=str(home),
            LC_ALL="C",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_OBJECT_DIRECTORY=str(store),
            GIT_NO_REPLACE_OBJECTS="1",
            GIT_OPTIONAL_LOCKS="0",
            GIT_TERMINAL_PROMPT="0",
            GIT_ALLOW_PROTOCOL="",
            GIT_NO_LAZY_FETCH="1",
            GIT_LITERAL_PATHSPECS="1",
        )
        args = [
            str(exe),
            "--no-pager",
            "--no-replace-objects",
            f"--git-dir={home}",
            "-c",
            f"core.hooksPath={home}/hooks",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "gc.auto=0",
            "-c",
            "maintenance.auto=false",
            "-c",
            "protocol.allow=never",
            "cat-file",
            "--batch-check" if check else "--batch",
        ]
        p = self.process = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            cwd=home,
            env=env,
            close_fds=True,
            start_new_session=True,
            bufsize=0,
        )
        assert p.stdin and p.stdout and p.stderr
        self.writer = p.stdin
        self.out = p.stdout.fileno()
        self.streams = {self.out: "stdout", p.stderr.fileno(): "stderr"}
        self.buf = bytearray()

    def remaining(self) -> float:
        left = self.end - time.monotonic()
        if left <= 0:
            raise Stop(F.TIMEOUT)
        return left

    def pump(self) -> None:
        if not self.streams:
            if self.process.wait(timeout=self.remaining()):
                raise Stop(F.IO_ERROR)
            raise Stop(F.INVALID_RESPONSE)
        with selectors.DefaultSelector() as selector:
            for fd in self.streams:
                selector.register(fd, selectors.EVENT_READ)
            ready = selector.select(self.remaining())
        for event, _ in ready:
            fd = event.fd
            key = self.streams[fd]
            n = getattr(self.b.limits, key) - self.b.used.get(key, 0)
            chunk = os.read(fd, min(65536, n + 1))
            if not chunk:
                del self.streams[fd]
            else:
                self.b.charge(key, len(chunk))
                if fd == self.out:
                    self.buf.extend(chunk)

    def request(self, oid: str) -> tuple[str, int]:
        if not re.fullmatch("[0-9a-f]{40}", oid) or not oid.strip("0"):
            raise Stop(F.INVALID_RESPONSE)
        self.b.charge("objects")
        if self.buf:
            raise Stop(F.INVALID_RESPONSE)
        with selectors.DefaultSelector() as selector:
            selector.register(self.writer, selectors.EVENT_WRITE)
            if not selector.select(self.remaining()):
                raise Stop(F.TIMEOUT)
        if self.writer.write(oid.encode() + b"\n") != 41:
            raise Stop(F.IO_ERROR)
        while b"\n" not in self.buf:
            if len(self.buf) > 100:
                raise Stop(F.INVALID_RESPONSE)
            self.pump()
        line, _, self.buf = self.buf.partition(b"\n")
        if line == oid.encode() + b" missing":
            raise Stop(A.MISSING)
        m = re.fullmatch(
            rb"([0-9a-f]{40}) (commit|tag|tree|blob) (0|[1-9][0-9]{0,18})", line
        )
        if not m or m[1] != oid.encode():
            raise Stop(F.INVALID_RESPONSE)
        return m[2].decode(), int(m[3])

    def finish(self) -> None:
        self.writer.close()
        while self.streams:
            self.pump()
        if self.process.wait(timeout=self.remaining()):
            raise Stop(F.IO_ERROR)
        if self.buf or self.b.used.get("stderr"):
            raise Stop(F.INVALID_RESPONSE)

    def _signal_group(self, sig: signal.Signals) -> bool:
        # start_new_session makes the child's PID its PGID. A reaped leader
        # can leave a group behind, but a live PID now belongs to someone else.
        p = self.process
        if p.pid <= 1 or p.pid == os.getpgrp():
            return False
        if p.returncode is not None:
            try:
                os.getpgid(p.pid)
            except ProcessLookupError:
                pass
            except PermissionError:
                return False
            else:
                return False
        try:
            os.killpg(p.pid, sig)
        except ProcessLookupError:
            return False
        except PermissionError:
            if p.returncode is None:
                p.send_signal(sig)
            else:
                return False
        return True

    def close(self, abort: bool) -> None:
        p = self.process
        if abort and self._signal_group(signal.SIGTERM):
            # Give descendants their grace period even if wait() would
            # immediately return. Keep an unreaped leader pinned until KILL.
            time.sleep(self.b.limits.grace)
            self._signal_group(signal.SIGKILL)
        for pipe in (p.stdin, p.stdout, p.stderr):
            if pipe:
                pipe.close()
        try:
            p.wait(timeout=self.b.limits.grace)
        except subprocess.TimeoutExpired:
            raise Stop(F.IO_ERROR) from None


class Session:
    def __init__(self, exe: Path, store: Path | None, b: Budget):
        self.exe, self.store, self.b = exe, store, b
        self.children: dict[bool, Channel] = {}
        self._checked: dict[str, tuple[str, int]] = {}

    def __enter__(self) -> Self:
        self.tmp = tempfile.TemporaryDirectory(dir=TEMP_ROOT)
        self.home = Path(self.tmp.name)
        try:
            for name in ("objects", "refs", "hooks"):
                (self.home / name).mkdir()
            (self.home / "HEAD").write_bytes(b"ref: refs/heads/unused\n")
        except BaseException:
            self.tmp.cleanup()
            raise
        return self

    def channel(self, check: bool) -> Channel:
        if check not in self.children:
            self.children[check] = Channel(
                self.exe, self.home, self.store or self.home / "objects", self.b, check
            )
        return self.children[check]

    def info(self, oid: str) -> tuple[str, int]:
        result = self.channel(True).request(oid)
        if self._checked.setdefault(oid, result) != result:
            raise Stop(F.INVALID_RESPONSE)
        return result

    def read(self, oid: str, expected: str, limit: int) -> bytes:
        c = self.channel(False)
        kind, size = c.request(oid)
        if kind != expected or self._checked.get(oid, (kind, size)) != (kind, size):
            raise Stop(F.INVALID_RESPONSE)
        if size > limit:
            raise Stop(F.RESOURCE_LIMIT)
        while len(c.buf) < size + 1:
            c.pump()
        if len(c.buf) != size + 1 or c.buf[-1] != 10:
            raise Stop(F.INVALID_RESPONSE)
        body = bytes(c.buf[:-1])
        c.buf.clear()
        try:
            digest = hashlib.sha1(f"{kind} {size}\0".encode())
        except ValueError:
            raise Stop(A.UNSUPPORTED) from None
        digest.update(body)
        if digest.hexdigest() != oid:
            raise Stop(F.INVALID_RESPONSE)
        return body

    def __exit__(
        self,
        typ: type[BaseException] | None,
        value: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        # Availability is a provisional observation until Git finishes.
        if value is not None and not (
            isinstance(value, Stop) and isinstance(value.reason, A)
        ):
            self._cleanup(True, value)
            return
        try:
            for child in self.children.values():
                child.finish()
        except BaseException as failure:
            self._cleanup(True, failure)
            if isinstance(failure, subprocess.TimeoutExpired):
                raise Stop(F.TIMEOUT) from None
            raise
        self._cleanup(False, None)
        self.b.check()

    def _cleanup(self, abort: bool, primary: BaseException | None) -> None:
        try:
            with ExitStack() as cleanup:
                cleanup.callback(self.tmp.cleanup)
                for child in self.children.values():
                    cleanup.callback(child.close, abort)
        except Exception:
            if primary is None:
                raise Stop(F.IO_ERROR) from None
            primary.add_note("Git session cleanup also failed.")


def verify(exe: Path) -> None:
    """Probe both exact command forms against an empty private store."""
    try:
        hashlib.sha1()
        with Session(exe, None, Budget(GitReadLimits())) as s:
            for check in (True, False):
                try:
                    s.channel(check).request("1" * 40)
                except Stop as exc:
                    if exc.reason != A.MISSING:
                        raise
                else:
                    raise Stop(F.INVALID_RESPONSE)
    except (Stop, OSError, ValueError, subprocess.TimeoutExpired):
        raise ValueError("unsupported Git installation") from None

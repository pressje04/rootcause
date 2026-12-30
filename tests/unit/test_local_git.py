import sys
from dataclasses import replace
from pathlib import Path

import pytest

from rootcause.adapters.local_git import (
    GitReadLimits,
    LocalGitRepositoryReader,
    LocalRepositoryRegistration,
)
from rootcause.domain.repository import CommitId, RepositoryId


@pytest.mark.parametrize("bad", [0, -1, True, float("nan"), float("inf"), 10**15])
def test_limits(bad):
    with pytest.raises(ValueError):
        replace(GitReadLimits(), seconds=bad)


def test_registration(tmp_path):
    commits = {CommitId("1" * 40)}
    reg = LocalRepositoryRegistration(RepositoryId("r"), tmp_path.resolve(), commits)
    commits.clear()
    assert len(reg.authorized_commits) == 1
    with pytest.raises(ValueError):
        replace(reg, root=Path("relative"))
    with pytest.raises(ValueError):
        replace(reg, authorized_commits=())
    with pytest.raises(ValueError):
        LocalGitRepositoryReader([reg], Path("/usr/bin/git"))


@pytest.mark.parametrize(
    "script,reason",
    [
        ("import time;time.sleep(10)", "timeout"),
        ("import os;os.write(2,b'x'*70000)", "resource_limit"),
        ("import os;os.write(1,b'x'*70000)", "resource_limit"),
        ("print('broken')", "invalid_response"),
        ("raise SystemExit(9)", "io_error"),
    ],
)
def test_process(tmp_path, script, reason):
    from rootcause.adapters.local_git.registration import Budget, Stop
    from rootcause.adapters.local_git.runner import Session

    helper = tmp_path / "fake"
    helper.write_text(f"#!{sys.executable}\n" + script + "\n")
    helper.chmod(0o700)
    b = Budget(GitReadLimits(stdout=1024, stderr=1024, process_seconds=1))
    with pytest.raises(Stop) as exc, Session(helper, tmp_path, b) as s:
        s.info("1" * 40)
    assert exc.value.reason.value == reason
    assert all(p.process.poll() is not None for p in s.children.values())


OID = b"1" * 40


@pytest.mark.parametrize(
    "kind,raw",
    [
        ("tree", b"040000 d\0" + b"x" * 20),
        ("tree", b"100644 a\0" + bytes(20)),
        ("tree", (b"100644 a\0" + b"x" * 20) * 2),
        ("tree", b"100644 a\0short"),
        ("tree", b"100644 a/b\0" + b"x" * 20),
        ("commit", b"tree " + OID + b"\nparent garbage\n\n"),
        ("commit", b"tree " + OID + b"\n"),
        ("tag", b"object " + OID + b"\ntype commit\n\n"),
        ("tag", b"object invalid\ntype commit\ntag v\n\n"),
    ],
)
def test_bad_object(kind, raw):
    from rootcause.adapters.local_git import objects
    from rootcause.adapters.local_git.registration import Budget, Stop

    with pytest.raises(Stop) as exc:
        getattr(objects, kind)(raw, Budget(GitReadLimits()))
    assert exc.value.reason.value == "invalid_response"


@pytest.mark.parametrize(
    "output",
    [
        b"1" * 40 + b" blob 3\nabc\n",
        b"2" * 40 + b" blob 0\n\n",
        b"1" * 40 + b" tree 0\n\n",
        b"1" * 40 + b" blob 99\nabc\n",
        b"1" * 40 + b" blob -1\n",
        b"1" * 40 + b" blob 0\n\nextra",
    ],
)
def test_frame(tmp_path, output):
    from rootcause.adapters.local_git.registration import Budget, Stop
    from rootcause.adapters.local_git.runner import Session

    helper = tmp_path / "fake"
    helper.write_text(
        f"#!{sys.executable}\nimport os\nos.read(0,41)\nos.write(1,{output!r})\n"
    )
    helper.chmod(0o700)
    with (
        pytest.raises(Stop) as exc,
        Session(helper, tmp_path, Budget(GitReadLimits())) as s,
    ):
        s.read("1" * 40, "blob", 100)
    assert exc.value.reason.value == "invalid_response"


@pytest.mark.parametrize("kind", ["commit", "tag"])
def test_bad_identity_header(kind):
    from rootcause.adapters.local_git import objects
    from rootcause.adapters.local_git.registration import Budget, Stop

    raw = (
        b"tree " + OID + b"\nauthor ?\ncommitter ?\n\n"
        if kind == "commit"
        else b"object " + OID + b"\ntype commit\ntag name\ntagger ?\n\n"
    )
    with pytest.raises(Stop):
        getattr(objects, kind)(raw, Budget(GitReadLimits()))


def test_kill_and_reap(tmp_path):
    import signal

    from rootcause.adapters.local_git.registration import Budget, Stop
    from rootcause.adapters.local_git.runner import Session

    helper = tmp_path / "stubborn"
    helper.write_text(
        f"#!{sys.executable}\nimport signal,time,os\nsignal.signal(signal.SIGTERM,signal.SIG_IGN)\nos.write(1,b'x'*500)\ntime.sleep(20)\n"
    )
    helper.chmod(0o700)
    with (
        pytest.raises(Stop) as exc,
        Session(helper, tmp_path, Budget(GitReadLimits(stdout=100))) as session,
    ):
        session.info("1" * 40)
    assert exc.value.reason.value == "resource_limit"
    assert session.children[True].process.returncode == -signal.SIGKILL
    assert not session.home.exists()


def test_inconsistent_batch_lengths(tmp_path):
    import hashlib

    from rootcause.adapters.local_git.registration import Budget, Stop
    from rootcause.adapters.local_git.runner import Session

    oid = hashlib.sha1(b"blob 1\0x").hexdigest()
    helper = tmp_path / "inconsistent"
    helper.write_text(
        f"#!{sys.executable}\nimport os,sys\noid=os.read(0,41).strip()\nos.write(1,oid+(b' blob 2\\n' if '--batch-check' in sys.argv else b' blob 1\\nx\\n'))\n"
    )
    helper.chmod(0o700)
    with (
        pytest.raises(Stop) as exc,
        Session(helper, tmp_path, Budget(GitReadLimits())) as session,
    ):
        assert session.info(oid) == ("blob", 2)
        session.read(oid, "blob", 10)
    assert exc.value.reason.value == "invalid_response"


@pytest.mark.parametrize(
    "tail,reason",
    [
        ("os.write(1,b'extra')", "invalid_response"),
        ("raise SystemExit(2)", "io_error"),
        ("import time;time.sleep(10)", "timeout"),
    ],
)
def test_complete_frame_requires_successful_exit(tmp_path, tail, reason):
    import hashlib

    from rootcause.adapters.local_git.registration import Budget, Stop
    from rootcause.adapters.local_git.runner import Session

    oid = hashlib.sha1(b"blob 1\0x").hexdigest()
    helper = tmp_path / "delayed"
    helper.write_text(
        f"#!{sys.executable}\nimport os\noid=os.read(0,41).strip()\nos.write(1,oid+b' blob 1\\nx\\n')\nos.read(0,1)\n"
        + tail
        + "\n"
    )
    helper.chmod(0o700)
    with (
        pytest.raises(Stop) as exc,
        Session(helper, tmp_path, Budget(GitReadLimits(process_seconds=1))) as session,
    ):
        assert session.read(oid, "blob", 10) == b"x"
    assert exc.value.reason.value == reason
    assert session.children[False].process.poll() is not None


def test_reaped_leader_does_not_abandon_descendant(tmp_path):
    """NFR-006/V-NFR-006. A live descendant holds a private lock, even as an orphan."""
    import fcntl
    import time

    from rootcause.adapters.local_git.registration import Budget, Stop
    from rootcause.adapters.local_git.runner import Session

    helper = tmp_path / "leader"
    lock = tmp_path / "alive"
    stop = tmp_path / "stop"
    helper.write_text(f"""#!{sys.executable}
import fcntl, os, signal, time
from pathlib import Path
oid=os.read(0,41).strip()
read,write=os.pipe()
if os.fork()==0:
    signal.signal(signal.SIGTERM,signal.SIG_IGN)
    for fd in (0,1,2,read):os.close(fd)
    handle=open({str(lock)!r},"w")
    fcntl.flock(handle,fcntl.LOCK_EX)
    os.write(write,b"1")
    os.close(write)
    end=time.monotonic()+8
    while time.monotonic()<end and not Path({str(stop)!r}).exists():time.sleep(.01)
    os._exit(0)
os.close(write)
assert os.read(read,1)==b"1"
os.write(1,oid+b" blob 1\\n")
os.read(0,1)
os._exit(9)
""")
    helper.chmod(0o700)

    def released():
        with lock.open() as file:
            end = time.monotonic() + 1
            while time.monotonic() < end:
                try:
                    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    time.sleep(0.01)
                else:
                    return True
            return False

    try:
        with (
            pytest.raises(Stop) as exc,
            Session(helper, tmp_path, Budget(GitReadLimits())) as session,
        ):
            assert session.info("1" * 40) == ("blob", 1)
        assert exc.value.reason.value == "io_error"
        assert session.children[True].process.returncode == 9
        assert released()
    finally:
        stop.touch()
        if lock.exists():
            assert released()


@pytest.mark.parametrize("interrupt", [False, True])
@pytest.mark.parametrize("cleanup_error", [False, True])
def test_primary_survives_cleanup(tmp_path, monkeypatch, interrupt, cleanup_error):
    from rootcause.adapters.local_git.registration import Budget, Stop
    from rootcause.adapters.local_git.runner import Session
    from rootcause.application.repository import RepositoryFailureReason as F

    b = Budget(GitReadLimits())
    primary = KeyboardInterrupt() if interrupt else Stop(F.INVALID_RESPONSE)
    with pytest.raises(type(primary)) as got, Session(tmp_path, tmp_path, b) as s:
        cleanup = s.tmp.cleanup

        def delayed():
            cleanup()
            b.end = 0
            if cleanup_error:
                raise OSError("synthetic cleanup")

        monkeypatch.setattr(s.tmp, "cleanup", delayed)
        raise primary
    assert got.value is primary
    assert not s.home.exists()


@pytest.mark.parametrize("finish_error", [False, True])
def test_cleanup_failure_without_body_error(tmp_path, finish_error):
    from types import SimpleNamespace

    from rootcause.adapters.local_git.registration import Budget, Stop
    from rootcause.adapters.local_git.runner import Session
    from rootcause.application.repository import RepositoryFailureReason as F

    def finish():
        if finish_error:
            raise Stop(F.INVALID_RESPONSE)

    def close(abort):
        raise OSError("synthetic cleanup")

    with (
        pytest.raises(Stop) as got,
        Session(tmp_path, tmp_path, Budget(GitReadLimits())) as s,
    ):
        s.children[True] = SimpleNamespace(finish=finish, close=close)
    assert got.value.reason == (F.INVALID_RESPONSE if finish_error else F.IO_ERROR)
    assert not s.home.exists()


@pytest.mark.parametrize("reused_before_term", [True, False])
def test_reused_group_is_not_signalled(monkeypatch, reused_before_term):
    import signal
    from types import SimpleNamespace

    from rootcause.adapters.local_git import runner
    from rootcause.adapters.local_git.registration import Budget

    channel = object.__new__(runner.Channel)
    channel.process = SimpleNamespace(
        pid=98765,
        returncode=1,
        stdin=None,
        stdout=None,
        stderr=None,
        wait=lambda timeout: 1,
    )
    channel.b = Budget(GitReadLimits())
    signals = []

    def lookup(pid):
        if not reused_before_term and not signals:
            raise ProcessLookupError
        return pid

    monkeypatch.setattr(runner.os, "getpgrp", lambda: 123)
    monkeypatch.setattr(runner.os, "getpgid", lookup)
    monkeypatch.setattr(
        runner.os, "killpg", lambda pid, sig: signals.append((pid, sig))
    )
    channel.close(True)
    assert signals == ([] if reused_before_term else [(98765, signal.SIGTERM)])

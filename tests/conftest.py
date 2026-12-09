import contextlib
import os
import signal
import subprocess
import sys

import pytest

ORACLE = f"{sys.executable} -m modama_formats"


@pytest.fixture(scope="session", autouse=True)
def _mime_database(mime_database):
    """Every test classifies with the MIME database of the installed collections (plugin fixture)."""
    return mime_database


@pytest.fixture
def env():
    """The environment for subprocesses."""
    return dict(os.environ)


def shell(command_line: str, env: dict):
    return subprocess.run(
        command_line,
        shell=True,
        executable="/bin/bash",
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
        env=env,
    )


def interrupted(script: str, *args: str) -> tuple[int, str]:
    """Run a Python script and, once it prints "ready", press Ctrl-C: SIGINT to its whole process group.

    Returns the exit status and stderr. The script gets Python's SIGINT
    handler first, so that SIGINT is not ignored as in a shell's background
    job; the processes it starts get the default.
    """
    handler = "import signal; signal.signal(signal.SIGINT, signal.default_int_handler)"
    process = subprocess.Popen(
        [sys.executable, "-c", f"{handler}\n{script}", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        assert process.stdout.readline() == "ready\n", process.stderr.read()
        os.killpg(process.pid, signal.SIGINT)
        _, stderr = process.communicate(timeout=60)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    return process.returncode, stderr


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "data"
    (root / "sub").mkdir(parents=True)
    for name in ("a.txt", "b.txt", "sub/c.txt"):
        (root / name).write_text(name)
    return root

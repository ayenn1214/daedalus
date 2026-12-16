"""Test session settings.

Qt / VTK objects still alive when the interpreter shuts down can crash it (segmentation fault, exit code 139) after
every test has passed — CI then reports a failure. Leave straight away once pytest is done, with pytest's own exit
status. Set DAEDALUS_TEST_HARD_EXIT=0 to shut down the normal way."""
import os
import sys

import tempfile

import pytest

# Keep the tests' recent files, window layout and preferences out of the real Qt settings (Linux / macOS read
# XDG_CONFIG_HOME; set before Qt starts). Recent-file cards from test runs used to fill the Home screen.
if "DAEDALUS_TEST_REAL_SETTINGS" not in os.environ:
    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="daedalus-test-config-")

_status = [0]


def pytest_sessionfinish(session, exitstatus):
    _status[0] = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    if os.environ.get("DAEDALUS_TEST_HARD_EXIT", "1") != "0":
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_status[0])

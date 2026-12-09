import os
import signal
import sys
from subprocess import PIPE
from subprocess import Popen
from unittest import mock

import pytest


TRACEME_SKIP = 77

TRACEME = '''
import ctypes, os, signal, sys
if ctypes.CDLL(None, use_errno=True).ptrace(0, 0, None, None) != 0:
    sys.exit({skip})
mode = sys.argv[1]
if mode == 'handled':
    seen = []
    signal.signal(signal.SIGUSR1, lambda s, f: seen.append(s))
    os.kill(os.getpid(), signal.SIGUSR1)
    sys.exit(0 if seen == [signal.SIGUSR1] else 1)
elif mode == 'fatal':
    os.kill(os.getpid(), signal.SIGUSR2)
elif mode == 'trap':
    signal.raise_signal(signal.SIGTRAP)
elif mode == 'exec':
    os.execv('/bin/sh', ('sh', '-c', 'exit 5'))
sys.exit(1)
'''.format(skip=TRACEME_SKIP)


def run_tracee(mode):
    proc = Popen(
        ('dumb-init', sys.executable, '-c', TRACEME, mode),
        stderr=PIPE,
    )
    _, stderr = proc.communicate()
    if proc.returncode == TRACEME_SKIP:
        pytest.skip('PTRACE_TRACEME is unavailable')
    return proc.returncode, stderr


@pytest.mark.xfail(strict=True, reason='dumb-init aborts on a ptrace stop')
@pytest.mark.parametrize(
    'mode,expected', [
        ('handled', 0),
        ('fatal', 128 + signal.SIGUSR2),
        ('trap', 128 + signal.SIGTRAP),
        ('exec', 5),
    ],
)
@pytest.mark.usefixtures('both_debug_modes', 'both_setsid_modes')
def test_releases_child_that_made_it_tracer(mode, expected):
    """A child that calls PTRACE_TRACEME makes dumb-init its tracer. dumb-init
    should detach it at its first stop, delivering the signal it stopped on,
    except for the SIGTRAP ptrace raises after execve.
    """
    returncode, _ = run_tracee(mode)
    assert returncode == expected


@pytest.mark.xfail(strict=True, reason='dumb-init aborts on a ptrace stop')
@pytest.mark.usefixtures('both_setsid_modes')
def test_debug_output_names_the_detach():
    with mock.patch.dict(os.environ, {'DUMB_INIT_DEBUG': '1'}):
        _, stderr = run_tracee('handled')
    assert b'Detaching tracee' in stderr

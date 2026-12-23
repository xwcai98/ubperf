"""Synchronous markers from a Linux child, independent of its standard streams."""

import os
import socket
import subprocess

from ubperf.model import phase_name

from .commands import CaptureError


def _receive(channel, child):
    while True:
        try:
            return channel.recv(257)
        except socket.timeout:
            # A grandchild may have inherited the descriptor.
            if child.poll() is not None:
                return b""


def _windows(session, channel, child):
    while True:
        packet = _receive(channel, child)
        if not packet:
            return
        if not packet.startswith(b"B") or not 2 <= len(packet) <= 256:
            raise CaptureError("expected ubperf_begin with a UTF-8 phase name")
        name = phase_name(packet[1:].decode("utf-8"))
        with session:
            channel.send(b"K")
            if _receive(channel, child) != b"E":
                raise CaptureError(f"missing ubperf_end or nested phase in {name!r}")
        session.trace["windows"][-1]["phase"] = name
        channel.send(b"K")


def run_phases(session, command):
    parent, remote = socket.socketpair(type=socket.SOCK_SEQPACKET)
    with parent, remote:
        fd = remote.fileno()
        env = dict(os.environ, UBPERF_PHASE_FD=str(fd))
        child = subprocess.Popen(command, pass_fds=(fd,), env=env)
        remote.close()
        parent.settimeout(0.5)
        try:
            _windows(session, parent, child)
            status = child.wait()
        except BaseException:
            parent.close()
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            raise
    if not session.trace["windows"]:
        raise CaptureError(f"no phases recorded (exit {status}). Check ubperf::Scope markers")
    session.trace["windows"][-1]["exit_code"] = status
    return status

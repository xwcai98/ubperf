import os
import re
import subprocess


class CaptureError(RuntimeError):
    """A requested observation could not be made reliably."""


class ReadFailure(CaptureError):
    """A driver read failed with a status observed during concurrent collection."""


class CommandError(CaptureError):
    """Expose tool status separately from the user-facing diagnostic."""

    def __init__(self, message, code, detail):
        super().__init__(message)
        self.code = code
        self.detail = detail


def run(args, timeout=12):
    # Never prompt from a worker or elevate the measured program.
    command = args[0]
    if args[0] == "ubctl" and os.geteuid() != 0:
        args = ["sudo", "-n", *args]
    try:
        proc = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CaptureError(f"{args[0]}: {error}") from error
    if proc.returncode or re.search(r"(?im)^\s*(error|failed)\b", proc.stdout):
        detail = (proc.stderr or proc.stdout).strip()[:250]
        hint = " Run sudo -v first or select --npu only." if args[0] == "sudo" else ""
        transient = (command, proc.returncode) in {("ubctl", 5), ("hccn_tool", 242)}
        message = f"{' '.join(args)}: {detail} (exit {proc.returncode}).{hint}"
        if transient:
            raise ReadFailure(message)
        raise CommandError(message, proc.returncode, detail)
    return proc.stdout


def number(text):
    return int(text, 16 if text.lower().startswith("0x") else 10)

"""Protect the shared register and the shared file of conversations on Windows.

After protection the administrators own the data folder and both files. Every other account may
read the two files and add lines to them. It can neither rewrite nor delete them, nor create
another file in the data folder, nor move the folder away.
"""

import subprocess
import sys
from pathlib import Path

from logic_agent_router.record import CONVERSATIONS, REGISTER, RecordError, data_dir

# Well-known identifiers of Windows accounts; they are the same in every language of Windows.
ADMINISTRATORS, SYSTEM, USERS = "S-1-5-32-544", "S-1-5-18", "S-1-5-32-545"


def protect(data: Path | None = None) -> str:
    """Set the rights and hand both files to the administrators; say whether they are protected.

    Without administrator rights the command starts itself again with them, and Windows asks the
    user to allow that.
    """
    if sys.platform != "win32":
        raise RecordError("the files can be protected only on Windows at this stage")
    data = data or data_dir()
    if _elevated():
        restrict(data)
        for path in (data / REGISTER, data / CONVERSATIONS, data):
            _icacls(path, "/setowner", f"*{ADMINISTRATORS}")
    else:
        again = f'-m logic_agent_router protect --data "{data}"'
        command = (
            "Start-Process -Verb RunAs -Wait -WindowStyle Hidden "
            f"-FilePath '{_quoted(sys.executable)}' -ArgumentList '{_quoted(again)}'"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", command], check=False)
    files = (data / REGISTER, data / CONVERSATIONS)
    protected = all(path.is_file() and _owner(path) == ADMINISTRATORS for path in files)
    state = "yes" if protected else "no"
    return f"REGISTER: {files[0]}\nCONVERSATIONS: {files[1]}\nPROTECTED: {state}"


def restrict(data: Path) -> None:
    """Set the rights of the data folder, the register and the file of conversations.

    The owner is not changed here; that needs administrator rights and is done by `protect`.
    """
    data.mkdir(parents=True, exist_ok=True)
    full = (f"*{ADMINISTRATORS}:(F)", f"*{SYSTEM}:(F)")
    # The two files: read and add data, nothing else.
    for path in (data / REGISTER, data / CONVERSATIONS):
        path.touch()
        _icacls(path, "/inheritance:r", "/grant:r", *full, f"*{USERS}:(R,AD)")
    # The data folder: read and pass through; no new files, no deleting, no renaming.
    inherited = [ace.replace(":", ":(OI)(CI)") for ace in full]
    _icacls(data, "/inheritance:r", "/grant:r", *inherited, f"*{USERS}:(RX)")


def _icacls(path: Path, *arguments: str) -> None:
    try:
        subprocess.run(["icacls", str(path), *arguments], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise RecordError(f"cannot set the rights of {path}") from error


def _owner(path: Path) -> str:
    """The identifier of the account that owns the file."""
    command = (
        f"(Get-Acl -LiteralPath '{_quoted(str(path))}')"
        ".GetOwner([System.Security.Principal.SecurityIdentifier]).Value"
    )
    done = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout.strip()


def _elevated() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def _quoted(text: str) -> str:
    """Text for the inside of a single-quoted PowerShell string."""
    return text.replace("'", "''")

"""A stand-in for ``ssh`` in the backup's tests (#48). It never leaves the machine.

Git runs it in place of ``ssh`` for an ``ssh://`` URL. It writes down how it
was called (the options, and the mode and text of the key file it was given)
to the log file named after ``--log``, then runs the git command git asked
for, on this machine, so the "remote" is a bare repo in a temporary folder.
"""

import json
import os
import stat
import sys

_TAKES_A_VALUE = {"-F", "-i", "-o", "-p", "-l", "-E", "-J"}


def main() -> None:
    args = sys.argv[1:]
    if args[:1] != ["--log"]:
        sys.exit("fake_ssh: --log FILE first")
    log_file, args = args[1], args[2:]
    if "-G" in args:
        sys.exit(1)  # not OpenSSH's config check: git then calls it plainly
    options: list[str] = []
    key_file = None
    rest: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if rest or not arg.startswith("-"):
            rest.append(arg)
        elif arg in _TAKES_A_VALUE:
            value = args[index + 1]
            if arg == "-i":
                key_file = value
            options.extend([arg, value])
            index += 1
        else:
            options.append(arg)
        index += 1
    host, command = rest[0], " ".join(rest[1:])
    seen: dict[str, object] = {"host": host, "command": command, "options": options}
    if key_file is not None:
        info = os.stat(key_file)
        folder = os.stat(os.path.dirname(key_file))
        with open(key_file, encoding="utf-8") as handle:
            seen["key"] = handle.read()
        seen["key_file"] = key_file
        seen["key_mode"] = stat.S_IMODE(info.st_mode)
        seen["key_folder_mode"] = stat.S_IMODE(folder.st_mode)
    with open(log_file, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(seen) + "\n")
    os.execvp("sh", ["sh", "-c", command])  # noqa: S606, S607 - the test's own git, locally


if __name__ == "__main__":
    main()

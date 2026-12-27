"""Add-only git for the daily backup (#48): fetch, commit on top, push. Never force.

The free GitHub plan has no branch protection, so nothing on GitHub stops a
force-push to the backup repo. The code is what stops it:

- Every git command goes through :func:`git`, which refuses any command not on
  a short list, and any force, delete, mirror or prune option or ``+`` refspec.
- A backup is always a new commit whose parent is the backup repo's newest
  commit, so the push only ever adds to the history. Git itself refuses a push
  that isn't a fast-forward unless it is forced, and nothing here can force.
- The local copy fetches with no ``+`` too, so if the backup repo's history
  was ever rewritten, the fetch is refused and the backup stops and says so,
  instead of building on the rewritten history.

The local copy is a bare repo kept by the hub: it has no working tree, so only
the exported files ever go into a commit. The SSH key comes from the secrets
file and is written to a private temporary file only for the length of a run.
GitHub's host keys are pinned in ``github_known_hosts``.
"""

import os
import shlex
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

GIT_COMMANDS = frozenset(
    {
        "init",
        "ls-remote",
        "fetch",
        "read-tree",
        "hash-object",
        "update-index",
        "write-tree",
        "commit-tree",
        "merge-base",
        "push",
        "update-ref",
        "rev-parse",
        # Read-only, for the restore test (#49): read a file of a fetched commit.
        "cat-file",
    }
)
"""The only git commands the backup and the restore test run."""

FORBIDDEN_OPTIONS = frozenset(
    {
        "-f",
        "--force",
        "--force-with-lease",
        "--force-if-includes",
        "--mirror",
        "--delete",
        "-d",
        "--prune",
        "--prune-tags",
        "--all",
        "--tags",
    }
)
"""Options that could overwrite, delete or prune history. Refused in every command."""

KNOWN_HOSTS = Path(__file__).with_name("github_known_hosts")
"""GitHub's SSH host keys, pinned, so the key is only ever offered to GitHub."""

BRANCH = "main"
TRACKING_REF = "refs/remotes/backup/main"
"""Where the local copy keeps the backup repo's newest commit."""
AUTHOR = ("Finjan hub", "finjan-hub@finjan.invalid")
GIT_TIMEOUT_S = 300


class GitError(Exception):
    """A git command failed. ``str(error)`` is safe to show: no secrets, no output beyond git's."""


class ForbiddenGitCommandError(Exception):
    """The code asked for a git command that could rewrite history. Always a bug."""


class HistoryChangedError(GitError):
    """The backup repo's history isn't the one the local copy knows: it was rewritten."""


class PushRejectedError(GitError):
    """The backup repo refused the push, for example because it moved on meanwhile."""


def check_git_args(args: Sequence[str]) -> None:
    """Refuse any git command that could force, delete, mirror or prune.

    Raises :class:`ForbiddenGitCommandError`. This is the one gate every git
    command the backup runs goes through.
    """
    if not args or args[0] not in GIT_COMMANDS:
        msg = f"The backup never runs git {args[0] if args else '(nothing)'}."
        raise ForbiddenGitCommandError(msg)
    for arg in args[1:]:
        option = arg.split("=", 1)[0]
        if option in FORBIDDEN_OPTIONS or option.startswith("--force"):
            msg = f"The backup never runs git {args[0]} with {option}."
            raise ForbiddenGitCommandError(msg)
        if args[0] in {"push", "fetch"} and (arg.startswith(("+", ":")) or arg.startswith("^")):
            msg = f"The backup never runs git {args[0]} with the refspec {arg}."
            raise ForbiddenGitCommandError(msg)


@dataclass(frozen=True)
class BackupRemote:
    """Where the backup goes, and how to reach it."""

    url: str
    key: str | None = None
    """The SSH private key, for an SSH URL. Never logged or shown."""
    ssh_program: Sequence[str] = ("ssh",)
    """The ``ssh`` to run. Tests swap in a fake one that never leaves the machine."""
    known_hosts: Path = KNOWN_HOSTS

    @property
    def uses_ssh(self) -> bool:
        """Whether the URL is reached over SSH, so it needs the key."""
        return self.url.startswith("ssh://") or (
            "://" not in self.url and ":" in self.url.split("/", 1)[0]
        )


class LocalCopy:
    """The hub's own bare copy of the backup repo, and every git command on it."""

    def __init__(self, path: Path, remote: BackupRemote) -> None:
        self._path = path
        self._remote = remote
        self._env: dict[str, str] = {}

    @property
    def path(self) -> Path:
        """Where the local copy lives."""
        return self._path

    @contextmanager
    def connected(self) -> Iterator["LocalCopy"]:
        """Make the copy if needed and set up the key for the length of the block.

        The key goes to a new file, mode 600, in a new folder, mode 700, and both
        are removed when the block ends, however it ends.
        """
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not (self._path / "HEAD").exists():
            self.git("init", "--bare", "--quiet", "--initial-branch", BRANCH, str(self._path))
        with tempfile.TemporaryDirectory(prefix="finjan-backup-") as folder:
            os.chmod(folder, 0o700)
            env = _base_env()
            if self._remote.uses_ssh and self._remote.key is not None:
                key_file = Path(folder) / "key"
                fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(self._remote.key.rstrip("\n") + "\n")
                env["GIT_SSH_COMMAND"] = _ssh_command(self._remote, key_file)
            self._env = env
            try:
                yield self
            finally:
                self._env = {}

    def git(
        self, *args: str, stdin: bytes | None = None, env: Mapping[str, str] | None = None
    ) -> str:
        """Run one checked git command in the local copy and return what it printed."""
        return self.git_bytes(*args, stdin=stdin, env=env).decode("utf-8", errors="replace").strip()

    def git_bytes(
        self, *args: str, stdin: bytes | None = None, env: Mapping[str, str] | None = None
    ) -> bytes:
        """Run one checked git command in the local copy and return its output as it is."""
        check_git_args(args)
        run_env = {**(self._env or _base_env()), **(env or {})}
        where = [] if args[0] == "init" else ["--git-dir", str(self._path)]
        try:
            done = subprocess.run(  # noqa: S603 - git with checked arguments, no shell
                ["git", *where, *args],  # noqa: S607 - found on PATH, as on the Pi
                input=stdin,
                capture_output=True,
                env=run_env,
                timeout=GIT_TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired:
            msg = f"git {args[0]} took longer than {GIT_TIMEOUT_S} seconds."
            raise GitError(msg) from None
        except FileNotFoundError:
            msg = "git isn't installed on this Pi. Run the installer again."
            raise GitError(msg) from None
        if done.returncode != 0:
            raise GitError(_failure(args[0], done.stderr))
        return done.stdout

    def remote_tip(self) -> str | None:
        """The backup repo's newest commit on its branch, or None when it has none yet."""
        out = self.git("ls-remote", "--heads", self._remote.url, f"refs/heads/{BRANCH}")
        for line in out.splitlines():
            sha, _, ref = line.partition("\t")
            if ref == f"refs/heads/{BRANCH}":
                return sha
        return None

    def fetch(self) -> None:
        """Bring the local copy up to the backup repo's branch, fast-forward only.

        Raises :class:`HistoryChangedError` when the branch was rewritten.
        """
        try:
            self.git(
                "fetch",
                # Not --quiet: git's word for a rewrite ("non-fast-forward") is needed below.
                "--no-tags",
                "--no-write-fetch-head",
                self._remote.url,
                f"refs/heads/{BRANCH}:{TRACKING_REF}",
            )
        except GitError as error:
            if "non-fast-forward" in str(error) or "rejected" in str(error):
                msg = (
                    "The backup repo's history is not the one this Pi pushed before: it "
                    "was rewritten. Nothing was pushed. Check 7kim/finjan-backup on GitHub."
                )
                raise HistoryChangedError(msg) from None
            raise

    def known_tip(self) -> str | None:
        """The newest commit of the backup repo the local copy knows, if any."""
        try:
            return self.git("rev-parse", "--verify", "--quiet", f"{TRACKING_REF}^{{commit}}")
        except GitError:
            return None

    def read_file(self, commit: str, name: str) -> bytes | None:
        """The file ``name`` in ``commit``, byte for byte, or None when the commit has none.

        Only reads: the restore test (#49) uses it on a fresh copy of the backup repo.
        """
        try:
            kind = self.git("cat-file", "-t", f"{commit}:{name}")
        except GitError:
            return None
        if kind != "blob":
            return None
        return self.git_bytes("cat-file", "blob", f"{commit}:{name}")

    def commit(self, files: Mapping[str, bytes], parent: str | None, message: str) -> str:
        """Make a commit of ``files`` on top of ``parent`` and return its id.

        The commit keeps everything the parent has and adds or replaces only
        ``files``. It is made with git's plumbing in a private index, so no
        working tree, and nothing but ``files``, is ever involved.
        """
        index = self._path / "finjan-backup.index"
        index.unlink(missing_ok=True)
        env = {"GIT_INDEX_FILE": str(index)}
        try:
            if parent is None:
                self.git("read-tree", "--empty", env=env)
            else:
                self.git("read-tree", parent, env=env)
            for name in sorted(files):
                blob = self.git("hash-object", "-w", "--stdin", stdin=files[name])
                self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}", env=env)
            tree = self.git("write-tree", env=env)
        finally:
            index.unlink(missing_ok=True)
        parents = [] if parent is None else ["-p", parent]
        name, email = AUTHOR
        who = {
            "GIT_AUTHOR_NAME": name,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": email,
        }
        return self.git("commit-tree", tree, *parents, "-m", message, env=who)

    def push(self, commit: str, parent: str | None) -> None:
        """Push ``commit`` to the backup repo's branch, as a fast-forward only.

        Before pushing, checks that ``commit`` builds on ``parent``. Then the
        push itself has no force and no ``+``, so git refuses it unless the
        branch is still at ``parent``. Raises :class:`PushRejectedError` then.
        """
        if parent is not None:
            # Exits 0 only when parent is an ancestor of commit.
            self.git("merge-base", "--is-ancestor", parent, commit)
        try:
            self.git(
                "push", "--quiet", "--porcelain", self._remote.url, f"{commit}:refs/heads/{BRANCH}"
            )
        except GitError as error:
            msg = (
                "The backup repo refused the push, so nothing was changed there. It may have "
                f"moved on while the backup ran; the next run tries again. ({error})"
            )
            raise PushRejectedError(msg) from None
        old = parent if parent is not None else "0" * 40
        self.git("update-ref", TRACKING_REF, commit, old)


def _base_env() -> dict[str, str]:
    """A clean environment for git: no prompts, no user or system config, no pager."""
    keep = {name: os.environ[name] for name in ("PATH", "HOME", "LANG") if name in os.environ}
    return {
        **keep,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ASKPASS": "/bin/false",
        "SSH_ASKPASS": "/bin/false",
    }


def _ssh_command(remote: BackupRemote, key_file: Path) -> str:
    """The ``ssh`` git runs: only this key, only GitHub's pinned host keys, never a prompt."""
    parts = [
        *remote.ssh_program,
        "-F",
        os.devnull,
        "-i",
        str(key_file),
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "IdentityAgent=none",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"UserKnownHostsFile={remote.known_hosts}",
        "-o",
        f"GlobalKnownHostsFile={os.devnull}",
        "-o",
        "ConnectTimeout=30",
    ]
    return shlex.join(parts)


def _failure(command: str, stderr: bytes) -> str:
    """Git's own last lines, trimmed: what went wrong, for the log and the screen."""
    lines = [line.strip() for line in stderr.decode("utf-8", errors="replace").splitlines()]
    said = " ".join(line for line in lines if line)[-400:]
    return f"git {command} failed: {said or 'no message'}"

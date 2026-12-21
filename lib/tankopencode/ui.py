"""Interactive prompts.

Uses whiptail (or dialog) for a proper terminal UI when available, and falls
back to plain line prompts so the tool also works over minimal systems and
non-TTY sessions.
"""

from __future__ import annotations

import getpass
import os
import shutil
import subprocess
import sys
from typing import Callable, List, Optional, Sequence, Tuple

BACKTITLE = "TankOpenCode - OpenCode proxy launcher"


class Cancelled(Exception):
    """The user cancelled a prompt."""


Validator = Callable[[str], Optional[str]]


class UI:
    def __init__(self, force_plain: bool = False):
        self.interactive = sys.stdin.isatty() and sys.stdout.isatty()
        self.backend = "plain"
        term = os.environ.get("TERM", "")
        if self.interactive and not force_plain and term not in ("", "dumb"):
            if shutil.which("whiptail"):
                self.backend = "whiptail"
            elif shutil.which("dialog"):
                self.backend = "dialog"

    # -- primitives --------------------------------------------------------

    def _capture(self, args: Sequence[str]) -> Tuple[int, str]:
        read_fd, write_fd = os.pipe()
        try:
            command = list(args)
            # Global options such as --output-fd must come before the box
            # option (--menu, --inputbox, ...), otherwise whiptail treats them
            # as stray positional arguments and prints its usage.
            proc = subprocess.run(
                [command[0], "--output-fd", str(write_fd)] + command[1:],
                stdin=sys.stdin,
                stdout=sys.stdout,
                stderr=sys.stderr,
                pass_fds=(write_fd,),
            )
        finally:
            os.close(write_fd)
        with os.fdopen(read_fd, "r", encoding="utf-8", errors="replace") as handle:
            output = handle.read()
        return proc.returncode, output

    def _simple(self, args: Sequence[str]) -> int:
        proc = subprocess.run(
            list(args),
            stdin=sys.stdin,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )
        return proc.returncode

    def _dialog_args(
        self, kind: str, text: str, height: int, width: int, extra=(), global_extra=()
    ):
        args = [
            self.backend,
            "--title",
            "TankOpenCode",
            "--backtitle",
            BACKTITLE,
        ]
        # Global options must precede the box option (--menu, --yesno, ...).
        args.extend(global_extra)
        args.extend(["--" + kind, text, str(height), str(width)])
        args.extend(extra)
        return args

    # -- public API --------------------------------------------------------

    def menu(
        self,
        title: str,
        prompt: str,
        options: Sequence[Tuple[str, str]],
        default: Optional[str] = None,
    ) -> str:
        if not options:
            raise ValueError("menu needs at least one option")
        if self.backend == "plain":
            print()
            print(title)
            print(prompt)
            for index, (tag, label) in enumerate(options, 1):
                marker = " (default)" if tag == default else ""
                print("  %d) %s - %s%s" % (index, tag, label, marker))
            while True:
                try:
                    answer = input("Choice [%s]: " % (default or options[0][0])).strip()
                except EOFError:
                    raise Cancelled()
                if not answer:
                    return default or options[0][0]
                if answer.isdigit() and 1 <= int(answer) <= len(options):
                    return options[int(answer) - 1][0]
                for tag, _label in options:
                    if answer.lower() == tag.lower():
                        return tag
                print("Please enter a number from 1 to %d." % len(options))

        height = min(24, max(12, len(options) + 8))
        width = min(78, max(60, len(prompt) + 8))
        # --menu expects: text height width list-height tag item ...
        extra: List[str] = [str(len(options))]
        global_extra: List[str] = []
        if default:
            global_extra.extend(["--default-item", default])
        for tag, label in options:
            extra.extend([tag, label])
        code, output = self._capture(
            self._dialog_args(
                "menu", prompt, height, width, extra, global_extra
            )
        )
        if code != 0 or not output.strip():
            raise Cancelled()
        return output.strip().splitlines()[0].strip()

    def input(
        self,
        title: str,
        prompt: str,
        default: str = "",
        validator: Optional[Validator] = None,
        password: bool = False,
    ) -> str:
        if self.backend == "plain":
            while True:
                try:
                    if password:
                        value = getpass.getpass("%s: " % prompt)
                    else:
                        suffix = " [%s]" % default if default else ""
                        value = input("%s%s: " % (prompt, suffix)).strip()
                        if not value and default:
                            value = default
                except EOFError:
                    raise Cancelled()
                if validator:
                    error = validator(value)
                    if error:
                        print("Error: %s" % error)
                        continue
                return value

        while True:
            kind = "passwordbox" if password else "inputbox"
            extra = [] if password else [default]
            code, output = self._capture(
                self._dialog_args(kind, prompt, 10, 68, extra)
            )
            if code != 0:
                raise Cancelled()
            if password:
                # Preserve leading/trailing spaces in passwords; only drop
                # the line terminator added by whiptail/dialog.
                value = output.rstrip("\r\n")
            else:
                value = output.strip()
            if validator:
                error = validator(value)
                if error:
                    self.message("Invalid value", error)
                    continue
            return value

    def yesno(self, title: str, prompt: str, default: bool = False) -> bool:
        if self.backend == "plain":
            suffix = "[Y/n]" if default else "[y/N]"
            while True:
                try:
                    answer = input("%s %s: " % (prompt, suffix)).strip().lower()
                except EOFError:
                    raise Cancelled()
                if not answer:
                    return default
                if answer in ("y", "yes"):
                    return True
                if answer in ("n", "no"):
                    return False
                print("Please answer yes or no.")

        global_extra = ["--defaultno"] if not default else []
        lines = prompt.splitlines() or [""]
        height = min(24, max(11, len(lines) + 7))
        width = min(100, max(68, max(len(line) for line in lines) + 6))
        code = self._simple(
            self._dialog_args("yesno", prompt, height, width, (), global_extra)
        )
        if code == 0:
            return True
        if code == 1:
            return False
        raise Cancelled()

    def message(self, title: str, text: str) -> None:
        if self.backend == "plain":
            print()
            print("== %s ==" % title)
            print(text)
            return
        self._simple(self._dialog_args("msgbox", text, 18, 76))

    def infobox(self, title: str, text: str) -> None:
        """Show a non-blocking message; the next dialog replaces it."""
        if self.backend == "plain":
            print(text, file=sys.stderr, flush=True)
            return
        self._simple(self._dialog_args("infobox", text, 9, 70))

    def error(self, title: str, text: str) -> None:
        if self.backend == "plain":
            print("Error: %s" % text, file=sys.stderr)
            return
        self._simple(self._dialog_args("msgbox", text, 18, 76))

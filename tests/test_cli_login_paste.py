"""Interactive paste handling for `codesentry login`.

Regression tests for a hang: pressing Enter after pasting a token appeared to do
nothing. Two causes, both reproduced here.

  1. Bracketed paste. zsh and most modern terminals wrap pasted text in
     ESC[200~ … ESC[201~. `getpass` reads the terminal in canonical mode, so
     those bytes arrive literally and the trailing marker can leave the read
     waiting for a newline that never comes.
  2. Terminal soft-wrapping of an ~830 character JWT, which injected whitespace
     into the middle of the value.

The tests drive a real pseudo-terminal so the raw-mode reader is exercised the
way a shell would exercise it, rather than through a mocked stdin.
"""

from __future__ import annotations

import os
import pty
import re
import subprocess
import sys
import textwrap
import time

import pytest

from codesentry.remote import looks_like_jwt, normalise_token

# Shape-accurate but meaningless: three base64url segments, no real signature.
FAKE_JWT = (
    "eyJhbGciOiJFUzI1NiIsInR5cCI6IkpXVCJ9"
    "." + "e" * 700 + "."
    "_ANrzWMQ2osx5WdtRV0bNwIClNjJZzisLMclaF5CwBc"
)

PASTE_START = "\x1b[200~"
PASTE_END = "\x1b[201~"


class TestNormaliseToken:
    def test_strips_bracketed_paste_markers(self) -> None:
        raw = f"{PASTE_START}{FAKE_JWT}{PASTE_END}"
        assert normalise_token(raw) == FAKE_JWT
        assert looks_like_jwt(normalise_token(raw))

    def test_strips_bare_bracket_markers(self) -> None:
        """Some terminals drop the ESC byte, leaving a literal [200~."""
        assert normalise_token(f"[200~{FAKE_JWT}[201~") == FAKE_JWT

    def test_strips_soft_wrap_whitespace(self) -> None:
        wrapped = "\n".join(textwrap.wrap(FAKE_JWT, 80))
        assert normalise_token(wrapped) == FAKE_JWT

    def test_strips_carriage_returns_and_control_bytes(self) -> None:
        assert normalise_token(f"\r{FAKE_JWT}\r\n") == FAKE_JWT
        assert normalise_token(f"{FAKE_JWT}\x00\x07") == FAKE_JWT

    def test_strips_quotes_and_bearer_prefix(self) -> None:
        assert normalise_token(f'"{FAKE_JWT}"') == FAKE_JWT
        assert normalise_token(f"Bearer {FAKE_JWT}") == FAKE_JWT
        assert normalise_token(f"bearer '{FAKE_JWT}'") == FAKE_JWT

    def test_rejects_non_tokens(self) -> None:
        for bad in ("", "not-a-token", "abc.def", "ghp_0123456789abcdef0123"):
            assert not looks_like_jwt(normalise_token(bad))


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX pty only")
class TestInteractivePrompt:
    """Drive the real prompt through a pty, as a terminal would."""

    def _run_login(self, keystrokes: str, timeout: float = 20.0) -> tuple[int, str]:
        """Feed `keystrokes` to `codesentry login` on a pty; return (rc, output)."""
        primary, secondary = pty.openpty()

        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "codesentry.cli",
                "login",
                # Unroutable address: verification must fail fast rather than
                # hang, which keeps this test about input handling only.
                "--api-url",
                "http://127.0.0.1:1",
            ],
            stdin=secondary,
            stdout=secondary,
            stderr=secondary,
            env={**os.environ, "PYTHONPATH": "src", "TERM": "xterm-256color"},
            close_fds=True,
        )
        os.close(secondary)

        # Wait for the prompt. Importing typer/rich/pydantic is not instant, and
        # input sent too early exercises the pre-prompt path rather than the
        # prompt itself.
        time.sleep(3.0)
        os.write(primary, keystrokes.encode())

        collected = b""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            try:
                os.set_blocking(primary, False)
                chunk = os.read(primary, 4096)
                if chunk:
                    collected += chunk
            except (BlockingIOError, OSError):
                pass
            time.sleep(0.1)

        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
            os.close(primary)
            pytest.fail(
                "login did not return after Enter — the paste hang has regressed.\n"
                f"output so far: {collected.decode(errors='replace')[:400]}"
            )

        try:
            os.set_blocking(primary, False)
            collected += os.read(primary, 65536)
        except (BlockingIOError, OSError):
            pass
        os.close(primary)

        return proc.returncode, collected.decode(errors="replace")

    def test_enter_after_bracketed_paste_proceeds(self) -> None:
        """The original bug: Enter appeared to do nothing after a paste."""
        rc, out = self._run_login(f"{PASTE_START}{FAKE_JWT}{PASTE_END}\r")

        # It must get past input handling and reach the network step.
        assert "Received" in out, f"paste was not registered. output: {out[:400]}"
        assert "Could not reach" in out or "reach" in out.lower(), (
            f"expected a connection failure after accepting the token, got: {out[:400]}"
        )
        assert rc != 0  # unroutable server, so a non-zero exit is correct

    def test_plain_paste_without_markers_proceeds(self) -> None:
        rc, out = self._run_login(f"{FAKE_JWT}\r")
        assert "Received" in out, f"output: {out[:400]}"
        assert rc != 0

    def test_token_is_not_echoed_to_the_terminal(self) -> None:
        """The credential must never reach the screen or scrollback."""
        _, out = self._run_login(f"{PASTE_START}{FAKE_JWT}{PASTE_END}\r")
        assert FAKE_JWT not in out
        # A long run of the padding character would also indicate an echo.
        assert "e" * 60 not in out

    def test_character_count_confirms_the_paste(self) -> None:
        _, out = self._run_login(f"{FAKE_JWT}\r")
        # Rich wraps to the terminal width and emits colour codes, so compare
        # against a normalised form rather than the raw stream.
        flat = re.sub(r"\x1b\[[0-9;]*m", "", out)
        flat = " ".join(flat.split())
        assert f"Received {len(FAKE_JWT)} characters" in flat, f"output: {flat[:400]}"

    def test_malformed_input_is_rejected_immediately(self) -> None:
        rc, out = self._run_login("not-a-token\r")
        assert "does not look like" in out, f"output: {out[:400]}"
        assert rc == 2

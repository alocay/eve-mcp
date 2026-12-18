import io
import json
from pathlib import Path

from eve_mcp.install.installer import run_install

UVX = "/u/bin/uvx"


class Env:
    def __init__(self, tmp_path, tools=("uvx",), tty=False, answer=""):
        self.home = tmp_path / "home"
        self.home.mkdir(exist_ok=True)
        self.tools = set(tools)
        self.ran: list[list[str]] = []
        self.out = io.StringIO()
        self.tty, self.answer = tty, answer

    def which(self, name):
        return {"uvx": UVX, "claude": "/u/bin/claude", "code": "/u/bin/code"}[name] if name in self.tools else None

    def runner(self, cmd):
        self.ran.append(cmd)
        return 0

    def __call__(self, *argv):
        return run_install(
            list(argv), platform="linux", env={}, home=self.home, which=self.which, runner=self.runner,
            quiet_runner=self.runner, is_tty=self.tty, ask=lambda prompt: self.answer, out=self.out,
        )

    def desktop(self, content=None):
        p = self.home / ".config" / "Claude" / "claude_desktop_config.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        if content is not None:
            p.write_text(content, encoding="utf-8")
        return p


ORIG = {"preferences": {"theme": "dark", "x": [1, 2]}, "mcpServers": {"other": {"command": "o"}}}


def test_adds_entry_keeps_other_keys_and_backs_up(tmp_path):
    e = Env(tmp_path)
    p = e.desktop(json.dumps(ORIG, indent=2))
    original = p.read_bytes()
    assert e("--client", "claude-desktop", "--yes") == 0
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["mcpServers"]["eve-online"] == {"command": UVX, "args": ["eve-online-mcp@latest", "serve"]}
    assert data["preferences"] == ORIG["preferences"] and data["mcpServers"]["other"] == {"command": "o"}
    assert Path(str(p) + ".bak").read_bytes() == original


def test_version_pin(tmp_path):
    e = Env(tmp_path)
    p = e.desktop("{}")
    assert e("--client", "claude-desktop", "--version", "1.2.3", "--yes") == 0
    assert json.loads(p.read_text(encoding="utf-8"))["mcpServers"]["eve-online"]["args"] == ["eve-online-mcp==1.2.3", "serve"]


def test_creates_config_when_client_folder_exists(tmp_path):
    e = Env(tmp_path)
    p = e.desktop()  # folder only, no file yet
    assert e("--client", "claude-desktop", "--yes") == 0
    assert json.loads(p.read_text(encoding="utf-8"))["mcpServers"]["eve-online"]["command"] == UVX
    assert not Path(str(p) + ".bak").exists()


def test_refuses_invalid_or_commented_json(tmp_path):
    e = Env(tmp_path)
    text = '{\n  // my servers\n  "mcpServers": {}\n}\n'
    p = e.desktop(text)
    assert e("--client", "claude-desktop", "--yes") == 1
    assert p.read_text(encoding="utf-8") == text
    out = e.out.getvalue()
    assert "not plain JSON" in out and '"eve-online"' in out and "eve-online-mcp@latest" in out


def test_existing_entry_replaced_only_with_confirmation(tmp_path):
    e = Env(tmp_path)
    p = e.desktop(json.dumps({"mcpServers": {"eve-online": {"command": "old"}}}))
    assert e("--client", "claude-desktop") == 0  # non-interactive, no --yes: plan only
    assert json.loads(p.read_text(encoding="utf-8"))["mcpServers"]["eve-online"] == {"command": "old"}
    assert "replace" in e.out.getvalue() and "--yes" in e.out.getvalue()
    assert e("--client", "claude-desktop", "--yes") == 0
    assert json.loads(p.read_text(encoding="utf-8"))["mcpServers"]["eve-online"]["command"] == UVX


def test_interactive_confirm(tmp_path):
    p = Env(tmp_path).desktop("{}")
    no = Env(tmp_path, tty=True, answer="n")
    assert no("--client", "claude-desktop") == 0 and "eve-online" not in p.read_text(encoding="utf-8")
    yes = Env(tmp_path, tty=True, answer="y")
    assert yes("--client", "claude-desktop") == 0 and "eve-online" in p.read_text(encoding="utf-8")


def test_uninstall_removes_only_eve(tmp_path):
    e = Env(tmp_path)
    p = e.desktop(json.dumps({"mcpServers": {"eve-online": {"command": "x"}, "other": {"command": "o"}}, "k": 1}))
    assert e("--uninstall", "--client", "claude-desktop", "--yes") == 0
    assert json.loads(p.read_text(encoding="utf-8")) == {"mcpServers": {"other": {"command": "o"}}, "k": 1}


def test_cli_clients_run_commands_only_with_yes(tmp_path):
    e = Env(tmp_path, tools=("uvx", "claude", "code"))
    assert e("--client", "claude-code") == 0 and e.ran == []
    assert "claude mcp add --scope user --transport stdio eve-online -- /u/bin/uvx eve-online-mcp@latest serve" in e.out.getvalue()
    assert e("--client", "claude-code", "--client", "vscode", "--yes") == 0
    # run by the resolved path: on Windows `code` is a .cmd shim that a bare name would not start
    assert [c[:3] for c in e.ran] == [
        ["/u/bin/claude", "mcp", "remove"], ["/u/bin/claude", "mcp", "add"], ["/u/bin/code", "--add-mcp", e.ran[2][2]],
    ]


def test_missing_uvx(tmp_path):
    e = Env(tmp_path, tools=())
    e.desktop("{}")
    assert e("--yes") == 1
    assert "uv" in e.out.getvalue() and "astral.sh/uv" in e.out.getvalue()


def test_list_changes_nothing(tmp_path):
    e = Env(tmp_path, tools=("uvx", "claude"))
    p = e.desktop("{}")
    assert e("--list") == 0
    out = e.out.getvalue()
    assert "Claude Desktop" in out and "Claude Code" in out and "Cursor" not in out
    assert p.read_text(encoding="utf-8") == "{}" and e.ran == []


def test_nothing_detected(tmp_path):
    e = Env(tmp_path)
    assert e() == 1
    assert "No supported MCP client found" in e.out.getvalue()


def test_cli_reinstall_replaces_entry_and_reports_failures(tmp_path):
    e = Env(tmp_path, tools=("uvx", "claude"))
    assert e("--client", "claude-code", "--version", "1.2.3", "--yes") == 0
    # remove any existing "eve" first (its failure is fine), then add the new entry
    assert e.ran[0] == ["/u/bin/claude", "mcp", "remove", "eve-online", "--scope", "user"]
    assert e.ran[1][:3] == ["/u/bin/claude", "mcp", "add"] and "eve-online-mcp==1.2.3" in e.ran[1]

    bad = Env(tmp_path, tools=("uvx", "claude"))
    bad.runner = lambda cmd: 1
    assert bad("--client", "claude-code", "--yes") == 1
    assert "failed" in bad.out.getvalue().lower() and "claude mcp add" in bad.out.getvalue()


def test_from_source_for_testing_unpublished_builds(tmp_path):
    e = Env(tmp_path, tools=("uvx", "claude"))
    p = e.desktop("{}")
    wheel = str(tmp_path / "eve_mcp-0.1.0-py3-none-any.whl")
    assert e("--from", wheel, "--yes") == 0
    assert json.loads(p.read_text(encoding="utf-8"))["mcpServers"]["eve-online"]["args"] == ["--from", wheel, "eve-online-mcp", "serve"]
    assert e.ran[-1][-5:] == ["/u/bin/uvx", "--from", wheel, "eve-online-mcp", "serve"]


def test_from_and_version_are_exclusive(tmp_path):
    e = Env(tmp_path)
    e.desktop("{}")
    assert e("--from", "x.whl", "--version", "1.0.0", "--yes") == 2


def test_cleanup_before_cli_add_runs_quietly(tmp_path):
    """`claude mcp remove` before an add prints an error on a fresh install; players must not see it."""
    e = Env(tmp_path, tools=("uvx", "claude"))
    quiet = []
    assert run_install(
        ["--client", "claude-code", "--yes"], platform="linux", env={}, home=e.home, which=e.which,
        runner=e.runner, quiet_runner=lambda cmd: quiet.append(cmd) or 1, is_tty=False, ask=lambda p: "", out=e.out,
    ) == 0
    assert quiet == [["/u/bin/claude", "mcp", "remove", "eve-online", "--scope", "user"]]
    assert [c[1:3] for c in e.ran] == [["mcp", "add"]]


def test_uses_clear_name_and_replaces_our_old_eve_entry(tmp_path):
    """The entry is named "eve-online": agents saw a bare "eve" as ambiguous (e.g. other products named Eve)."""
    e = Env(tmp_path)
    old_ours = {"command": "C:\\x\\python.exe", "args": ["-m", "eve_mcp", "serve"]}
    p = e.desktop(json.dumps({"mcpServers": {"eve": old_ours}}))
    assert e("--client", "claude-desktop", "--yes") == 0
    servers = json.loads(p.read_text(encoding="utf-8"))["mcpServers"]
    assert list(servers) == ["eve-online"] and servers["eve-online"]["args"] == ["eve-online-mcp@latest", "serve"]


def test_foreign_eve_entry_is_left_alone(tmp_path):
    e = Env(tmp_path)
    foreign = {"command": "npx", "args": ["eve-legal-ai"]}
    p = e.desktop(json.dumps({"mcpServers": {"eve": foreign}}))
    assert e("--client", "claude-desktop", "--yes") == 0
    servers = json.loads(p.read_text(encoding="utf-8"))["mcpServers"]
    assert servers["eve"] == foreign and "eve-online" in servers
    assert e("--uninstall", "--client", "claude-desktop", "--yes") == 0
    assert json.loads(p.read_text(encoding="utf-8"))["mcpServers"] == {"eve": foreign}


def test_closed_input_at_prompt_changes_nothing(tmp_path):
    # Windows reports NUL as a terminal, so the prompt can run with no input behind it.
    e = Env(tmp_path, tty=True)
    p = e.desktop("{}")

    def eof(prompt):
        raise EOFError

    rc = run_install(
        ["--client", "claude-desktop"], platform="linux", env={}, home=e.home, which=e.which, runner=e.runner,
        quiet_runner=e.runner, is_tty=True, ask=eof, out=e.out,
    )
    assert rc == 0 and p.read_text(encoding="utf-8") == "{}" and "Nothing changed." in e.out.getvalue()

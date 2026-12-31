"""
Shared fixtures for canvas_toolbox regression tests.
All tests run against CANVAS_SANDBOX_ID — never the production course.
Requires CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_SANDBOX_ID in .env or environment.
"""
import json
import os
import subprocess
import sys
import types
from pathlib import Path
from urllib.parse import urlparse

import pytest
from dotenv import dotenv_values

# ---------------------------------------------------------------------------
# Read the credentials WITHOUT writing them into os.environ (#696)
#
# The live sandbox tests must find a token kept only in ~/.canvas/config (#293):
# without it they SKIP, and a silent skip reads exactly like a pass. But load_env()
# writes into os.environ, which put the real token in every unit test's environment
# and every child process's (a printed variable exposed it on 2026-12-05). So the
# values go into this module's _env only, with load_env()'s precedence: a real
# environment variable, then the repo .env, then the global file. The live
# fixtures hand them over explicitly; _no_real_canvas strips them from the rest.
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import _env_loader  # noqa: E402

# Git tidies a repo in the background after a commit; its lock file came and went while a
# test compared a folder before and after (#1180). Off for every git a test starts.
if "GIT_CONFIG_COUNT" not in os.environ:
    os.environ.update(GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="maintenance.auto", GIT_CONFIG_VALUE_0="false",
                      GIT_CONFIG_KEY_1="gc.auto", GIT_CONFIG_VALUE_1="0")

_global, _ = _env_loader._global_values()
# EMPTY COUNTS AS ABSENT, matching load_env(): cb_init scaffolds a bare
# `CANVAS_API_TOKEN=` into every new repo, and letting that empty string win
# would shadow the global file and skip every live test on day one.
_env = {**_global,
        **{k: v for k, v in os.environ.items() if v},
        **{k: v for k, v in dotenv_values(".env").items() if v}}

CANVAS_API_TOKEN = _env.get("CANVAS_API_TOKEN", "")
CANVAS_BASE_URL = _env.get("CANVAS_BASE_URL", "").rstrip("/")
CANVAS_SANDBOX_ID = _env.get("CANVAS_SANDBOX_ID", "")

if not CANVAS_BASE_URL.startswith("http"):
    CANVAS_BASE_URL = "https://" + CANVAS_BASE_URL

# ---------------------------------------------------------------------------
# No real Canvas from a unit test (#578)
#
# #577: two tests read a stray local course folder and sent its dates to the real
# Canvas with the maintainer's token; nothing landed only because the toolkit's
# .env has no course id. A request to a Canvas address now fails the test, unless
# it uses the sandbox fixtures. Patched at the transport, so tests that stub
# requests.get/post are unaffected; pytest.fail is a BaseException, so a tool's
# `except Exception` can't swallow it.
# ---------------------------------------------------------------------------
_REPO = Path(__file__).resolve().parents[2]
_CANVAS_HOSTS = {h for h in (urlparse(CANVAS_BASE_URL).hostname,) if h}
_LIVE_FIXTURES = {"sandbox_env", "sandbox_pull", "canvas_headers"}


def _is_canvas(host: str | None) -> bool:
    host = (host or "").lower()
    return host in _CANVAS_HOSTS or host == "instructure.com" or host.endswith(".instructure.com")


@pytest.fixture(autouse=True)
def _no_real_canvas(request, monkeypatch, tmp_path_factory):
    """Live sandbox tests run from the sandbox folder; every other test that
    sends a request to Canvas fails with a plain message."""
    if _LIVE_FIXTURES & set(request.fixturenames):
        _skip_if_sandbox_unset()
        monkeypatch.chdir(request.getfixturevalue("sandbox_workdir"))
        return
    # #696: no real credentials in a unit test's environment (or its children's),
    # and load_env() inside a test can't reach the real token file.
    for key in _env_loader.GLOBAL_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(_env_loader, "GLOBAL_CONFIG",
                        tmp_path_factory.getbasetemp() / "no-canvas-config" / "config")
    # #723: and a tool a test starts as a child process can't reach it either.
    monkeypatch.setenv(_env_loader.TOKEN_FILE_OFF, "1")
    import requests.adapters
    real_send = requests.adapters.HTTPAdapter.send

    def send(self, req, *args, **kwargs):
        host = urlparse(req.url).hostname
        if _is_canvas(host):
            pytest.fail(f"this test tried to reach Canvas at {host} ({req.method} "
                        f"{urlparse(req.url).path}); stub the call, or use the sandbox "
                        f"fixtures (#578)", pytrace=False)
        return real_send(self, req, *args, **kwargs)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)


@pytest.fixture(autouse=True)
def _leaves_nothing_behind(monkeypatch):
    """What one test sets, the next must not see: settings (a course ID made a later test
    think the folder had a course), a tool imported a second time, and the lists the tools
    keep for a run. Waits between retries are skipped too; a test that checks them records
    its own."""
    env, modules = dict(os.environ), dict(sys.modules)
    retry = sys.modules.get("_canvas_retry")
    if retry:
        monkeypatch.setattr(retry, "time", types.SimpleNamespace(sleep=lambda s: None))
    yield
    for key in set(os.environ) - set(env):
        del os.environ[key]
    os.environ.update(env)
    for name, module in modules.items():
        if sys.modules.get(name) is not module and "lib/tools" in Path(getattr(module, "__file__", None) or "").as_posix():
            sys.modules[name] = module
    retry = sys.modules.get("_canvas_retry")
    if retry:
        retry.WRITES.update(dict.fromkeys(retry.WRITES, 0))
        retry._unanswered["in_a_row"] = 0
    sync = sys.modules.get("canvas_sync")
    if sync:
        sync._UNSURE.clear()
        sync._GET_REFUSED.clear()
        sync._ITEM.clear()


@pytest.fixture(autouse=True)
def _no_real_window(monkeypatch):
    """#1111: a test opened the real token popup on the maintainer's screen and waited for
    an answer. Starting one now fails the test; stub subprocess.run or the ask functions."""
    class Popen(subprocess.Popen):
        def __init__(self, args, *a, **k):
            text = args if isinstance(args, str) else " ".join(map(str, args))
            if any(w in text for w in ("display dialog", "Windows.Forms", "zenity", "kdialog")):
                pytest.fail("this test tried to open a real window (#1111); stub it", pytrace=False)
            super().__init__(args, *a, **k)
    monkeypatch.setattr(subprocess, "Popen", Popen)


MISSING = [k for k, v in {
    "CANVAS_API_TOKEN": CANVAS_API_TOKEN,
    "CANVAS_BASE_URL": CANVAS_BASE_URL,
    "CANVAS_SANDBOX_ID": CANVAS_SANDBOX_ID,
}.items() if not v]


def pytest_configure(config):
    """Poka-yoke: fail the session fast + loud when the tests run under an
    interpreter that lacks the repo's dependencies.

    The recurring foot-gun: `python -m pytest` uses the SYSTEM interpreter, which
    has none of canvas-toolbox's deps. The failure surfaces as a confusing
    `ModuleNotFoundError: markdownify` deep inside a `canvas_sync --pull`
    subprocess (three separate incidents), with no hint that the real fix is to
    run through uv. Catch it here, at session start, with the recovery hint.
    `markdownify` is the canary — a declared dependency unlikely to be installed
    system-wide, so its absence means "wrong environment."
    """
    # #571: a test run must never send a real update ping, even on a computer whose
    # instructor said yes. Subprocesses inherit this; the ping tests unset it.
    os.environ["CB_UPDATE_PINGS_OFF"] = "1"
    import importlib.util
    if importlib.util.find_spec("markdownify") is None:
        raise pytest.UsageError(
            f"canvas-toolbox test dependencies are not importable under this "
            f"interpreter:\n    {sys.executable}\n\n"
            f"You're almost certainly running bare `python -m pytest`. Run the "
            f"tests through uv so the project venv (with all deps) is used:\n\n"
            f"    uv run pytest\n\n"
            f"If the venv is stale, run `uv sync` first."
        )


def _skip_if_sandbox_unset():
    """Skip the calling test if Canvas sandbox env vars aren't set.

    Called per-fixture, NOT at module load (issue caught in v0.54.0 CI:
    a module-level `pytest.skip(allow_module_level=True)` killed the
    WHOLE test collection — including pure-logic unit tests that don't
    need Canvas at all — when running on remote CI without creds).
    Sprint tests reference the fixtures below; unit tests don't, so
    they're unaffected by this gate."""
    if MISSING:
        pytest.skip(
            f"Sandbox env vars not set: {', '.join(MISSING)} — sprint test skipped",
            allow_module_level=False,
        )


# ---------------------------------------------------------------------------
# Fixtures (gated on Canvas sandbox env vars)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def sandbox_env():
    """Environment dict with CANVAS_COURSE_ID pointed at the sandbox."""
    _skip_if_sandbox_unset()
    env = dict(_env)
    env["CANVAS_COURSE_ID"] = CANVAS_SANDBOX_ID
    return env


@pytest.fixture(scope="session")
def sandbox_workdir(tmp_path_factory):
    """Where the live sandbox tests run (#578): a temp folder with the toolkit's
    lib/ linked in, so their relative paths (lib/tools/…, course/, .canvas/) work
    without writing a course mirror into the toolkit checkout."""
    d = tmp_path_factory.mktemp("sandbox")
    (d / "lib").symlink_to(_REPO / "lib", target_is_directory=True)
    return d


# Local-only files a full --pull must never delete (#4, #6), planted by sandbox_pull.
PULL_KEEPS = {
    "course_ref/regression_sentinel.txt": "regression sentinel",
    "course/regression_sentinel.questions.json": json.dumps([{"question_name": "regression test"}]),
    "course/regression_sentinel.newquiz.json": json.dumps({"quiz_engine": "new_quiz", "settings": {}, "items": []}),
}


@pytest.fixture(scope="session")
def sandbox_pull(sandbox_env, sandbox_workdir):
    """Run a full --pull against the sandbox once per session, in the sandbox
    folder. Returns index.

    First it plants the local-only files a pull must keep (test_sprint2, #4/#6),
    so one pull checks them all instead of a 43 s pull per test. Their names
    don't start with `_`: the sweep keeps every `_*.json`, so a name like that
    would pass even with the protection gone."""
    for rel, text in PULL_KEEPS.items():
        p = sandbox_workdir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    result = subprocess.run(
        [sys.executable, "lib/tools/canvas_sync.py", "--pull", "--quiet"],
        env=sandbox_env,
        capture_output=True,
        text=True,
        cwd=sandbox_workdir,
    )
    assert result.returncode == 0, f"Sandbox pull failed:\n{result.stderr}"
    index = json.loads((sandbox_workdir / ".canvas/index.json").read_text())
    return index


@pytest.fixture(scope="session")
def canvas_headers():
    _skip_if_sandbox_unset()
    return {
        "Authorization": f"Bearer {CANVAS_API_TOKEN}",
        "Accept": "application/vnd.github+json",
    }


def canvas_get(path: str) -> dict:
    """GET from Canvas API. Returns parsed JSON."""
    import requests
    url = f"{CANVAS_BASE_URL}/api/v1{path}"
    r = requests.get(url, headers={
        "Authorization": f"Bearer {CANVAS_API_TOKEN}",
    })
    r.raise_for_status()
    return r.json()

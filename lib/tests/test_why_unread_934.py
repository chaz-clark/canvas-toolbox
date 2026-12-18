"""#934: a failed read says what went wrong. "no connection" only when there was
none; a page that isn't data (Canvas's HTML) says so, with where it came from."""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _canvas_retry as cr  # noqa: E402


def _resp(status=200, body=b"<html>Sign in</html>", url="https://canvas.example/api/v1/question_banks?context_id=5"):
    r = requests.Response()
    r.status_code, r._content, r.url = status, body, url
    r.headers["Content-Type"] = "text/html"
    return r


def test_a_page_that_isnt_data_says_so_and_where():
    try:
        cr.json_of(_resp())
    except requests.RequestException as e:
        why = cr.why_unread(e)
    assert why == "Canvas sent a page, not data for /api/v1/question_banks"
    assert "no connection" not in why


def test_json_still_reads():
    assert cr.json_of(_resp(body=b'[{"id": 1}]')) == [{"id": 1}]


def test_each_failure_has_its_own_words():
    r = _resp(status=403)
    assert cr.why_unread(requests.HTTPError(response=r)) == "HTTP 403 for /api/v1/question_banks"
    assert cr.why_unread(requests.exceptions.ConnectionError()) == "no connection"
    assert cr.why_unread(requests.exceptions.ReadTimeout()) == "Canvas took too long to answer"
    assert cr.why_unread(requests.exceptions.TooManyRedirects()) == "an unexpected TooManyRedirects"
    try:
        requests.Request("GET", "/api/v1/question_banks/14/questions?page=2").prepare()
    except requests.RequestException as e:
        assert cr.why_unread(e) == ("an address the tool couldn't use "
                                    "(/api/v1/question_banks/14/questions)")


def test_a_bank_list_that_isnt_data_isnt_called_no_connection(monkeypatch, capsys):
    import question_bank_find as qbf
    monkeypatch.setattr(qbf, "_env_canvas", lambda: ("tok", "5", "https://canvas.example"))
    monkeypatch.setattr(qbf, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(qbf, "_read", lambda url, headers, params=None: _resp(url=url))
    monkeypatch.setattr(sys, "argv", ["question_bank_find.py", "--find", "x"])
    assert qbf.main() == 2
    err = capsys.readouterr().err
    assert "Canvas sent a page, not data for /api/v1/question_banks" in err
    assert "no connection" not in err and "Try again in a minute" not in err
    assert "reported as a toolkit bug" in err


def test_only_a_dropped_connection_says_try_again():
    assert cr.next_step(requests.exceptions.ConnectionError()) == "Try again in a minute."
    assert cr.next_step(requests.exceptions.ReadTimeout()) == "Try again in a minute."
    assert "toolkit bug" in cr.next_step(requests.HTTPError(response=_resp(status=404)))


def test_a_bank_list_with_a_bare_path_next_link_reads_every_page(monkeypatch):
    # Canvas's question-bank lists give rel="next" as a path, not a full address (L60).
    import question_bank_find as qbf
    seen = []

    def read(url, headers, params=None):
        seen.append(url)
        r = requests.Response()
        r.status_code, r.url = 200, url
        if "page=2" in url:
            r._content = b'[{"id": 2}]'
        else:
            r._content = b'[{"id": 1}]'
            r.headers["Link"] = '</api/v1/question_banks/14/questions?page=2&per_page=100>; rel="next"'
        return r
    monkeypatch.setattr(qbf, "_read", read)
    got = qbf._get_all("https://canvas.example/api/v1/question_banks/14/questions", {})
    assert got == [{"id": 1}, {"id": 2}]
    assert seen[1] == "https://canvas.example/api/v1/question_banks/14/questions?page=2&per_page=100"

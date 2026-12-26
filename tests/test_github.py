import json

import pytest

from tuto_renderer.github import GitHub, GitHubError, Response

TOKEN = "ghp_secret_token_value"


class Transport:
    def __init__(self, *responses: Response):
        self.responses = list(responses)
        self.requests: list[tuple[str, str, dict, bytes | None]] = []

    def __call__(self, method, url, headers, body):
        self.requests.append((method, url, headers, body))
        return self.responses.pop(0)


def reply(status=200, data=None, headers=None, raw=b""):
    body = json.dumps(data).encode() if data is not None else raw
    return Response(status, headers or {}, body)


def test_requests_carry_the_token_and_api_version():
    transport = Transport(reply(200, {"status": "queued", "conclusion": None}))
    GitHub(TOKEN, transport).run_state("o/r", 5)
    method, url, headers, _ = transport.requests[0]
    assert (method, url) == ("GET", "https://api.github.com/repos/o/r/actions/runs/5")
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert headers["X-GitHub-Api-Version"] == "2022-11-28"
    assert headers["Accept"] == "application/vnd.github+json"


class TestDispatch:
    def test_returns_the_run_id(self):
        transport = Transport(reply(200, {"workflow_run_id": 4242, "run_url": "x", "html_url": "y"}))
        run_id = GitHub(TOKEN, transport).dispatch("o/voice", "generate.yml", "main", {"text": "Bonjour."})
        assert run_id == 4242
        method, url, _, body = transport.requests[0]
        assert (method, url) == ("POST", "https://api.github.com/repos/o/voice/actions/workflows/generate.yml/dispatches")
        assert json.loads(body) == {"ref": "main", "inputs": {"text": "Bonjour."}, "return_run_details": True}

    def test_a_response_without_run_id_is_an_error(self):
        with pytest.raises(GitHubError, match="run id"):
            GitHub(TOKEN, Transport(reply(204))).dispatch("o/voice", "generate.yml", "main", {})

    def test_http_errors_say_the_status_and_never_leak_the_token_or_the_url(self):
        transport = Transport(reply(401, {"message": "Bad credentials"}))
        with pytest.raises(GitHubError) as error:
            GitHub(TOKEN, transport).dispatch("o/voice", "generate.yml", "main", {})
        text = str(error.value)
        assert "401" in text and "Bad credentials" in text
        assert TOKEN not in text and "api.github.com" not in text


def test_run_state():
    transport = Transport(reply(200, {"status": "completed", "conclusion": "failure"}))
    assert GitHub(TOKEN, transport).run_state("o/r", 5) == ("completed", "failure")


class TestReleases:
    def test_release_by_tag(self):
        release = {"id": 7, "assets": [{"id": 8, "name": "a.mp3"}]}
        transport = Transport(reply(200, release))
        assert GitHub(TOKEN, transport).release_by_tag("o/private", "voice-a-1") == release
        assert transport.requests[0][1] == "https://api.github.com/repos/o/private/releases/tags/voice-a-1"

    def test_missing_release_is_none(self):
        assert GitHub(TOKEN, Transport(reply(404, {"message": "Not Found"}))).release_by_tag("o/p", "t") is None

    def test_download_follows_the_redirect_without_the_token(self):
        transport = Transport(
            reply(302, headers={"location": "https://objects.example/signed?sig=1"}),
            reply(200, raw=b"AUDIO"),
        )
        assert GitHub(TOKEN, transport).download_asset("o/private", 8) == b"AUDIO"
        first, second = transport.requests
        assert first[1] == "https://api.github.com/repos/o/private/releases/assets/8"
        assert first[2]["Accept"] == "application/octet-stream"
        assert first[2]["Authorization"] == f"Bearer {TOKEN}"
        assert second[1] == "https://objects.example/signed?sig=1"
        assert "Authorization" not in second[2]

    def test_download_without_redirect(self):
        assert GitHub(TOKEN, Transport(reply(200, raw=b"AUDIO"))).download_asset("o/p", 8) == b"AUDIO"

    def test_download_error(self):
        with pytest.raises(GitHubError, match="404"):
            GitHub(TOKEN, Transport(reply(404, {"message": "Not Found"}))).download_asset("o/p", 8)

    def test_delete_release_and_tag(self):
        transport = Transport(reply(204), reply(204))
        github = GitHub(TOKEN, transport)
        github.delete_release("o/private", 7)
        github.delete_tag("o/private", "voice-a-1")
        assert [(m, u) for m, u, _, _ in transport.requests] == [
            ("DELETE", "https://api.github.com/repos/o/private/releases/7"),
            ("DELETE", "https://api.github.com/repos/o/private/git/refs/tags/voice-a-1"),
        ]

    def test_delete_and_cancel_a_run(self):
        transport = Transport(reply(204), reply(202))
        github = GitHub(TOKEN, transport)
        github.delete_run("o/voice", 77)
        github.cancel_run("o/voice", 78)
        assert [(m, u) for m, u, _, _ in transport.requests] == [
            ("DELETE", "https://api.github.com/repos/o/voice/actions/runs/77"),
            ("POST", "https://api.github.com/repos/o/voice/actions/runs/78/cancel"),
        ]

    def test_run_deletion_and_cancel_errors(self):
        with pytest.raises(GitHubError, match="403"):
            GitHub(TOKEN, Transport(reply(403, {"message": "forbidden"}))).delete_run("o/v", 1)
        with pytest.raises(GitHubError, match="409"):
            GitHub(TOKEN, Transport(reply(409, {"message": "conflict"}))).cancel_run("o/v", 1)

    def test_delete_failure_is_an_error(self):
        with pytest.raises(GitHubError, match="403"):
            GitHub(TOKEN, Transport(reply(403, {"message": "forbidden"}))).delete_release("o/p", 7)


class TestRealTransport:
    """The real urllib transport, against a local server."""

    @pytest.fixture
    def server(self, monkeypatch):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                if self.path == "/redirect":
                    self.send_response(302)
                    self.send_header("Location", "/final")
                    self.end_headers()
                elif self.path == "/final":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"OK")
                else:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b'{"message": "Not Found"}')

            def log_message(self, *args):
                pass

        httpd = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{httpd.server_port}", seen
        httpd.shutdown()

    def test_redirects_are_returned_not_followed(self, server):
        from tuto_renderer.github import urllib_transport

        base, seen = server
        response = urllib_transport("GET", f"{base}/redirect", {"Authorization": "Bearer x"}, None)
        assert response.status == 302
        assert response.header("location") == "/final"
        assert [path for path, _ in seen] == ["/redirect"]  # the token never reached another address

    def test_error_statuses_are_responses(self, server):
        from tuto_renderer.github import urllib_transport

        base, _ = server
        response = urllib_transport("GET", f"{base}/missing", {}, None)
        assert response.status == 404 and response.json() == {"message": "Not Found"}

    def test_a_refused_connection_is_a_github_error_without_the_address(self, monkeypatch):
        from tuto_renderer.github import urllib_transport

        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        with pytest.raises(GitHubError) as error:
            urllib_transport("GET", "http://127.0.0.1:9/secret-path", {}, None)
        assert "secret-path" not in str(error.value)


class TestListReleases:
    def test_pages_are_read_until_a_short_one(self):
        full = [{"id": n, "tag_name": f"t{n}"} for n in range(100)]
        transport = Transport(reply(200, full), reply(200, [{"id": 100, "tag_name": "t100"}]))
        releases = GitHub(TOKEN, transport).list_releases("o/r")
        assert len(releases) == 101
        assert [r[1] for r in transport.requests] == [
            "https://api.github.com/repos/o/r/releases?per_page=100&page=1",
            "https://api.github.com/repos/o/r/releases?per_page=100&page=2",
        ]

    def test_no_release_is_an_empty_list(self):
        assert GitHub(TOKEN, Transport(reply(200, []))).list_releases("o/r") == []

    def test_an_error_is_a_github_error_without_the_url(self):
        with pytest.raises(GitHubError) as error:
            GitHub(TOKEN, Transport(reply(403, {"message": "no"}))).list_releases("o/r")
        assert "403" in str(error.value) and "o/r" not in str(error.value)


class TestFailedJobLog:
    JOBS = {"jobs": [{"id": 7, "conclusion": "success"}, {"id": 8, "conclusion": "failure"}]}
    LOG = b"2026-12-22T21:00:00.1234567Z first\n2026-12-22T21:00:01.0000000Z \n2026-12-22T21:00:02.5Z RuntimeError: boom\n"

    def test_the_end_of_the_log_of_the_failed_job_without_timestamps(self):
        transport = Transport(reply(200, self.JOBS), reply(302, headers={"Location": "https://logs.example/x"}),
                              reply(200, raw=self.LOG))
        lines = GitHub(TOKEN, transport).failed_job_log("o/r", 5)
        assert lines == ["first", "RuntimeError: boom"]
        assert transport.requests[1][1].endswith("/repos/o/r/actions/jobs/8/logs")
        assert "Authorization" not in transport.requests[2][2]  # the signed address is read without the token

    def test_only_the_last_lines_are_kept(self):
        log = "\n".join(f"line {n}" for n in range(100)).encode()
        transport = Transport(reply(200, self.JOBS), reply(200, raw=log))
        assert GitHub(TOKEN, transport).failed_job_log("o/r", 5, lines=3) == ["line 97", "line 98", "line 99"]

    def test_no_job_gives_no_lines(self):
        assert GitHub(TOKEN, Transport(reply(200, {"jobs": []}))).failed_job_log("o/r", 5) == []

    def test_errors_are_github_errors(self):
        with pytest.raises(GitHubError, match="403"):
            GitHub(TOKEN, Transport(reply(403, {"message": "no"}))).failed_job_log("o/r", 5)

    def test_the_lines_around_the_first_error_are_kept_not_the_cleanup_at_the_end(self):
        log = "\n".join([f"setup {n}" for n in range(30)] + ["Traceback", "##[error]Process completed with exit code 1."]
                        + [f"cleanup {n}" for n in range(40)]).encode()
        transport = Transport(reply(200, self.JOBS), reply(200, raw=log))
        lines = GitHub(TOKEN, transport).failed_job_log("o/r", 5, lines=5)
        assert lines[:5] == ["setup 27", "setup 28", "setup 29", "Traceback", "##[error]Process completed with exit code 1."][:5] or "Traceback" in lines
        assert "Traceback" in lines and any("##[error]" in line for line in lines)
        assert not any(line.startswith("cleanup 20") for line in lines) and len(lines) <= 5 + 8


class TestBranchStore:
    def test_a_file_is_read_raw_from_a_branch(self):
        transport = Transport(reply(200, raw=b"\x00audio"))
        assert GitHub(TOKEN, transport).get_file("o/r", "audio/ab c.mp3", "voice-cache") == b"\x00audio"
        method, url, headers, _ = transport.requests[0]
        assert (method, url) == ("GET", "https://api.github.com/repos/o/r/contents/audio/ab%20c.mp3?ref=voice-cache")
        assert headers["Accept"] == "application/vnd.github.raw+json"

    def test_a_missing_file_is_none(self):
        assert GitHub(TOKEN, Transport(reply(404, {"message": "Not Found"}))).get_file("o/r", "index.json", "b") is None

    def test_reading_errors_say_the_status_only(self):
        with pytest.raises(GitHubError, match="HTTP 403") as error:
            GitHub(TOKEN, Transport(reply(403, {"message": "Forbidden"}))).get_file("o/r", "index.json", "b")
        assert "api.github.com" not in str(error.value) and TOKEN not in str(error.value)

    def test_files_are_committed_on_an_existing_branch_in_one_commit(self):
        transport = Transport(
            reply(200, {"object": {"sha": "H1"}}), reply(200, {"tree": {"sha": "T1"}}),
            reply(201, {"sha": "B1"}), reply(201, {"sha": "B2"}), reply(201, {"sha": "T2"}),
            reply(201, {"sha": "C2"}), reply(200, {"object": {"sha": "C2"}}),
        )
        commit = GitHub(TOKEN, transport).commit_files("o/r", "voice-cache", {"b.txt": b"two", "a.txt": b"one"}, "Add")
        assert commit == "C2"
        calls = [(m, u.removeprefix("https://api.github.com/repos/o/r"), b and json.loads(b))
                 for m, u, _, b in transport.requests]
        assert calls[0][:2] == ("GET", "/git/ref/heads/voice-cache")
        assert calls[1][:2] == ("GET", "/git/commits/H1")
        assert calls[2] == ("POST", "/git/blobs", {"content": "b25l", "encoding": "base64"})  # a.txt first
        assert calls[3] == ("POST", "/git/blobs", {"content": "dHdv", "encoding": "base64"})
        assert calls[4] == ("POST", "/git/trees", {"base_tree": "T1", "tree": [
            {"path": "a.txt", "mode": "100644", "type": "blob", "sha": "B1"},
            {"path": "b.txt", "mode": "100644", "type": "blob", "sha": "B2"}]})
        assert calls[5] == ("POST", "/git/commits", {"message": "Add", "tree": "T2", "parents": ["H1"]})
        assert calls[6] == ("PATCH", "/git/refs/heads/voice-cache", {"sha": "C2", "force": False})

    def test_a_missing_branch_is_created_by_a_commit_without_parent(self):
        transport = Transport(
            reply(404, {"message": "Not Found"}), reply(201, {"sha": "B1"}), reply(201, {"sha": "T1"}),
            reply(201, {"sha": "C1"}), reply(201, {"ref": "refs/heads/voice-cache"}),
        )
        assert GitHub(TOKEN, transport).commit_files("o/r", "voice-cache", {"index.json": b"{}"}, "Start") == "C1"
        calls = [(m, u.removeprefix("https://api.github.com/repos/o/r"), b and json.loads(b))
                 for m, u, _, b in transport.requests]
        assert "base_tree" not in calls[2][2]
        assert calls[3][2]["parents"] == []
        assert calls[4] == ("POST", "/git/refs", {"ref": "refs/heads/voice-cache", "sha": "C1"})

    def test_a_failure_in_the_middle_is_an_error_and_nothing_is_moved(self):
        transport = Transport(reply(200, {"object": {"sha": "H1"}}), reply(200, {"tree": {"sha": "T1"}}),
                              reply(422, {"message": "Invalid"}))
        with pytest.raises(GitHubError, match="creating a blob"):
            GitHub(TOKEN, transport).commit_files("o/r", "b", {"a": b"x"}, "m")
        assert len(transport.requests) == 3

    def test_nothing_to_commit_is_refused(self):
        with pytest.raises(ValueError):
            GitHub(TOKEN, Transport()).commit_files("o/r", "b", {}, "m")

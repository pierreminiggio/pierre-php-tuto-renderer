"""The few GitHub REST calls the renderer needs (standard library only).

Error messages never contain the token nor a URL: the logs of a workflow can be public.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

API = "https://api.github.com"
API_VERSION = "2022-11-28"
REDIRECTS = (301, 302, 303, 307, 308)


class GitHubError(Exception):
    pass


@dataclass
class Response:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    def header(self, name: str) -> str | None:
        for key, value in self.headers.items():
            if key.lower() == name.lower():
                return value
        return None

    def json(self):
        return json.loads(self.body.decode("utf-8")) if self.body else None


Transport = Callable[[str, str, dict, "bytes | None"], Response]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # the caller follows redirects itself, without the token
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(method: str, url: str, headers: dict, body: bytes | None) -> Response:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with _OPENER.open(request, timeout=120) as reply:
            return Response(reply.status, dict(reply.headers), reply.read())
    except urllib.error.HTTPError as error:
        return Response(error.code, dict(error.headers), error.read())
    except urllib.error.URLError as error:
        raise GitHubError(f"network error: {error.reason}") from None


class GitHub:
    def __init__(self, token: str, transport: Transport = urllib_transport):
        self._token = token
        self._transport = transport

    def _headers(self, accept: str = "application/vnd.github+json") -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}", "Accept": accept,
            "X-GitHub-Api-Version": API_VERSION, "User-Agent": "pierre-php-tuto-renderer",
        }

    def _call(self, method: str, path: str, body: dict | None = None, accept: str | None = None) -> Response:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = self._headers(accept) if accept else self._headers()
        return self._transport(method, f"{API}{path}", headers, data)

    @staticmethod
    def _fail(action: str, response: Response) -> GitHubError:
        message = ""
        try:
            payload = response.json()
            if isinstance(payload, dict):
                message = str(payload.get("message") or "")
        except ValueError:
            pass
        return GitHubError(f"{action} failed: HTTP {response.status}" + (f" ({message})" if message else ""))

    def dispatch(self, repo: str, workflow: str, ref: str, inputs: dict[str, str]) -> int:
        """Start a workflow_dispatch run and return its run id."""
        body = {"ref": ref, "inputs": inputs, "return_run_details": True}
        response = self._call("POST", f"/repos/{repo}/actions/workflows/{workflow}/dispatches", body)
        if response.status not in (200, 204):
            raise self._fail("workflow dispatch", response)
        payload = response.json() if response.status == 200 else None
        run_id = payload.get("workflow_run_id") if isinstance(payload, dict) else None
        if not isinstance(run_id, int):
            raise GitHubError("workflow dispatch: GitHub did not return the run id of the new run")
        return run_id

    def run_state(self, repo: str, run_id: int) -> tuple[str, str | None]:
        response = self._call("GET", f"/repos/{repo}/actions/runs/{run_id}")
        if response.status != 200:
            raise self._fail("reading a workflow run", response)
        payload = response.json()
        return payload["status"], payload.get("conclusion")

    def failed_job_log(self, repo: str, run_id: int, lines: int = 25) -> list[str]:
        """The lines around the first error of the failed job of a run (or the last ones), to say why a voice failed."""
        response = self._call("GET", f"/repos/{repo}/actions/runs/{run_id}/jobs")
        if response.status != 200:
            raise self._fail("reading the jobs of a workflow run", response)
        jobs = (response.json() or {}).get("jobs") or []
        job = next((j for j in jobs if j.get("conclusion") == "failure"), jobs[0] if jobs else None)
        if job is None:
            return []
        response = self._call("GET", f"/repos/{repo}/actions/jobs/{job['id']}/logs")
        if response.status in REDIRECTS:
            location = response.header("location")
            if not location:
                raise GitHubError("reading a job log failed: redirect without a location")
            response = self._transport("GET", location, {"User-Agent": "pierre-php-tuto-renderer"}, None)
        if response.status != 200:
            raise self._fail("reading a job log", response)
        text = response.body.decode("utf-8", errors="replace")
        cleaned = [re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ", "", line).rstrip()[:300] for line in text.splitlines()]
        cleaned = [line for line in cleaned if line]
        errors = [n for n, line in enumerate(cleaned) if "##[error]" in line]
        if errors:  # the end of a log is only the cleanup: what failed is around the first error
            return cleaned[max(0, errors[0] - lines):errors[0] + 8]
        return cleaned[-lines:]

    def release_by_tag(self, repo: str, tag: str) -> dict | None:
        response = self._call("GET", f"/repos/{repo}/releases/tags/{tag}")
        if response.status == 404:
            return None
        if response.status != 200:
            raise self._fail("reading a release", response)
        return response.json()

    def list_releases(self, repo: str, max_pages: int = 10) -> list[dict]:
        releases: list[dict] = []
        for page in range(1, max_pages + 1):
            response = self._call("GET", f"/repos/{repo}/releases?per_page=100&page={page}")
            if response.status != 200:
                raise self._fail("listing the releases", response)
            batch = response.json() or []
            releases += batch
            if len(batch) < 100:
                break
        return releases

    def download_asset(self, repo: str, asset_id: int) -> bytes:
        response = self._call("GET", f"/repos/{repo}/releases/assets/{asset_id}", accept="application/octet-stream")
        if response.status in REDIRECTS:
            location = response.header("location")
            if not location:
                raise GitHubError("downloading a release asset failed: redirect without a location")
            # the signed address must be fetched WITHOUT the token, or the storage refuses it
            response = self._transport("GET", location, {"User-Agent": "pierre-php-tuto-renderer"}, None)
        if response.status != 200:
            raise self._fail("downloading a release asset", response)
        return response.body

    def delete_release(self, repo: str, release_id: int) -> None:
        response = self._call("DELETE", f"/repos/{repo}/releases/{release_id}")
        if response.status != 204:
            raise self._fail("deleting a release", response)

    def delete_tag(self, repo: str, tag: str) -> None:
        response = self._call("DELETE", f"/repos/{repo}/git/refs/tags/{tag}")
        if response.status != 204:
            raise self._fail("deleting a tag", response)

    def delete_run(self, repo: str, run_id: int) -> None:
        response = self._call("DELETE", f"/repos/{repo}/actions/runs/{run_id}")
        if response.status != 204:
            raise self._fail("deleting a workflow run", response)

    def cancel_run(self, repo: str, run_id: int) -> None:
        response = self._call("POST", f"/repos/{repo}/actions/runs/{run_id}/cancel")
        if response.status != 202:
            raise self._fail("cancelling a workflow run", response)

    # --- a branch used as a store of files (the voice cache) ---

    def get_file(self, repo: str, path: str, branch: str) -> bytes | None:
        """The raw content of a file of a branch, or None when it does not exist."""
        quoted = urllib.parse.quote(path, safe="/")
        response = self._call("GET", f"/repos/{repo}/contents/{quoted}?ref={urllib.parse.quote(branch, safe='')}",
                              accept="application/vnd.github.raw+json")
        if response.status == 404:
            return None
        if response.status != 200:
            raise self._fail("reading a file", response)
        return response.body

    def commit_files(self, repo: str, branch: str, files: dict[str, bytes], message: str) -> str:
        """Add or replace files on a branch in ONE commit (the branch is created, without history, if needed)."""
        if not files:
            raise ValueError("nothing to commit")
        head = tree = None
        response = self._call("GET", f"/repos/{repo}/git/ref/heads/{branch}")
        if response.status == 200:
            head = response.json()["object"]["sha"]
            response = self._call("GET", f"/repos/{repo}/git/commits/{head}")
            if response.status != 200:
                raise self._fail("reading a commit", response)
            tree = response.json()["tree"]["sha"]
        elif response.status != 404:
            raise self._fail("reading a branch", response)
        entries = []
        for path in sorted(files):
            blob = {"content": base64.b64encode(files[path]).decode("ascii"), "encoding": "base64"}
            response = self._call("POST", f"/repos/{repo}/git/blobs", blob)
            if response.status != 201:
                raise self._fail("creating a blob", response)
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": response.json()["sha"]})
        body: dict = {"tree": entries}
        if tree:
            body["base_tree"] = tree
        response = self._call("POST", f"/repos/{repo}/git/trees", body)
        if response.status != 201:
            raise self._fail("creating a tree", response)
        response = self._call("POST", f"/repos/{repo}/git/commits", {
            "message": message, "tree": response.json()["sha"], "parents": [head] if head else []})
        if response.status != 201:
            raise self._fail("creating a commit", response)
        commit = response.json()["sha"]
        if head:
            response = self._call("PATCH", f"/repos/{repo}/git/refs/heads/{branch}", {"sha": commit, "force": False})
            expected = 200
        else:
            response = self._call("POST", f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit})
            expected = 201
        if response.status != expected:
            raise self._fail("moving a branch", response)
        return commit

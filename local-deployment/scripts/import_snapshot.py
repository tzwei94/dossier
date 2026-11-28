#!/usr/bin/env python3
"""Validate and restore a native Dossier snapshot into this fresh local instance."""

import argparse
import fcntl
import http.cookiejar
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "private"
LOGIN = Path.home() / ".private/dossier/login.env"
BASE = "http://127.0.0.1:3847"


class LoginFields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = {}

    def handle_starttag(self, tag, attrs):
        field = dict(attrs)
        if tag == "input" and field.get("type") == "hidden" and field.get("name"):
            self.hidden[field["name"]] = field.get("value") or ""


class LocalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, url):
        if urllib.parse.urlsplit(url).netloc != urllib.parse.urlsplit(BASE).netloc:
            raise RuntimeError("Dossier requested a redirect outside the local instance")
        return super().redirect_request(request, fp, code, message, headers, url)


def login():
    cookies = http.cookiejar.CookieJar()
    client = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(cookies), LocalRedirect()
    )
    with client.open(BASE + "/api/health", timeout=10) as response:
        health = json.load(response)
    if health != {"status": "ok", "version": "1.12.0", "db": "ok"}:
        raise RuntimeError("Expected a healthy, pinned local Dossier 1.12.0 instance")

    with client.open(BASE + "/login", timeout=10) as response:
        form = LoginFields()
        form.feed(response.read().decode())
    if not any(key.startswith("$ACTION_REF_") for key in form.hidden):
        raise RuntimeError("The native Dossier sign-in form was not recognized")
    config = dict(line.split("=", 1) for line in LOGIN.read_text().splitlines() if line and not line.startswith("#"))
    form.hidden["password"] = config["DOSSIER_LOGIN_PASSWORD"]
    boundary = "dossier-" + secrets.token_hex(24)
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in form.hidden.items()
    ]
    body = ("".join(parts) + f"--{boundary}--\r\n").encode()
    request = urllib.request.Request(
        BASE + "/login", data=body,
        headers={"Origin": BASE, "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with client.open(request, timeout=30):
        pass
    if not any(cookie.name == "dossier_session" for cookie in cookies):
        raise RuntimeError("Native Dossier sign-in failed")
    return client


def api(client, path, payload=None):
    request = urllib.request.Request(
        BASE + path, data=payload, headers={"Content-Type": "application/json", "Origin": BASE}
    )
    try:
        with client.open(request, timeout=90) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 400:
            message = json.load(exc).get("error", "Invalid snapshot")
            raise RuntimeError(message) from None
        raise RuntimeError(f"Local Dossier returned HTTP {exc.code} for {path}") from None


def save_private(snapshot, path):
    with path.open("x") as output:
        json.dump(snapshot, output, indent=2, ensure_ascii=False)
        output.write("\n")


def populated(snapshot):
    metadata = {"format", "schemaVersion", "appVersion", "exportedAt", "profile"}
    return any(snapshot["profile"].values()) or any(value for key, value in snapshot.items() if key not in metadata)


# Native exports order these relational tables by creation date, not by the
# order of rows in the input file. User-visible ordering lives in sort fields.
TABLE_KEYS = {
    **{group: "id" for group in ("applications", "themes", "postings", "searches", "agentCandidates", "startups")},
    "settings": "key",
    "startupBlocks": "hash",
    "profile.fields": "key",
    **{
        "profile." + group: "id"
        for group in ("skills", "languages", "experience", "projects", "education", "certifications",
                      "customSections", "customSections[].items", "publications", "references", "facts")
    },
    **{
        "applications[]." + group: "id"
        for group in ("events", "documents", "documents[].versions", "messages", "notes", "facts")
    },
}


def instant(value):
    # Native Date objects retain milliseconds; ISO strings can omit .000.
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def check_record(expected, actual, path):
    field = path.split(".")[-1]
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key, value in expected.items():
            if key not in actual:
                raise RuntimeError(f"Restored field is missing in {path}.{key}")
            check_record(value, actual[key], f"{path}.{key}")
        return
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            raise RuntimeError(f"Restored row count differs in {path}")
        key = TABLE_KEYS.get(path)
        if key:
            expected_index = {item[key]: item for item in expected}
            actual_index = {item[key]: item for item in actual}
            if len(expected_index) != len(expected) or expected_index.keys() != actual_index.keys():
                raise RuntimeError(f"Restored IDs differ in {path}")
            for record_id, item in expected_index.items():
                check_record(item, actual_index[record_id], f"{path}[]")
            return
        if path in ("profile.experience[].skillIds", "profile.projects[].skillIds"):
            expected, actual = sorted(expected), sorted(actual)
        for left, right in zip(expected, actual):
            check_record(left, right, f"{path}[]")
        return
    if (field.endswith("At") or field in ("at", "deadline")) and isinstance(expected, str) and isinstance(actual, str):
        expected, actual = instant(expected), instant(actual)
    if type(expected) is not type(actual) or expected != actual:
        raise RuntimeError(f"Restored value differs in {path}")


def verify_records(expected, actual):
    # Verify every supplied field. Dossier supplies defaults for omitted fields
    # and generates a frozen profile for historical sends that lack one.
    expected = {**expected, "applications": [row.copy() for row in expected["applications"]]}
    actual_apps = {row["id"]: row for row in actual["applications"]}
    for row in expected["applications"]:
        stored = actual_apps.get(row["id"])
        if stored is None:
            raise RuntimeError("A restored application is missing")
        if row.get("sentAt") and row.get("frozen") is None:
            frozen = stored.get("frozen")
            if not isinstance(frozen, dict) or not {"profile", "themes", "paper", "dateFormat"} <= frozen.keys():
                raise RuntimeError("Dossier did not freeze the historical application on import")
            row["frozen"] = frozen
            if row.get("sections") is None:
                if not isinstance(stored.get("sections"), list):
                    raise RuntimeError("Dossier did not freeze the resume section order")
                row["sections"] = stored["sections"]
            if instant(stored["updatedAt"]) < instant(row["updatedAt"]):
                raise RuntimeError("Dossier recorded an earlier timestamp when freezing the application")
            row["updatedAt"] = stored["updatedAt"]
        else:
            check_record(row.get("frozen"), stored.get("frozen"), "applications[].frozen")
    for key, value in expected.items():
        if key != "exportedAt":
            check_record(value, actual.get(key), key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--export-blank", action="store_true", help="save the empty native export for fixture assembly")
    mode.add_argument("--preview", action="store_true", help="validate via Dossier without changing any records")
    mode.add_argument("--verify", action="store_true", help="read back the restored profile and applications")
    args = parser.parse_args()
    if (args.snapshot is None) != args.export_blank:
        parser.error("pass --export-blank alone, or supply a native snapshot")
    os.umask(0o077)
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    with (PRIVATE / ".import.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        client = login()
        current = api(client, "/api/export")
        if args.export_blank:
            if populated(current):
                raise SystemExit("Current database has records. Refusing to designate it as empty.")
            save_private(current, PRIVATE / "empty-export.json")
            print("Saved private/empty-export.json from the empty, authenticated instance.")
            return

        payload = args.snapshot.read_bytes()
        expected = json.loads(payload)
        if args.verify:
            verify_records(expected, current)
            print(f'Verified {len(current["applications"])} applications and the supplied native profile fields.')
            return

        preview = api(client, "/api/import?preview=1", payload)
        print("Native preview:", json.dumps(preview["incoming"], sort_keys=True))
        if args.preview:
            return
        if populated(current):
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            path = PRIVATE / f"preserved-{stamp}-{secrets.token_hex(3)}.json"
            save_private(current, path)
            raise SystemExit(f"Existing native data preserved in {path.name}. Restore refused.")
        if any(preview["current"].values()):
            raise SystemExit("Dossier reports new records since the empty export. Restore refused.")
        if expected.get("apiKey") or expected.get("jobSourceKeys") or expected.get("settings"):
            raise SystemExit("This migration accepts an offline snapshot with no imported keys or settings.")
        applied = api(client, "/api/import", payload)
        if applied.get("incoming") != preview["incoming"] or not applied.get("backup"):
            raise RuntimeError("Unexpected Dossier restore response. Check the local database before retrying.")
        print("Dossier restored the snapshot and wrote its pre-import backup:", applied["backup"])
        verify_records(expected, api(client, "/api/export"))
        print("Verified the restored application IDs, core fields, notes, and supplied profile fields.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Exercise the local New Application Fetch button without saving an application."""

import argparse
import json
import re
import subprocess
import sys
import urllib.request

from import_snapshot import BASE, ROOT, login


def fetch_action_id():
    # Only the action ID leaves the container. The manifest also contains a key.
    query = """
        const manifest = require("./.next/server/server-reference-manifest.json");
        const actions = Object.entries(manifest.node).filter(
            ([, action]) => action.exportedName === "fetchPostingText"
                && action.workers["app/(app)/new/page"]
        );
        if (actions.length !== 1) process.exit(1);
        process.stdout.write(actions[0][0]);
    """
    return subprocess.check_output(
        ["docker", "compose", "exec", "-T", "app", "node", "-e", query], cwd=ROOT, text=True
    )


def action_result(payload):
    # Flight encodes short values as JSON lines. Long strings use a T frame
    # whose hexadecimal byte count allows literal newlines in posting text.
    rows = {}
    offset = 0
    while offset < len(payload):
        separator = payload.index(b":", offset)
        row_id = payload[offset:separator].decode("ascii")
        start = separator + 1
        if payload[start:start + 1] == b"T":
            comma = payload.index(b",", start)
            offset = comma + 1 + int(payload[start + 1:comma], 16)
            rows[row_id] = payload[comma + 1:offset].decode()
        else:
            end = payload.index(b"\n", start)
            rows[row_id] = json.loads(payload[start:end])
            offset = end + 1
    reference = rows["0"]["a"]
    if not re.fullmatch(r"\$@[0-9a-f]+", reference):
        raise ValueError("Unrecognized Fetch action response")
    result = rows[reference[2:]]
    if result.get("ok"):
        for key in ("text", "url"):
            field = result["data"][key]
            if re.fullmatch(r"\$[0-9a-f]+", field):
                result["data"][key] = rows[field[1:]]
            elif field.startswith("$$"):
                result["data"][key] = field[1:]
    return result


def fetch(client, action_id, url):
    request = urllib.request.Request(
        BASE + "/new", data=json.dumps([{"link": url}]).encode(),
        headers={
            "Origin": BASE, "Next-Action": action_id,
            "Accept": "text/x-component", "Content-Type": "text/plain;charset=UTF-8",
        },
    )
    with client.open(request, timeout=30) as response:
        if response.headers.get_content_type() != "text/x-component":
            raise RuntimeError("Expected the authenticated Fetch action response")
        return action_result(response.read())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="public posting URL to fetch")
    parser.add_argument("--expect", metavar="TEXT", help="require this text in the returned posting")
    args = parser.parse_args()

    action_id = fetch_action_id()
    client = login()
    denied = fetch(client, action_id, "http://127.0.0.1/")
    if denied.get("ok") is not False or "addresses on your own network" not in denied.get("error", ""):
        raise RuntimeError("The Fetch action did not refuse a loopback address as expected")
    print("PASS: Fetch refused a loopback address.", flush=True)
    result = fetch(client, action_id, args.url)
    if not result.get("ok"):
        raise RuntimeError(result.get("error", "Fetch returned an error"))
    text = result["data"]["text"]
    if not text.strip() or (args.expect and args.expect not in text):
        raise RuntimeError("Fetch returned empty or unexpected posting text")
    print(f"PASS: Fetch returned {len(text)} characters of posting text.")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"FAIL: {exc}")

#!/usr/bin/env python3
"""Write latest.json for the Windows updater from a tagged NSIS build.

Usage: write-latest-json.py <tag> <nsis-bundle-dir>

The updater fetches latest.json from the newest release, checks the installer
signature against the public key baked in at build time, and offers the update
as a popup when the release notes carry the headroom:loud marker.
"""
import datetime
import json
import pathlib
import re
import sys
import urllib.parse

REPO = "abaduchanna/AI-Tokens-Saver"


def main() -> None:
    tag, bundle = sys.argv[1], pathlib.Path(sys.argv[2])
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        sys.exit(f"tag must look like vX.Y.Z, got {tag!r}")
    version = tag[1:]

    conf = json.loads(pathlib.Path("src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
    if conf["version"] != version:
        sys.exit(f"tag {tag} does not match tauri.conf.json version {conf['version']}")

    installers = sorted(bundle.glob("*.exe"))
    if len(installers) != 1:
        sys.exit(f"expected exactly one installer in {bundle}, found {installers}")
    exe = installers[0]
    sig_path = exe.with_name(exe.name + ".sig")
    if not sig_path.exists():
        sys.exit("no .sig next to the installer: TAURI_SIGNING_PRIVATE_KEY was not applied")

    notes_path = pathlib.Path(".github/release-notes") / f"{version}.md"
    notes = notes_path.read_text(encoding="utf-8") if notes_path.exists() else ""

    url = f"https://github.com/{REPO}/releases/download/{tag}/{urllib.parse.quote(exe.name)}"
    manifest = {
        "version": version,
        "notes": notes,
        "pub_date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": {
            "windows-x86_64": {
                "signature": sig_path.read_text(encoding="utf-8").strip(),
                "url": url,
            }
        },
    }
    pathlib.Path("latest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote latest.json for {tag} -> {url}")


if __name__ == "__main__":
    main()

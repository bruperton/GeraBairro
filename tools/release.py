"""Configure publication links and build a QGIS ZIP from committed source."""

import argparse
import configparser
import io
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "bairros_cnefe"
META = ROOT / PACKAGE / "metadata.txt"
LINKS = ("homepage", "repository", "tracker")
REQUIRED = ("name", "description", "about", "version", "qgisMinimumVersion", "author", "email")
MAX_BYTES = 25_000_000


def parse_metadata(data):
    configuration = configparser.ConfigParser(interpolation=None)
    configuration.optionxform = str
    configuration.read_string(data)
    return configuration


def public_url(value):
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise ValueError(f"A public HTTP(S) URL is required: {value or '(empty)'}")
    return value


def configure(args):
    repo = public_url(args.repository.rstrip("/").removesuffix(".git"))
    homepage = public_url(args.homepage or repo)
    tracker = args.tracker
    host = urlsplit(repo).hostname
    if not tracker and host in ("github.com", "codeberg.org"):
        tracker = repo.removesuffix(".git") + "/issues"
    if not tracker and host == "gitlab.com":
        tracker = repo.removesuffix(".git") + "/-/issues"
    if not tracker:
        raise ValueError("Supply --tracker for this repository host.")
    config = parse_metadata(META.read_text(encoding="utf-8"))
    config["general"].update(homepage=homepage, repository=repo, tracker=public_url(tracker))
    with META.open("w", encoding="utf-8") as output:
        config.write(output, space_around_delimiters=False)
    print("Publication links saved. Review and commit metadata.txt before building the release.")


def git(*args, text=True, env=None):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=text, env=env)


def verify_public_source(metadata, ref):
    # Disable interactive authentication so private repositories do not pass the check.
    for key in LINKS:
        link = public_url(metadata.get(key, ""))
        request = Request(link, headers={"User-Agent": "GeraBairro-release-check/1.0"})
        with urlopen(request, timeout=15) as response:
            if response.status != 200:
                raise ValueError(f"{key} returned HTTP {response.status}.")
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="", GCM_INTERACTIVE="never")
    remote = git("-c", "credential.helper=", "ls-remote", metadata["repository"], ref, env=env)
    commit = git("rev-parse", "HEAD").strip()
    public_commits = {line.split()[0] for line in remote.splitlines() if line.strip()}
    if commit not in public_commits:
        raise ValueError(f"The public ref {ref} does not expose the exact local commit {commit}.")


def build(args):
    dirty = git("status", "--porcelain", "--untracked-files=normal", "--", PACKAGE)
    if dirty:
        raise ValueError("Commit plugin changes before building a package.")
    archive = git("archive", "--format=zip", "HEAD", PACKAGE, text=False)
    if len(archive) > MAX_BYTES:
        raise ValueError("The ZIP exceeds the QGIS guideline of 25 MB.")

    with ZipFile(io.BytesIO(archive)) as zipped:
        members = zipped.namelist()
        expected = {f"{PACKAGE}/{name}" for name in ("__init__.py", "metadata.txt", "LICENSE", "README.md", "ajuda.html")}
        if not expected <= set(members):
            raise ValueError(f"Missing files: {', '.join(sorted(expected - set(members)))}")
        for name in members:
            path = PurePosixPath(name)
            if path.parts[0] != PACKAGE or any(p.startswith(".") or p in ("__pycache__", "__MACOSX") for p in path.parts):
                raise ValueError(f"Unexpected ZIP member: {name}")
            if not name.endswith("/") and path.name != "LICENSE" and path.suffix not in (".py", ".txt", ".md", ".html", ".png"):
                raise ValueError(f"Unexpected file type in ZIP: {name}")
        metadata = parse_metadata(zipped.read(f"{PACKAGE}/metadata.txt").decode("utf-8"))["general"]
        for key in REQUIRED:
            if not metadata.get(key, "").strip():
                raise ValueError(f"Missing mandatory metadata: {key}")
        if not re.fullmatch(r"\d+(\.\d+){1,2}", metadata["version"]):
            raise ValueError("Use a dotted numeric version, such as 1.3.0.")
        icon = PurePosixPath(PACKAGE) / metadata["icon"]
        if str(icon) not in members:
            raise ValueError(f"Missing icon: {icon}")
        if zipped.testzip() is not None:
            raise ValueError("The ZIP did not pass the CRC check.")

    if not args.draft:
        missing = [name for name in LINKS if not metadata.get(name, "").strip()]
        if missing:
            raise ValueError("Missing publication URLs: " + ", ".join(missing) + ". Run the configure command first.")
        verify_public_source(metadata, args.ref)
    elif "draft" not in args.output.stem.lower() and "rascunho" not in args.output.stem.lower():
        raise ValueError("Include 'draft' or 'rascunho' in the local-test filename.")

    with args.output.open("xb") as file:
        file.write(archive)
    print(f"{args.output} — {len(archive):,} bytes")
    if args.draft:
        print("Local testing ZIP. Do not upload it to the QGIS repository.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    config = commands.add_parser("configure", help="Set the public URLs in metadata.txt")
    config.add_argument("--repository", required=True)
    config.add_argument("--homepage")
    config.add_argument("--tracker")
    config.set_defaults(run=configure)
    release = commands.add_parser("build", help="Validate and package the committed plugin")
    release.add_argument("--output", type=Path, required=True)
    release.add_argument("--draft", action="store_true", help="Package for local testing without public URL checks")
    release.add_argument("--ref", default="HEAD", help="Public branch or ref to verify (default: HEAD)")
    release.set_defaults(run=build)
    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()

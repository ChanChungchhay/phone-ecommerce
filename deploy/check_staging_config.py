import argparse
import gzip
import hashlib
import json
import re
import sys
import tarfile
import zlib
from datetime import datetime
from pathlib import Path, PurePosixPath


DIGEST_REFERENCE = re.compile(r"[^\s@]+@sha256:[0-9a-f]{64}")
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
RESTORE_PROJECT = re.compile(r"smcs-staging-restore-[a-z0-9][a-z0-9_-]*")
BACKUP_FILES = {
    "capture": "captured-at-utc.txt",
    "images": "release-images.txt",
    "database": "database.sql.gz",
    "media": "media.tar.gz",
}
CHECKSUM_LINE = re.compile(r"([0-9a-f]{64}) [ *]([A-Za-z0-9_.-]+)")
CHUNK_SIZE = 1024 * 1024


def check_config(config):
    services = config["services"]
    hostname = services["web"]["environment"]["SMCS_HOST"]
    labels = hostname.split(".")
    if len(hostname) > 253 or len(labels) < 2 or not all(DNS_LABEL.fullmatch(label) for label in labels):
        raise ValueError("SMCS_HOST must be a lowercase DNS hostname.")
    for service in ("db", "backend", "web"):
        image = services[service]["image"]
        if not DIGEST_REFERENCE.fullmatch(image) or image.endswith("0" * 64):
            raise ValueError(f"{service} image must use an immutable SHA-256 digest reference.")
    for name, secret in config["secrets"].items():
        path = Path(secret["file"])
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"A nonempty file is required for staging secret {name}.")
    return hostname


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_manifest(bundle):
    expected = set(BACKUP_FILES.values())
    for name in expected | {"SHA256SUMS"}:
        path = bundle / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"A regular backup bundle file is required for {name}.")
    checksums = {}
    for line in (bundle / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        match = CHECKSUM_LINE.fullmatch(line)
        if not match or match[2] not in expected or match[2] in checksums:
            raise ValueError("Backup checksum manifest contains an unexpected or duplicate entry.")
        checksums[match[2]] = match[1]
    if set(checksums) != expected:
        raise ValueError("Backup checksum manifest is incomplete.")
    for name, digest in checksums.items():
        if file_digest(bundle / name) != digest:
            raise ValueError(f"Backup checksum does not match {name}.")


def check_gzip(path):
    with gzip.open(path, "rb") as stream:
        if not stream.read(CHUNK_SIZE):
            raise ValueError(f"Empty backup stream in {path.name}.")
        while stream.read(CHUNK_SIZE):
            pass


def check_media_paths(path):
    entries = {}
    with tarfile.open(path, mode="r:gz") as archive:
        for member in archive:
            member_path = PurePosixPath(member.name)
            if (
                member_path.is_absolute() or ".." in member_path.parts or not member.name
                or any(ord(char) < 32 or char in "\\:" for char in member.name)
            ):
                raise ValueError("Media archive contains an unsafe path.")
            if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE) or member.issparse():
                raise ValueError("Media archive must contain regular files and directories only.")
            if member_path in entries or (member_path == PurePosixPath(".") and not member.isdir()):
                raise ValueError("Media archive contains a duplicate or invalid root entry.")
            entries[member_path] = member.isdir()
    for member in entries:
        if any(parent in entries and not entries[parent] for parent in member.parents):
            raise ValueError("Media archive uses a file as a parent directory.")


def check_restore(config, project, bundle):
    if not RESTORE_PROJECT.fullmatch(project) or config["name"] != project:
        raise ValueError("Use an explicit, new project named smcs-staging-restore-<identifier>.")
    for group, names in (
        ("volumes", {"mysql_data", "django_static", "django_media"}),
        ("networks", {"ingress", "app", "data"}),
    ):
        resources = config[group]
        if set(resources) != names or any(
            resource.get("external") or resource["name"] != f"{project}_{name}"
            for name, resource in resources.items()
        ):
            raise ValueError("Restore volumes and networks must belong exclusively to the selected project.")
    check_manifest(bundle)
    datetime.strptime((bundle / BACKUP_FILES["capture"]).read_text(encoding="ascii").strip(), "%Y-%m-%dT%H:%M:%SZ")
    images = set((bundle / BACKUP_FILES["images"]).read_text(encoding="ascii").splitlines())
    configured = {config["services"][name]["image"] for name in ("db", "backend", "web")}
    if images != configured:
        raise ValueError("Restore image digests must match the backup release images.")
    check_gzip(bundle / BACKUP_FILES["database"])
    check_gzip(bundle / BACKUP_FILES["media"])
    check_media_paths(bundle / BACKUP_FILES["media"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--restore-project")
    parser.add_argument("--backup", type=Path)
    options = parser.parse_args()
    if bool(options.restore_project) != bool(options.backup):
        parser.error("--restore-project and --backup must be supplied together")
    try:
        config = json.load(sys.stdin)
        hostname = check_config(config)
        if options.backup:
            check_restore(config, options.restore_project, options.backup)
    except (KeyError, OSError, ValueError, EOFError, tarfile.TarError, zlib.error) as error:
        raise SystemExit(f"Staging configuration failed: {error}") from error
    print(hostname)


if __name__ == "__main__":
    main()

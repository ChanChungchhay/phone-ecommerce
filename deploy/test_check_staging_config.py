import copy
import gzip
import io
import tarfile
import tempfile
import unittest
from pathlib import Path

from check_staging_config import BACKUP_FILES, check_restore, file_digest


class StagingRestoreValidationTests(unittest.TestCase):
    project = "smcs-staging-restore-check-1"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.bundle = Path(directory.name)
        self.config = {
            "name": self.project,
            "services": {
                name: {"image": f"staging.example.test/{name}@sha256:{digit * 64}"}
                for name, digit in zip(("db", "backend", "web"), "123")
            },
            "volumes": {
                name: {"name": f"{self.project}_{name}"}
                for name in ("mysql_data", "django_static", "django_media")
            },
            "networks": {
                name: {"name": f"{self.project}_{name}"}
                for name in ("ingress", "app", "data")
            },
        }
        (self.bundle / BACKUP_FILES["capture"]).write_text("2026-12-14T00:00:00Z\n", encoding="ascii")
        images = [service["image"] for service in self.config["services"].values()]
        (self.bundle / BACKUP_FILES["images"]).write_text("\n".join(images) + "\n", encoding="ascii")
        (self.bundle / BACKUP_FILES["database"]).write_bytes(gzip.compress(b"-- SMCS Staging backup fixture\n"))
        self.archive([(".", tarfile.DIRTYPE), ("./catalog", tarfile.DIRTYPE), ("./catalog/a.webp", tarfile.REGTYPE)])
        self.manifest()

    def archive(self, entries):
        with tarfile.open(self.bundle / BACKUP_FILES["media"], mode="w:gz") as archive:
            for name, kind in entries:
                member = tarfile.TarInfo(name)
                member.type = kind
                if kind == tarfile.REGTYPE:
                    member.size = 3
                    archive.addfile(member, io.BytesIO(b"img"))
                else:
                    if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                        member.linkname = "catalog/a.webp"
                    archive.addfile(member)

    def manifest(self):
        manifest = self.bundle / "SHA256SUMS"
        records = [f"{file_digest(self.bundle / name)}  {name}" for name in BACKUP_FILES.values()]
        manifest.write_text("\n".join(records) + "\n", encoding="ascii")

    def test_valid_release_backup(self):
        check_restore(self.config, self.project, self.bundle)

    def test_tampering_is_detected_before_archive_processing(self):
        (self.bundle / BACKUP_FILES["database"]).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "checksum does not match database"):
            check_restore(self.config, self.project, self.bundle)

    def test_manifest_rejects_arbitrary_file_references(self):
        with (self.bundle / "SHA256SUMS").open("a", encoding="ascii") as manifest:
            manifest.write(f"{'0' * 64}  ../unrelated\n")
        with self.assertRaisesRegex(ValueError, "unexpected or duplicate entry"):
            check_restore(self.config, self.project, self.bundle)

    def test_invalid_gzip_is_rejected_even_with_matching_checksum(self):
        (self.bundle / BACKUP_FILES["database"]).write_bytes(b"invalid archive")
        self.manifest()
        with self.assertRaises(gzip.BadGzipFile):
            check_restore(self.config, self.project, self.bundle)

    def test_archive_rejects_traversal_and_absolute_paths(self):
        for unsafe in ("../a.webp", "catalog/../../a.webp", "/a.webp", "C:/a.webp", "catalog\\a.webp"):
            with self.subTest(unsafe=unsafe):
                self.archive([(unsafe, tarfile.REGTYPE)])
                self.manifest()
                with self.assertRaisesRegex(ValueError, "unsafe path"):
                    check_restore(self.config, self.project, self.bundle)

    def test_archive_rejects_links_duplicate_names_and_file_parents(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            with self.subTest(kind=kind):
                self.archive([("catalog/a.webp", kind)])
                self.manifest()
                with self.assertRaisesRegex(ValueError, "regular files and directories only"):
                    check_restore(self.config, self.project, self.bundle)
        self.archive([("catalog/a.webp", tarfile.REGTYPE), ("./catalog/a.webp", tarfile.REGTYPE)])
        self.manifest()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check_restore(self.config, self.project, self.bundle)
        self.archive([("catalog/a.webp/nested.webp", tarfile.REGTYPE), ("catalog/a.webp", tarfile.REGTYPE)])
        self.manifest()
        with self.assertRaisesRegex(ValueError, "parent directory"):
            check_restore(self.config, self.project, self.bundle)

    def test_restore_requires_prior_images_and_project_specific_resources(self):
        bad_config = copy.deepcopy(self.config)
        bad_config["services"]["backend"]["image"] = f"staging.example.test/backend@sha256:{'a' * 64}"
        with self.assertRaisesRegex(ValueError, "must match the backup"):
            check_restore(bad_config, self.project, self.bundle)
        with self.assertRaisesRegex(ValueError, "explicit, new project"):
            check_restore(self.config, "smcs-staging", self.bundle)
        bad_config = copy.deepcopy(self.config)
        bad_config["volumes"]["mysql_data"]["name"] = "smcs-staging_mysql_data"
        with self.assertRaisesRegex(ValueError, "exclusively to the selected project"):
            check_restore(bad_config, self.project, self.bundle)


if __name__ == "__main__":
    unittest.main()

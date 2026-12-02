"""Downloaded models are pinned and checked. No network."""

from __future__ import annotations

import hashlib
import re

from igrus.voice import download


def test_every_download_has_a_pinned_version_and_checksum():
    data = download.manifest()
    assert all(re.fullmatch(r"[0-9a-f]{40}", revision) for revision in data["revisions"].values())
    assert len(data["revisions"]) == 2 and len(data["files"]) == 11
    assert not any("piper" in name.lower() for name in [*data["revisions"], *data["files"]])
    for name, entry in data["files"].items():
        assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]), name
        # Where the publisher lists nothing, the file must say so rather than claim verification.
        assert entry["basis"].startswith("the copy tested here") is name.startswith("kokoro/")
    assert all("==" in package for package in download.NVIDIA)


def test_a_changed_file_is_reported_and_a_missing_one_is_not(tmp_path):
    (tmp_path / "good").write_bytes(b"abc")
    (tmp_path / "bad").write_bytes(b"tampered")
    expected = {"sha256": hashlib.sha256(b"abc").hexdigest()}
    files = {"good": expected, "bad": expected, "absent": expected}
    assert download.verify(tmp_path, files) == ["bad"]
    assert download.check(tmp_path, files) == 1
    assert download.check(tmp_path, {"good": expected}) == 0

import io
import os
import stat
import tarfile
import zipfile

import pytest

from src.security.redaction import redact_secrets
from src.security.safe_extract import UnsafeArchiveError, safe_extract
from src.utils.ignore_rules import is_ignored, load_ignore_file, looks_binary
from utils.archive_handler import ArchiveHandler


def _zip(path, members):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return str(path)


def test_safe_extract_writes_files_and_skips_noise(tmp_path):
    archive = _zip(tmp_path / "a.zip", {
        "proj/main.py": "print('hi')\n",
        "proj/node_modules/x/index.js": "x",
        "proj/.git/config": "[core]",
    })
    result = safe_extract(archive, str(tmp_path / "out"))
    assert result == {"extracted": 1, "skipped": 2}
    assert (tmp_path / "out" / "proj" / "main.py").read_text() == "print('hi')\n"
    assert not (tmp_path / "out" / "proj" / "node_modules").exists()


@pytest.mark.parametrize("name", ["../evil.py", "/etc/evil", "a/../../evil", "C:/evil"])
def test_safe_extract_rejects_escaping_paths(tmp_path, name):
    archive = _zip(tmp_path / "bad.zip", {name: "x"})
    with pytest.raises(UnsafeArchiveError):
        safe_extract(archive, str(tmp_path / "out"))
    assert not (tmp_path / "evil.py").exists()


def test_safe_extract_rejects_zip_symlink(tmp_path):
    path = tmp_path / "link.zip"
    with zipfile.ZipFile(path, "w") as archive:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "/etc/passwd")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        safe_extract(str(path), str(tmp_path / "out"))


def test_safe_extract_zip_bomb_and_count_limits(tmp_path):
    bomb = _zip(tmp_path / "bomb.zip", {"zeros.txt": b"\0" * (5 * 1024 * 1024)})
    with pytest.raises(UnsafeArchiveError, match="ratio"):
        safe_extract(bomb, str(tmp_path / "out"))
    big = _zip(tmp_path / "big.zip", {"a.txt": os.urandom(2048)})
    with pytest.raises(UnsafeArchiveError, match="expands"):
        safe_extract(big, str(tmp_path / "out2"), max_total_bytes=1024)
    many = _zip(tmp_path / "many.zip", {f"f{i}.txt": "x" for i in range(5)})
    with pytest.raises(UnsafeArchiveError, match="more than 3 files"):
        safe_extract(many, str(tmp_path / "out3"), max_members=3)
    assert not (tmp_path / "out3" / "f0.txt").exists()


def test_safe_extract_tar_rejects_links(tmp_path):
    path = tmp_path / "a.tar"
    with tarfile.open(path, "w") as archive:
        data = b"ok\n"
        info = tarfile.TarInfo("ok.txt")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("escape")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        archive.addfile(link)
    with pytest.raises(UnsafeArchiveError, match="link"):
        safe_extract(str(path), str(tmp_path / "out"))
    with pytest.raises(UnsafeArchiveError):
        ArchiveHandler.extract_archive(str(path), str(tmp_path / "out2"))


def test_redaction_patterns_and_assignments():
    text = (
        'AWS = "AKIAABCDEFGHIJKLMNOP"\n'
        "token: ghp_" + "a" * 36 + "\n"
        'db_password = "hunter2hunter2"\n'
        'api_key = "changeme"\n'
        "-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----\n"
        "plain = 'not a secret at all'\n"
    )
    redacted, count = redact_secrets(text)
    assert count == 4
    assert "AKIAABCDEFGHIJKLMNOP" not in redacted
    assert "ghp_" not in redacted
    assert "hunter2hunter2" not in redacted
    assert 'api_key = "changeme"' in redacted
    assert "MIIabc" not in redacted
    assert "not a secret at all" in redacted


def test_ignore_rules_and_binary_sniff(tmp_path):
    (tmp_path / ".gitignore").write_text("# comment\n*.log\nbuild/\n/docs/generated/*\n!keep.log\n")
    patterns = load_ignore_file(str(tmp_path / ".gitignore"))
    assert patterns == ["*.log", "build/", "/docs/generated/*"]
    assert is_ignored("app/debug.log", False, patterns)
    assert is_ignored("build", True, patterns)
    assert not is_ignored("build", False, patterns)
    assert is_ignored("docs/generated/api.md", False, patterns)
    assert not is_ignored("docs/guide.md", False, patterns)

    (tmp_path / "blob").write_bytes(b"ELF\0\0\0")
    (tmp_path / "text").write_text("hello")
    assert looks_binary(str(tmp_path / "blob"))
    assert not looks_binary(str(tmp_path / "text"))
    assert not looks_binary(str(tmp_path / "missing"))


def test_scan_respects_gitignore_skips_binaries_and_redacts(tmp_path, monkeypatch):
    from allseeingeye import AllSeeingEye
    from src.db.database import Database

    project = tmp_path / "project"
    (project / "dist").mkdir(parents=True)
    (project / "dist" / "bundle.js").write_text("ignored()")
    (project / ".gitignore").write_text("dist/\n*.tmp\n")
    (project / "scratch.tmp").write_text("ignored")
    (project / "tool").write_bytes(b"\x7fELF\0\0binary")
    (project / "settings.py").write_text(
        '"""Settings."""\n\ndef load():\n    API_KEY = "sk-abcdefghijklmnopqrstuvwxyz123456"\n    return API_KEY\n')

    monkeypatch.chdir(tmp_path)  # Database() writes allseeingeye.db to the cwd
    eye = AllSeeingEye(directory=str(project))
    eye.db = Database(str(tmp_path / "scan.db"))
    tree = eye.build_tree()
    assert "dist/" not in tree and "scratch.tmp" not in tree
    assert "settings.py" in tree
    assert eye.stats["ignored_entries"] == 2
    assert eye.stats["secrets_redacted"] == 1
    contents = " ".join(chunk["content"] for chunk in eye.db.get_all_chunks())
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in contents
    assert "[REDACTED:" in contents
    paths = [row[0] for row in eye.db.conn.execute("SELECT path FROM files")]
    assert "tool" not in paths

    raw = AllSeeingEye(directory=str(project), respect_gitignore=False, redact_secrets=False)
    raw.db = Database(str(tmp_path / "raw.db"))
    assert "dist/" in raw.build_tree()
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" in " ".join(
        c["content"] for c in raw.db.get_all_chunks())

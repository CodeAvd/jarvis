from __future__ import annotations

from pathlib import Path

from jarvis.scanner.fs_scanner import FileSystemScanner


def test_scanner_excludes_denylisted_paths(settings, tmp_path):
    scanner = FileSystemScanner(settings)
    scanner.home = tmp_path
    (tmp_path / "Desktop").mkdir()
    (tmp_path / "Desktop" / "note.md").write_text("hello", encoding="utf-8")
    (tmp_path / "Desktop" / "node_modules").mkdir()
    (tmp_path / "Desktop" / "node_modules" / "secret.txt").write_text("secret", encoding="utf-8")

    manifests = scanner.dry_run("C")
    approved = {Path(entry.path).name for entry in manifests if entry.status == "approved"}
    excluded = {Path(entry.path).name for entry in manifests if entry.status == "excluded"}

    assert "note.md" in approved
    assert "secret.txt" in excluded


def test_scanner_builds_repo_summary_for_wave_b(settings, tmp_path):
    scanner = FileSystemScanner(settings)
    scanner.home = tmp_path
    repo = tmp_path / "study" / "go-svc"
    repo.mkdir(parents=True)
    (repo / "go.mod").write_text("module example.com/go-svc", encoding="utf-8")
    (repo / "README.md").write_text("# Go Service\n\nA small repo.", encoding="utf-8")

    manifests = scanner.dry_run("B")
    repo_entries = [entry for entry in manifests if Path(entry.path).name == "go-svc"]

    assert repo_entries
    assert repo_entries[0].file_type == "repo_summary"
    assert "Repository: go-svc" in (repo_entries[0].summary or "")

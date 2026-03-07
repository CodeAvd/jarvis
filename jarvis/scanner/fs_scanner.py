from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..config import Settings
from ..schemas import ManifestEntry, PrivacyLevel


@dataclass(slots=True)
class ScanCandidate:
    path: Path
    wave: str
    approved: bool
    manifest_kind: str
    reason: str | None = None


class FileSystemScanner:
    TEXT_EXTENSIONS = {".md", ".txt", ".pdf", ".docx", ".py", ".go", ".json", ".yaml", ".yml"}
    DENYLIST_PARTS = {
        "Library",
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        ".env",
        ".Trash",
    }

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.home = Path.home()

    def dry_run(self, wave: str) -> list[ManifestEntry]:
        return [self._to_manifest(candidate) for candidate in self._build_candidates(wave)]

    def _build_candidates(self, wave: str) -> list[ScanCandidate]:
        candidates: list[ScanCandidate] = []
        for path in self._wave_paths(wave):
            if not path.exists():
                continue
            if path.is_dir():
                candidates.extend(self._expand_directory(path, wave))
                continue
            approved = path.suffix.lower() in self.TEXT_EXTENSIONS and not self._is_denied(path)
            reason = None if approved else "unsupported_or_denied"
            candidates.append(
                ScanCandidate(
                    path=path,
                    wave=wave,
                    approved=approved,
                    manifest_kind="document_chunk" if approved else "excluded_by_denylist",
                    reason=reason,
                )
            )
        return candidates

    def _expand_directory(self, root: Path, wave: str) -> list[ScanCandidate]:
        if self._is_denied(root):
            return [
                ScanCandidate(
                    path=root,
                    wave=wave,
                    approved=False,
                    manifest_kind="excluded_by_denylist",
                    reason="denylist",
                )
            ]

        candidates: list[ScanCandidate] = []
        if wave in {"B", "D"}:
            for child in sorted(root.iterdir()):
                if self._is_denied(child):
                    candidates.append(
                        ScanCandidate(
                            path=child,
                            wave=wave,
                            approved=False,
                            manifest_kind="excluded_by_denylist",
                            reason="denylist",
                        )
                    )
                    continue
                if child.is_dir():
                    is_repo = self._is_repo_root(child)
                    candidates.append(
                        ScanCandidate(
                            path=child,
                            wave=wave,
                            approved=is_repo,
                            manifest_kind="repo_summary" if is_repo else "excluded_by_denylist",
                            reason=None if is_repo else "non_repo_directory",
                        )
                    )
                    continue
                approved = child.suffix.lower() in self.TEXT_EXTENSIONS
                candidates.append(
                    ScanCandidate(
                        path=child,
                        wave=wave,
                        approved=approved,
                        manifest_kind="document_chunk" if approved else "excluded_by_denylist",
                        reason=None if approved else "unsupported_extension",
                    )
                )
            return candidates

        for child in sorted(root.rglob("*")):
            if child.is_dir():
                continue
            if self._is_denied(child):
                candidates.append(
                    ScanCandidate(
                        path=child,
                        wave=wave,
                        approved=False,
                        manifest_kind="excluded_by_denylist",
                        reason="denylist",
                    )
                )
                continue
            approved = child.suffix.lower() in self.TEXT_EXTENSIONS
            candidates.append(
                ScanCandidate(
                    path=child,
                    wave=wave,
                    approved=approved,
                    manifest_kind="document_chunk" if approved else "excluded_by_denylist",
                    reason=None if approved else "unsupported_extension",
                )
            )
        return candidates

    def summarize_candidate(self, path: Path) -> str:
        if self._is_repo_root(path):
            return self._repo_summary(path)
        if path.is_dir():
            readme = next((child for child in path.iterdir() if child.name.lower() in {"readme.md", "plan.md", "rules.md"}), None)
            if readme:
                return readme.read_text(encoding="utf-8", errors="ignore")[:4000]
            files = list(path.iterdir())[:20]
            return f"Directory {path.name} with files: {', '.join(item.name for item in files)}"
        return path.read_text(encoding="utf-8", errors="ignore")[:4000]

    def _is_repo_root(self, path: Path) -> bool:
        if not path.is_dir():
            return False
        markers = {".git", "pyproject.toml", "go.mod", "package.json", "README.md", "README"}
        child_names = {child.name for child in path.iterdir()}
        return any(marker in child_names for marker in markers)

    def _repo_summary(self, path: Path) -> str:
        selected_docs: list[tuple[str, str]] = []
        for name in ("README.md", "README", "PLAN.md", "RULES.md"):
            candidate = path / name
            if candidate.exists() and candidate.is_file():
                selected_docs.append((name, candidate.read_text(encoding="utf-8", errors="ignore")[:1500]))
        top_level = sorted(
            child.name
            for child in path.iterdir()
            if child.name not in {".git", "__pycache__", "node_modules", ".venv"}
        )[:20]
        technologies = []
        if (path / "pyproject.toml").exists():
            technologies.append("python")
        if (path / "go.mod").exists():
            technologies.append("go")
        if (path / "package.json").exists():
            technologies.append("node")
        doc_chunks = "\n\n".join(f"[{name}]\n{text}" for name, text in selected_docs)
        return (
            f"Repository: {path.name}\n"
            f"Technologies: {', '.join(technologies) or 'unknown'}\n"
            f"Top-level files: {', '.join(top_level)}\n\n"
            f"{doc_chunks}"
        )[:4000]

    def _wave_paths(self, wave: str) -> list[Path]:
        wave_map = {
            "A": [
                self.settings.obsidian_vault_path,
                self.home / "study" / "owner_profile.md",
                self.home / "study" / "PLAN.md",
                self.home / "study" / "RULES.md",
                self.home / "study" / "DAILY_QUEUE.md",
                self.home / "Downloads" / "grigorii_bitmex_resume.pdf",
            ],
            "B": [self.home / "study"],
            "C": [self.home / "Desktop", self.home / "Downloads"],
            "D": [self.home / ".cursor" / "projects"],
        }
        return wave_map.get(wave, [])

    def _is_denied(self, path: Path) -> bool:
        return any(part in self.DENYLIST_PARTS for part in path.parts)

    def _to_manifest(self, candidate: ScanCandidate) -> ManifestEntry:
        file_type = candidate.manifest_kind
        return ManifestEntry(
            path=str(candidate.path),
            wave=candidate.wave,
            file_type=file_type,
            status="approved" if candidate.approved else "excluded",
            excluded_reason=candidate.reason,
            privacy_level=PrivacyLevel.PRIVATE,
            summary=self.summarize_candidate(candidate.path) if candidate.approved else None,
        )

from pathlib import Path


def load_urls(url: str | None = None, file_path: Path | None = None) -> list[str]:
    urls: list[str] = []

    if url:
        urls.append(url.strip())

    if file_path:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"URL file not found: {path}")

        contents = _read_file_with_fallback(path)
        for line in contents.splitlines():
            line = line.strip().lstrip("- ").strip()
            line = line.strip("\ufeff").strip()
            if line and not line.startswith("#"):
                urls.append(line)

    return urls


def _read_file_with_fallback(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return path.read_text(encoding="latin-1")

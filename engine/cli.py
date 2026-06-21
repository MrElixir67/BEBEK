import asyncio
import json
import logging
import os
import shutil
import sys
import warnings
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)

if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    # Playwright needs ProactorEventLoop for subprocess on Windows
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

warnings.filterwarnings("ignore", message="The garbage collector is trying to clean up non-checked-in connection")
warnings.filterwarnings("ignore", category=ResourceWarning, message=".*unclosed.*")
warnings.filterwarnings("ignore", category=RuntimeWarning, message=".*Event loop is closed.*")
# Suppress BaseSubprocessTransport.__del__ error during event loop shutdown
try:
    import asyncio.base_subprocess
    _orig_del = asyncio.base_subprocess.BaseSubprocessTransport.__del__
    def _safe_del(self):
        try:
            _orig_del(self)
        except Exception:
            pass
    asyncio.base_subprocess.BaseSubprocessTransport.__del__ = _safe_del
except Exception:
    pass

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeRemainingColumn

from engine.config import Settings, settings
from engine.core.validation.models import StageResult

app = typer.Typer(help="BEBEK - Basmi Ekosistem Bandar Elektronik Kriminal")
console = Console()
settings = Settings()

# Session cache for forensic extraction (avoids re-fetching HTML)
_forensics_cache: dict[str, dict | None] = {}
_raw_html_cache: dict[str, str | None] = {}

def _html_for_evidence(url: str, use_playwright: bool = False) -> str | None:
    """Fetch & cache page HTML for evidence storage."""
    if url in _raw_html_cache:
        return _raw_html_cache[url]
    try:
        html = _fetch_html_simple(url)
        if not html and use_playwright:
            from engine.core.evidence.forensic_fetch import fetch_rendered_html_sync
            html = fetch_rendered_html_sync(url)
        _raw_html_cache[url] = html
        return html
    except Exception:
        _raw_html_cache[url] = None
        return None


def _fetch_forensics_data(url: str, use_playwright: bool = False) -> dict | None:
    """Fetch a page and run extraction once. Returns data dict or None.
    
    Always tries httpx first (fast, fails fast on NXDOMAIN).
    Playwright fallback only for JUDOL single URLs where JS rendering may matter.
    Results cached per URL so re-display is free.
    """
    if url in _forensics_cache:
        return _forensics_cache[url]
    try:
        from engine.core.evidence.extractor import extract_all
        html = _html_for_evidence(url, use_playwright=use_playwright)
        if html:
            data = extract_all(html)
            has_data = any(v for v in data.values() if isinstance(v, (list, dict)) and v)
            _forensics_cache[url] = data if has_data else None
            return _forensics_cache[url]
    except Exception:
        pass
    _forensics_cache[url] = None
    return None


@app.command()
def scan(
    url: str | None = typer.Option(None, "--url", help="Single URL to scan"),
    file: Path | None = typer.Option(None, "--file", "-f", help="File containing URLs"),
    quick: bool = typer.Option(False, "--quick", "-q", help="Skip network stages (faster)"),
    concurrent: int = typer.Option(10, "--concurrent", "-c", help="Max concurrent scans"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show per-stage breakdown"),
    dry_run: bool = typer.Option(False, "--dry-run", "-n", help="Skip saving to database"),
    sqlite: bool = typer.Option(False, "--sqlite", help="Use SQLite instead of PostgreSQL (for local dev)"),
    publish: bool = typer.Option(False, "--publish", help="Auto-publish to public SEO pages (gambling only)"),
    report: bool = typer.Option(False, "--report", "-r", help="Show detailed forensic report"),
    force: bool = typer.Option(False, "--force", "-F", help="Re-scan even if URL already exists in DB"),
    force_publish: bool = typer.Option(False, "--force-publish", help="Force publish regardless of threshold"),
):
    """Scan URL(s) through the validation engine.

    Results auto-save to database (use --dry-run to skip).
    Duplicate URLs are skipped unless --force is used.
    """
    from engine.core.ingest.loader import load_urls
    from engine.core.ingest.normalizer import extract_domain
    from engine.core.validation.engine import ValidationEngine

    if sqlite:
        import os as _os
        _os.environ["BEBEK_DATABASE_URL"] = "sqlite+aiosqlite:///bebek.db"
        _os.environ["BEBEK_DATABASE_URL_SYNC"] = "sqlite:///bebek.db"

    url = url.strip("\ufeff").strip() if url else None
    urls = load_urls(url=url, file_path=file)
    if not urls:
        console.print("[red]No URLs provided. Use --url or --file.[/red]")
        raise typer.Exit(1)

    # ── Database setup ──
    db_ok = False
    if not dry_run:
        try:
            from engine.storage.database import init_db_sync
            init_db_sync()
            db_ok = True
        except Exception as e:
            console.print(f"[yellow]Database unavailable — running in dry-run mode: {e}[/yellow]")
            dry_run = True

    # ── Duplicate check ──
    if db_ok and not force:
        filtered = []
        try:
            from engine.storage.database import sync_session
            from engine.storage.models import Domain
            with sync_session() as session:
                for u in urls:
                    existing = session.query(Domain).filter(Domain.url == u).first()
                    if existing:
                        label = "[green]JUDOL[/green]" if existing.status == "gambling" else "[red]BUKAN[/red]"
                        console.print(f"  [dim]⏭ {u}[/dim] — already scanned as {label} ({existing.confidence_score:.0%}). Use --force to rescan.")
                    else:
                        filtered.append(u)
            urls = filtered
            if not urls:
                console.print("[yellow]All URLs already exist in DB. Nothing to scan.[/yellow]")
                return
        except Exception:
            pass  # if DB query fails, proceed with all URLs

    async def _run_all():
        engine = ValidationEngine()
        if len(urls) == 1 and url:
            result = await engine.run_async(url, quick=quick)
            if result.status.value == "GAMBLING":
                try:
                    from engine.core.safeguard.whitelist import whitelist
                    from engine.core.validation.models import ValidationStatus
                    domain_name = extract_domain(url)
                    if whitelist.is_legitimate(domain_name):
                        result.confidence = 0.0
                        object.__setattr__(result, 'status', ValidationStatus.NOT_GAMBLING)
                        logger.info("Domain %s whitelisted — overriding to NOT_GAMBLING", domain_name)
                except Exception as e:
                    logger.debug("Whitelist check failed: %s", e)
            _move_screenshots_to_verdict([result])
            return [result]
        mode = "quick" if quick else "full"
        console.print(f"[bold]Scanning {len(urls)} URLs ({mode} mode, {concurrent} concurrent)...[/bold]")
        with Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TimeRemainingColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Scanning...", total=len(urls))
            results = await engine.run_batch(urls, quick=quick, max_concurrent=concurrent)
            progress.update(task, completed=len(urls))
            for r in results:
                if r.status.value == "GAMBLING":
                    try:
                        from engine.core.safeguard.whitelist import whitelist
                        from engine.core.validation.models import ValidationStatus
                        domain_name = extract_domain(r.url)
                        if whitelist.is_legitimate(domain_name):
                            r.confidence = 0.0
                            object.__setattr__(r, 'status', ValidationStatus.NOT_GAMBLING)
                            logger.info("Domain %s whitelisted — overriding to NOT_GAMBLING", domain_name)
                    except Exception:
                        pass
        _move_screenshots_to_verdict(results)
        try:
            from engine.core.validation.browser import BrowserManager
            bm = BrowserManager()
            if bm._browser:
                await bm.close()
            import gc; gc.collect()
        except Exception:
            pass
        return results

    results = asyncio.run(_run_all())
    is_single = len(results) == 1

    for r in results:
        use_pw = is_single and r.status.value == "GAMBLING"
        _fetch_forensics_data(r.url, use_playwright=use_pw)
        # Also cache raw HTML for evidence saving
        _html_for_evidence(r.url, use_playwright=use_pw)

    for r in results:
        fe_data = _forensics_cache.get(r.url)
        single_url = url if is_single else None
        _print_scan_result(r, fe_data, verbose, report, single_url)

        # ── Auto-save to DB ──
        if not dry_run and db_ok:
            try:
                stages_data = [
                    {"stage": s.stage, "name": s.name, "score": s.score, "details": s.details}
                    for s in r.stages
                ]
                status_str = "gambling" if r.status.value == "GAMBLING" else "not_gambling"
                fe_json = json.dumps(fe_data, default=str) if fe_data else None
                stages_json = json.dumps(stages_data, default=str)


                from sqlalchemy import select

                from engine.config import settings
                from engine.core.evidence.custody import add_entry as custody_add
                from engine.core.evidence.custody import sanitize_domain
                from engine.storage.database import async_session
                from engine.storage.models import Domain, ForensicEvidence
                from engine.storage.repositories import EvidenceRepo, ForensicEvidenceRepo

                async def _save():
                    async with async_session() as session:
                        stmt = select(Domain).where(Domain.url == r.url)
                        existing = (await session.execute(stmt)).scalar_one_or_none()
                        if existing:
                            existing.status = status_str
                            existing.confidence_score = r.confidence
                            existing.stages_result = stages_json
                            existing.forensics = fe_json
                            existing.processed_at = datetime.now(UTC)
                            await session.commit()
                            domain_id = existing.id
                            console.print(f"  [green]✓ Updated domain #{domain_id}[/green]")
                        else:
                            new_domain = Domain(
                                url=r.url,
                                status=status_str,
                                confidence_score=r.confidence,
                                stages_result=stages_json,
                                forensics=fe_json,
                                processed_at=datetime.now(UTC),
                            )
                            session.add(new_domain)
                            await session.commit()
                            await session.refresh(new_domain)
                            domain_id = new_domain.id
                            console.print(f"  [green]✓ Inserted domain #{domain_id}[/green]")

                        # Save screenshot evidence (from Stage 6)
                        stage6 = next((s for s in r.stages if s.stage == 6), None)
                        if stage6 and stage6.score >= 0.5 and stage6.details and stage6.details.startswith("{"):
                            try:
                                det = json.loads(stage6.details)
                                ev_path = det.get("evidence_path", "")
                                ev_sha = det.get("evidence_sha256", "")
                                if ev_path and ev_sha:
                                    from pathlib import Path as _Path
                                    try:
                                        rel_path = str(_Path(ev_path).relative_to(settings.DATA_DIR))
                                    except ValueError:
                                        rel_path = ev_path
                                    await EvidenceRepo.create(session, domain_id=domain_id,
                                        type_="screenshot", path=rel_path, sha256=ev_sha)
                                    logger.debug("Saved screenshot evidence for domain %d", domain_id)
                            except Exception:
                                pass

                        # Save forensic evidence + custody (JUDOL only)
                        if r.status.value == "GAMBLING" and fe_data:
                            fe_items = []
                            for bank in fe_data.get("bank_accounts", []):
                                fe_items.append(ForensicEvidence(domain_id=domain_id, evidence_type="bank_account",
                                    label=bank.get("bank", "UNKNOWN"), value=bank["number"],
                                    confidence=bank.get("confidence", 0.7), source="extractor"))
                            for phone in fe_data.get("phones", []):
                                fe_items.append(ForensicEvidence(domain_id=domain_id, evidence_type="whatsapp",
                                    label=phone.get("type", "phone"), value=phone["value"],
                                    confidence=phone.get("confidence", 0.7), source="extractor"))
                            for tg in fe_data.get("telegram", []):
                                fe_items.append(ForensicEvidence(domain_id=domain_id, evidence_type="telegram",
                                    label="telegram", value=tg["value"],
                                    confidence=tg.get("confidence", 0.9), source="extractor"))
                            for em in fe_data.get("emails", []):
                                fe_items.append(ForensicEvidence(domain_id=domain_id, evidence_type="email",
                                    label=em.get("label", "general"), value=em["value"],
                                    confidence=em.get("confidence", 0.9), source="extractor"))
                            for ew in fe_data.get("ewallets", []):
                                fe_items.append(ForensicEvidence(domain_id=domain_id, evidence_type="ewallet",
                                    label=ew.get("provider", "UNKNOWN"), value=ew["number"],
                                    confidence=ew.get("confidence", 0.8), source="extractor"))
                            if fe_items:
                                await ForensicEvidenceRepo.bulk_create(session, fe_items)
                                logger.debug("Saved %d forensic evidence records for domain %d", len(fe_items), domain_id)

                            # Save forensics JSON + chain of custody
                            domain_slug = sanitize_domain(r.url)
                            ev_dir = settings.DATA_DIR / "evidence" / domain_slug
                            ev_dir.mkdir(parents=True, exist_ok=True)
                            fe_path = f"forensics_{domain_slug}.json"
                            with open(ev_dir / fe_path, "w", encoding="utf-8") as f:
                                json.dump(fe_data, f, indent=2, default=str)
                            custody_add(domain_slug, fe_path, "forensics_extraction")

                            # Save raw HTML sebagai bukti ("kode")
                            raw = _raw_html_cache.get(r.url)
                            if raw:
                                html_path = f"page_{domain_slug}.html"
                                with open(ev_dir / html_path, "w", encoding="utf-8") as f:
                                    f.write(raw)
                                custody_add(domain_slug, html_path, "page_source")

                asyncio.run(_save())
            except Exception as e:
                console.print(f"  [red]Save failed: {e}[/red]")

        # ── Auto-append to URL list ──
        if not dry_run:
            try:
                urls_dir = settings.DATA_DIR / "urls"
                urls_dir.mkdir(parents=True, exist_ok=True)
                if r.status.value == "GAMBLING":
                    gambling_file = urls_dir / "gambling.txt"
                    if not gambling_file.exists() or r.url not in gambling_file.read_text(encoding="utf-8"):
                        with open(gambling_file, "a", encoding="utf-8") as f:
                            f.write(f"{r.url}\n")
                        logger.debug("Appended %s to gambling.txt", r.url)
                elif r.status.value == "NOT_GAMBLING" and r.confidence >= 0.90:
                    safe_file = urls_dir / "safe.txt"
                    if not safe_file.exists() or r.url not in safe_file.read_text(encoding="utf-8"):
                        with open(safe_file, "a", encoding="utf-8") as f:
                            f.write(f"{r.url}\n")
                        logger.debug("Appended %s to safe.txt", r.url)
            except Exception as e:
                logger.debug("Failed to append to URL list: %s", e)

        # ── Publish ──
        if publish or force_publish:
            if r.status.value == "GAMBLING":
                console.print("\n[bold yellow]▌ Auto-Publish[/bold yellow]")
                try:
                    from engine.core.seo.publisher import publish_domain
                    stages_data = [
                        {"stage": s.stage, "name": s.name, "score": s.score, "details": s.details}
                        for s in r.stages
                    ]
                    pr = publish_domain(
                        url=r.url,
                        confidence=r.confidence,
                        status="gambling",
                        stages_data=stages_data,
                        force=force_publish,
                    )
                    if pr.published:
                        color = "green" if pr.tier == "auto" else "yellow"
                        label = "Auto" if pr.tier == "auto" else "Tier 2" if pr.tier == "tier2" else "Force"
                        console.print(f"  [{color}]✓ Published ({label})[/{color}] — slug: {pr.slug}")
                    else:
                        console.print(f"  [dim]Not published: {pr.reason}[/dim]")
                except Exception as e:
                    console.print(f"  [red]Publish failed: {e}[/red]")
            else:
                console.print("  [dim]Skipping publish — status NOT_GAMBLING[/dim]")

    gambling = sum(1 for r in results if r.status.value == "GAMBLING")
    not_gambling = sum(1 for r in results if r.status.value == "NOT_GAMBLING")
    console.print(f"\n[bold]Summary:[/] {len(results)} URLs | [green]{gambling} JUDOL[/] | "
                  f"[red]{not_gambling} BUKAN[/]")


def _print_scan_result(r, forensic_data: dict | None = None, verbose: bool = False,
                       show_report: bool = False, single_url: str | None = None):
    """Print formatted scan result: header, stage table, evidence, forensics."""
    from rich.panel import Panel
    from rich.table import Table

    status_color = "red" if r.status.value == "NOT_GAMBLING" else "green"
    label = f"JUDOL ({r.confidence:.0%})" if r.status.value == "GAMBLING" else f"BUKAN  ({r.confidence:.0%})"
    console.print(f"\n[{status_color}]━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[/]")
    console.print(f"[{status_color}]  {label}[/]  {r.url}")
    console.print(f"[{status_color}]━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[/]")

    stage_weights = {0: 0.0, 1: 0.12, 2: 0.08, 3: 0.20, 4: 0.14, 5: 0.20, 6: 0.20, 7: 0.15}

    t = Table(show_header=True, header_style="bold", box=None, padding=(0, 1))
    t.add_column("#", style="dim", width=2)
    t.add_column("Stage", width=22)
    t.add_column("Score", justify="right", width=6)
    t.add_column("Signals", width=60, no_wrap=False)

    screenshot_path = None
    gambling_count = 0
    not_gambling_count = 0
    skipped_count = 0

    for s in r.stages:
        if s.stage == 0:
            continue

        sg = s.score
        skip_tag = s.result == StageResult.SKIP

        if skip_tag:
            skipped_count += 1
        elif sg >= 0.50:
            gambling_count += 1
        else:
            not_gambling_count += 1

        if skip_tag:
            score_str = "[dim]SKIP[/dim]"
        elif sg >= 0.80:
            score_str = f"[green]{sg:.0%}[/green]"
        elif sg >= 0.50:
            score_str = f"[yellow]{sg:.0%}[/yellow]"
        else:
            score_str = f"[red]{sg:.0%}[/red]"

        sig = ""
        if s.details:
            if s.details.startswith("{"):
                try:
                    parsed = json.loads(s.details)
                    lbl = parsed.get("label", "")
                    sc = parsed.get("score", "")
                    ev_path = parsed.get("evidence_path", "")
                    if lbl:
                        sig = f"{lbl} ({sc:.0%})" if isinstance(sc, (int, float)) else lbl
                    if ev_path:
                        screenshot_path = ev_path
                        sig += f" [dim]📷 {Path(ev_path).name}[/dim]"
                except Exception:
                    sig = s.details[:70].replace("\n", " ")
            else:
                sig = s.details[:70].replace("\n", " ")
                if len(s.details) > 70:
                    sig += ".."

        t.add_row(str(s.stage), s.name, score_str, sig)

    console.print()
    console.print(t)
    console.print("  [dim]──[/dim]")
    console.print(f"  [green]✓ {gambling_count}[/] [dim]|[/] [red]✗ {not_gambling_count}[/] [dim]|[/] [dim]~ {skipped_count} skip[/] [dim]|[/] [bold]final: {r.confidence:.0%}[/bold]")

    if screenshot_path:
        try:
            rel = Path(screenshot_path).relative_to(Path.cwd())
            display_path = str(rel)
        except Exception:
            display_path = screenshot_path
        console.print(f"  [dim]📸 Screenshot: {display_path}[/dim]")

    # ── Forensic evidence summary (inline, all verdicts) ──
    if forensic_data:
        parts = []
        banks = forensic_data.get("bank_accounts", [])
        phones = forensic_data.get("phones", [])
        telegrams = forensic_data.get("telegram", [])
        emails = forensic_data.get("emails", [])
        ewallets = forensic_data.get("ewallets", [])
        qris = forensic_data.get("qris", [])
        if banks:
            parts.append(f"[cyan]{len(banks)} bank[/cyan]")
        if phones:
            parts.append(f"[cyan]{len(phones)} WA/phone[/cyan]")
        if telegrams:
            parts.append(f"[cyan]{len(telegrams)} Telegram[/cyan]")
        if emails:
            parts.append(f"[cyan]{len(emails)} email[/cyan]")
        if ewallets:
            parts.append(f"[cyan]{len(ewallets)} ewallet[/cyan]")
        if qris:
            parts.append("[cyan]QRIS[/cyan]")
        if parts:
            console.print(f"  [dim]🔍 Evidence: {', '.join(parts)}[/dim]")

    if verbose:
        console.print()
        console.print(Panel(
            _stage_detail_text(r, stage_weights),
            title="[dim]Stage Details[/dim]",
            border_style="dim"
        ))

    if single_url and show_report:
        _print_forensic_report(r, single_url)


def _stage_detail_text(r, stage_weights: dict) -> str:
    """Build per-stage detail lines for verbose mode."""
    lines = []
    for s in r.stages:
        if s.stage == 0:
            continue
        w = stage_weights.get(s.stage, 0)
        skip_tag = s.result == StageResult.SKIP
        score_str = f"{s.score:.0%}" if not skip_tag else "SKIP"
        sig = s.details[:80].replace("\n", " ") if s.details else "-"
        lines.append(f"  {s.name:20s} {score_str:>4}  (w:{w:.0%})  {sig}")
    total_skipped = sum(1 for s in r.stages if s.result == StageResult.SKIP)
    active_count = len([s for s in r.stages if s.stage > 0 and s.result != StageResult.SKIP])
    if total_skipped > 0:
        lines.append(f"  ({total_skipped} skipped, weight redistributed to {active_count} active stages)")
    return "\n".join(lines)


def _move_screenshots_to_verdict(results: list) -> None:
    """Move screenshots from pending/ to screenshots/{gambling|safe}/{date}/."""
    for r in results:
        verdict = "gambling" if r.status.value == "GAMBLING" else "safe"
        for s in r.stages:
            if s.stage == 6 and s.details:
                try:
                    det = json.loads(s.details)
                    ev_path = det.get("evidence_path", "")
                    if ev_path and "pending" in ev_path:
                        src = Path(ev_path)
                        if src.exists():
                            dst_dir = settings.DATA_DIR / "screenshots" / verdict / src.parent.name
                            dst_dir.mkdir(parents=True, exist_ok=True)
                            dst = dst_dir / src.name
                            if not dst.exists():
                                shutil.move(str(src), str(dst))
                                logger.debug("Moved screenshot %s -> %s", src.name, verdict)
                            det["evidence_path"] = str(dst)
                            s.details = json.dumps(det)
                except Exception:
                    pass


def _print_forensic_report(r, url: str):
    """Print short forensic report."""
    from engine.core.ingest.normalizer import extract_domain
    domain_name = extract_domain(r.url)
    stages_data = [
        {"stage": s.stage, "name": s.name, "score": s.score, "details": s.details}
        for s in r.stages
    ]
    sanitized = _sanitize_stages(stages_data)
    from engine.core.reporting.report_template import generate_report as gen_report
    try:
        text = gen_report(r.url, domain_name, r.confidence, sanitized)
        console.print("\n[dim]━━━ Forensic Report ━━━[/dim]")
        console.print(text)
    except Exception as e:
        console.print(f"[red]  Report failed: {e}[/red]")


def _print_forensics_extraction(url: str):
    """Extract and display forensic evidence from page — uses session cache."""
    console.print("\n[bold cyan]▸ Forensics[/bold cyan]")
    data = _fetch_forensics_data(url, use_playwright=True)
    if data:
        _show_forensics(data)
    else:
        console.print("  [yellow]No forensic evidence found on page.[/yellow]")


def _sanitize_stages(stages: list[dict]) -> list[dict]:
    """Remove sensitive paths and truncate details before sending to AI."""
    sanitized = []
    for s in stages:
        details = s.get("details", "")
        if s.get("stage") == 6 and details:
            try:
                parsed = json.loads(details)
                if isinstance(parsed, dict):
                    clean = dict(parsed)
                    if "evidence_path" in clean:
                        clean["evidence_path"] = "screenshot.jpg"
                    if "evidence_sha256" in clean and len(clean.get("evidence_sha256", "")) == 7:
                        clean["evidence_sha256"] = clean["evidence_sha256"] + " (truncated, full hash in evidence chain)"
                    details = json.dumps(clean)
            except (json.JSONDecodeError, TypeError):
                details = details[:200]
        sanitized.append({"stage": s["stage"], "name": s["name"], "score": s["score"], "details": details})
    return sanitized


def _fetch_html_simple(url: str) -> str | None:
    """Fetch page HTML for forensics — simple httpx, no JS rendering."""
    try:
        import httpx
        resp = httpx.get(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }, follow_redirects=True, timeout=10, verify=False)
        if resp.status_code == 200:
            return resp.text
    except Exception:
        pass
    return None


def _show_forensics(fe_data: dict):
    """Display forensic evidence extraction results in rich format."""
    from rich.panel import Panel
    from rich.table import Table

    banks = fe_data.get("bank_accounts", [])
    phones = fe_data.get("phones", [])
    telegrams = fe_data.get("telegram", [])
    emails = fe_data.get("emails", [])
    ewallets = fe_data.get("ewallets", [])
    qris = fe_data.get("qris", [])
    deposit = fe_data.get("deposit_info", {})

    if not any([banks, phones, telegrams, emails, ewallets, qris]):
        return

    if banks:
        t = Table(title=None, show_header=True, header_style="bold cyan")
        t.add_column("Bank", style="cyan")
        t.add_column("Account Number", style="white")
        t.add_column("A/N", style="dim")
        for b in banks:
            an = b.get("account_name", "") or ""
            t.add_row(b.get("bank", "?"), b.get("number", "?"), an)
        console.print(Panel(t, title="[bold]Bank Accounts[/bold]"))

    if phones:
        t = Table(title=None, show_header=True, header_style="bold cyan")
        t.add_column("Type", style="cyan")
        t.add_column("Number", style="white")
        for p in phones:
            t.add_row(p.get("type", "phone"), p.get("value", ""))
        console.print(Panel(t, title="[bold]Phone / WhatsApp[/bold]"))

    if telegrams:
        t = Table(title=None, show_header=True, header_style="bold cyan")
        t.add_column("Username", style="white")
        for tg in telegrams:
            t.add_row(tg.get("value", ""))
        console.print(Panel(t, title="[bold]Telegram[/bold]"))

    if emails:
        t = Table(title=None, show_header=True, header_style="bold cyan")
        t.add_column("Email", style="white")
        t.add_column("Label", style="dim")
        for e in emails:
            t.add_row(e.get("value", ""), e.get("label", ""))
        console.print(Panel(t, title="[bold]Emails[/bold]"))

    if ewallets:
        t = Table(title=None, show_header=True, header_style="bold cyan")
        t.add_column("Provider", style="cyan")
        t.add_column("Account", style="white")
        for ew in ewallets:
            t.add_row(ew.get("provider", "?"), ew.get("number", ""))
        console.print(Panel(t, title="[bold]E-Wallets[/bold]"))

    if qris:
        console.print(Panel("[yellow]QRIS payment detected[/yellow]", title="[bold]QRIS[/bold]"))

    if deposit:
        parts = []
        if deposit.get("min_deposit"):
            parts.append(f"Min deposit: [green]Rp{deposit['min_deposit']:,}[/green]")
        if deposit.get("max_deposit"):
            parts.append(f"Max deposit: [green]Rp{deposit['max_deposit']:,}[/green]")
        if deposit.get("min_withdraw"):
            parts.append(f"Min withdraw: [green]Rp{deposit['min_withdraw']:,}[/green]")
        if deposit.get("payment_methods"):
            parts.append(f"Methods: [cyan]{', '.join(deposit['payment_methods'])}[/cyan]")
        if parts:
            console.print(Panel("\n".join(parts), title="[bold]Deposit Info[/bold]"))


@app.command()
def report(
    url: str = typer.Option(..., "--url", help="Validated URL to report"),
    channel: str = typer.Option("all", "--channel", help="Channel (all, registrar, hosting, cf, gsb)"),
    ai: bool = typer.Option(False, "--ai", help="Generate AI-powered forensic report"),
):
    """Execute multi-vector takedown on a validated URL."""
    from engine.core.ingest.normalizer import extract_domain
    from engine.core.reporting.takedown import TakedownEngine, TakedownStatus

    domain = extract_domain(url)

    if ai:
        _generate_report(url, domain)
        return

    engine = TakedownEngine()
    result = engine.execute(domain)

    console.print(f"[bold]Takedown report for {domain}[/bold]")
    for ch, status in result.channels.items():
        color = "green" if status == TakedownStatus.REPORTED else "red"
        console.print(f"  [{color}]#[/] {ch}: {status.value}")
    if result.notes:
        for note in result.notes:
            console.print(f"  [dim]{note}[/dim]")
    console.print("[green]Done. Use --channel to target specific channels.[/green]")


def _generate_report(url: str, domain: str) -> None:
    """Run validation, then generate template-based forensic report."""
    import asyncio

    from engine.core.validation.engine import ValidationEngine

    console.print(f"[bold]Scanning {url} for forensic report...[/bold]")
    result = asyncio.run(ValidationEngine().run_async(url))

    stages_data = [
        {
            "stage": s.stage,
            "name": s.name,
            "score": s.score,
            "details": s.details,
        }
        for s in result.stages
    ]

    console.print(f"[bold]Generating forensic report for {domain}...[/bold]")
    from engine.core.reporting.report_template import generate_report
    report_text = generate_report(url, domain, result.confidence, stages_data)

    console.print()
    console.print(report_text)
    console.print()
    console.print("[green]AI forensic report generated above.[/green]")


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host", help="Bind address"),
    port: int = typer.Option(8000, "--port", "-p", help="Bind port"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload"),
    sqlite: bool = typer.Option(False, "--sqlite", help="Use SQLite instead of PostgreSQL"),
    workers: int = typer.Option(1, "--workers", "-w", help="Number of worker processes (0=auto, 1=dev)"),
):
    """Start the FastAPI web server.

    Use --workers auto to use all CPU cores.
    Use --sqlite for local development without PostgreSQL.
    """
    if sqlite:
        import os
        os.environ["BEBEK_DATABASE_URL"] = "sqlite+aiosqlite:///bebek.db"
        os.environ["BEBEK_DATABASE_URL_SYNC"] = "sqlite:///bebek.db"

    if workers == 0:
        import os as _os
        workers = _os.cpu_count() or 2

    console.print(f"[green]BEBEK API server starting on http://{host}:{port}[/green]")
    console.print(f"[dim]Workers: {workers} | SQLite: {sqlite}[/dim]")
    import uvicorn
    loop_arg = "engine._loop:proactor_loop_factory" if sys.platform == "win32" else "auto"
    uvicorn.run(
        "engine.api.app:app",
        host=host, port=port,
        reload=reload,
        loop=loop_arg,
        workers=workers if not reload else 1,
    )



db_app = typer.Typer(help="Database management commands")
app.add_typer(db_app, name="db")


@db_app.command()
def init(
    sqlite: bool = typer.Option(False, "--sqlite", help="Use SQLite instead of PostgreSQL (for local dev)"),
):
    """Create database tables."""
    from engine.storage.database import init_db_sync
    console.print("[bold]Initializing database...[/bold]")
    try:
        if sqlite:
            init_db_sync(sqlite_path="bebek.db")
            console.print("[green]SQLite database created (bebek.db).[/green]")
        else:
            init_db_sync()
            console.print("[green]Database tables created in PostgreSQL.[/green]")
    except Exception as e:
        console.print(f"[red]Failed: {e}[/red]")
        console.print("[yellow]Tip: Start PostgreSQL via 'docker compose up -d db' or use --sqlite flag.[/yellow]")
        raise typer.Exit(1)


ml_app = typer.Typer(help="Local ML model management commands")
app.add_typer(ml_app, name="ml")


@ml_app.command()
def train(
    csv: str = typer.Option("", "--csv", "-c", help="Path to training data CSV (default: data/training/gambling_samples.csv)"),
):
    """Train the local ML classifier model."""
    from engine.core.validation.ml_classifier import GamblingClassifier
    clf = GamblingClassifier()
    csv_path = csv if csv else None
    console.print("[bold]Training ML classifier...[/bold]")
    try:
        result = clf.train(csv_path=csv_path)
        console.print("[green]Training complete![/green]")
        console.print(f"  Samples: {result['samples']}")
        console.print(f"  Gambling: {result['gambling']}")
        console.print(f"  Not gambling: {result['not_gambling']}")
        console.print(f"  Accuracy: {result['accuracy']:.1%}")
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"[red]Training failed: {e}[/red]")
        raise typer.Exit(1)


@ml_app.command()
def train_visual(
    gambling_dir: str = typer.Option(
        "", "--gambling", "-g", help="Folder with gambling screenshots (default: data/training/screenshots/gambling)"
    ),
    not_gambling_dir: str = typer.Option(
        "", "--not-gambling", "-n", help="Folder with NOT gambling screenshots (default: data/training/screenshots/not_gambling)"
    ),
):
    """Train the visual classifier from screenshot folders."""
    from engine.config import settings
    base = settings.DATA_DIR / "training" / "screenshots"
    g_dir = Path(gambling_dir) if gambling_dir else base / "gambling"
    n_dir = Path(not_gambling_dir) if not_gambling_dir else base / "not_gambling"
    from engine.core.validation.visual_classifier import VisualClassifier
    clf = VisualClassifier()
    console.print("[bold]Training visual classifier from screenshots...[/bold]")
    try:
        result = clf.train(g_dir, n_dir)
        console.print("[green]Training complete![/green]")
        console.print(f"  Gambling screenshots: {result['gambling']}")
        console.print(f"  Not gambling screenshots: {result['not_gambling']}")
        console.print(f"  Failed to process: {result['errors']}")
        console.print(f"  Total used for training: {result['samples']}")
        console.print(f"  Accuracy: {result['accuracy']:.1%}")
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"[red]Training failed: {e}[/red]")
        raise typer.Exit(1)


# ── Forensics commands ─────────────────────────────────────────────
fe_app = typer.Typer(help="Forensic evidence extraction and chain of custody")
app.add_typer(fe_app, name="forensics")


@fe_app.command()
def extract(
    domain_id: int = typer.Option(..., "--domain-id", "-d", help="Domain ID to extract from"),
    html_path: str = typer.Option("", "--html", "-h", help="Path to HTML file (overrides DB lookup)"),
):
    """Extract forensic evidence (bank accounts, phones, etc.) from HTML."""
    if html_path:
        with open(html_path, encoding="utf-8") as f:
            html = f.read()
    else:
        from engine.storage.database import sync_session
        from engine.storage.models import Domain
        with sync_session() as session:
            domain = session.get(Domain, domain_id)
            if not domain:
                console.print("[red]Domain not found[/red]")
                raise typer.Exit(1)
            if not domain.forensics:
                console.print("[yellow]No forensics data stored. Re-scan the domain or provide --html.[/yellow]")
            else:
                import json
                data = json.loads(domain.forensics)
                console.print(json.dumps(data, indent=2))
            return

    from engine.core.evidence.extractor import extract_all
    data = extract_all(html)
    console.print(json.dumps(data, indent=2))


@fe_app.command()
def verify(
    domain_id: int = typer.Option(..., "--domain-id", "-d", help="Domain ID"),
):
    """Verify chain of custody integrity for domain evidence."""
    from engine.core.evidence.custody import sanitize_domain, verify_chain
    from engine.storage.database import sync_session
    from engine.storage.models import Domain
    domain_slug = str(domain_id)
    with sync_session() as session:
        domain = session.get(Domain, domain_id)
        if domain:
            domain_slug = sanitize_domain(domain.url)
    result = verify_chain(domain_slug)
    if result["verified"]:
        console.print(f"[green]Chain verified[/green] — {result['total_entries']} entries, no mismatches.")
    else:
        console.print(f"[red]Chain BROKEN[/red] — {len(result['mismatches'])} mismatches found.")
        for m in result["mismatches"]:
            console.print(f"  Sequence {m['sequence']} ({m['filename']}): [red]{m['error']}[/red]")


@fe_app.command()
def bundle(
    domain_id: int = typer.Option(..., "--domain-id", "-d", help="Domain ID"),
    output: str = typer.Option("", "--output", "-o", help="Output directory"),
):
    """Bundle all evidence into a portable zip archive."""
    from engine.core.evidence.bundler import bundle as bundle_evidence
    from engine.core.evidence.custody import sanitize_domain
    from engine.storage.database import sync_session
    from engine.storage.models import Domain
    domain_slug = str(domain_id)
    with sync_session() as session:
        domain = session.get(Domain, domain_id)
        if domain:
            domain_slug = sanitize_domain(domain.url)
    result = bundle_evidence(domain_slug, output_dir=output or None)
    console.print("[green]Bundle created[/green]")
    console.print(f"  Path: {result['bundle_path']}")
    console.print(f"  SHA256: {result['sha256']}")
    console.print(f"  Size: {result['size_bytes']:,} bytes")
    console.print(f"  Entries: {result['entry_count']}")


# ── Operator commands ──────────────────────────────────────────────
op_app = typer.Typer(help="Operator clustering and intelligence")
app.add_typer(op_app, name="operator")


@op_app.command()
def list(
    min_domains: int = typer.Option(1, "--min-domains", "-m", help="Minimum linked domains"),
):
    """List all clustered operators."""
    from engine.core.intelligence.operator_cluster import list_operators
    ops = asyncio.run(list_operators(min_domains=min_domains))
    if not ops:
        console.print("[yellow]No operators found. Scan domains first.[/yellow]")
        return
    for op in ops:
        console.print(f"[bold]Operator {op['id']}[/bold] — {op['domain_count']} domains")
        console.print(f"  Banks: {op['total_bank_accounts']}  Phones: {op['total_phones']}")
        console.print(f"  First seen: {op['first_seen']}")


@op_app.command()
def show(
    operator_id: int = typer.Option(..., "--operator-id", "-o", help="Operator ID"),
):
    """Show full operator details."""
    from engine.core.intelligence.operator_cluster import get_operator_summary
    summary = asyncio.run(get_operator_summary(operator_id))
    if "error" in summary:
        console.print(f"[red]{summary['error']}[/red]")
        raise typer.Exit(1)
    console.print(f"[bold]Operator #{summary['id']}[/bold]")
    console.print(f"  Fingerprint: {summary.get('fingerprint', 'N/A')}")
    console.print(f"  Domains: {summary['domain_count']}")
    if summary.get("shared_banks"):
        console.print(f"  Banks: {', '.join(summary['shared_banks'])}")
    if summary.get("shared_phones"):
        console.print(f"  Phones: {', '.join(summary['shared_phones'])}")
    console.print("\n  [bold]Linked Domains:[/bold]")
    for d in summary.get("domains", []):
        color = "green" if d["status"] == "gambling" else "yellow"
        console.print(f"    [{color}]#{d['id']}[/] {d['url']} ({d['confidence']:.0%})")


# ── Data commands ───────────────────────────────────────────────
data_app = typer.Typer(help="Training data collection & management")
app.add_typer(data_app, name="data")


@data_app.command()
def collect(
    force: bool = typer.Option(False, "--force", "-F", help="Re-collect even if already in CSV"),
    concurrent: int = typer.Option(5, "--concurrent", "-c", help="Max concurrent scans"),
):
    """Collect training data from URL lists, then train ML models.

    Reads gambling URLs from root url-gambling.txt + data/urls/gambling.txt,
    plus built-in safe URLs. Scans each, saves to CSV + screenshots,
    then automatically trains both ML models.
    """
    import asyncio
    import csv
    import json
    from datetime import UTC, datetime
    from pathlib import Path

    from engine.config import settings
    from engine.core.ingest.normalizer import extract_domain
    from engine.core.validation.engine import ValidationEngine

    D = settings.DATA_DIR
    TRAINING_CSV = D / "training" / "gambling_samples.csv"
    SCREENSHOTS_GAMBLING = D / "training" / "screenshots" / "gambling"
    SCREENSHOTS_NOT_GAMBLING = D / "training" / "screenshots" / "not_gambling"

    # ── Collect gambling URLs ──
    gambling_urls: set[str] = set()

    root_file = settings.PROJECT_ROOT / "url-gambling.txt"
    if root_file.exists():
        for line in root_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            url = line.lstrip("- ").strip()
            if url.startswith("http"):
                gambling_urls.add(url)

    data_gambling = D / "urls" / "gambling.txt"
    if data_gambling.exists():
        for line in data_gambling.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("http"):
                gambling_urls.add(line)

    if not gambling_urls:
        console.print("[red]No gambling URLs found.[/red]")
        raise typer.Exit(1)

    console.print(f"[bold]Found {len(gambling_urls)} unique gambling URLs[/bold]")

    # ── Safe URLs ──
    safe_urls = [
        "https://google.com", "https://youtube.com", "https://wikipedia.org",
        "https://tokopedia.com", "https://gojek.com", "https://traveloka.com",
        "https://bukalapak.com", "https://lazada.co.id", "https://detik.com",
        "https://kompas.com", "https://tiktok.com", "https://instagram.com",
        "https://facebook.com", "https://twitter.com", "https://linkedin.com",
        "https://github.com", "https://stackoverflow.com", "https://python.org",
        "https://reactjs.org", "https://nodejs.org",
    ]

    # ── Check existing CSV ──
    existing_urls: set[str] = set()
    if TRAINING_CSV.exists() and not force:
        with open(TRAINING_CSV, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                existing_urls.add(row.get("url", ""))

    to_collect_gambling = [u for u in gambling_urls if u not in existing_urls or force]
    to_collect_safe = [u for u in safe_urls if u not in existing_urls or force]

    if not to_collect_gambling and not to_collect_safe:
        console.print("[green]All URLs already collected! Training models...[/green]")
        _train_models(SCREENSHOTS_GAMBLING, SCREENSHOTS_NOT_GAMBLING)
        return

    console.print(f"[bold]To collect: {len(to_collect_gambling)} gambling + {len(to_collect_safe)} safe[/bold]")

    # ── Scan engine ──
    engine = ValidationEngine()

    async def _fetch_text_httpx(url: str) -> str:
        try:
            import httpx
            resp = httpx.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"}, follow_redirects=True, timeout=10)
            resp.raise_for_status()
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(resp.text, "lxml")
            for tag in soup(["script", "style", "meta", "head", "noscript"]):
                tag.decompose()
            return soup.get_text(separator=" ", strip=True)
        except Exception:
            return ""

    async def _process_gambling(url: str):
        try:
            result = await engine.run_async(url, quick=False)
            status = "gambling" if result.status.value == "GAMBLING" else "not_gambling"
            confidence = result.confidence

            # Get text from stage 3
            stage3 = next((s for s in result.stages if s.stage == 3), None)
            text = stage3.details if stage3 and stage3.details else ""

            # Get screenshot from stage 6
            screenshot_path: str | None = None
            stage6 = next((s for s in result.stages if s.stage == 6), None)
            if stage6 and stage6.details:
                try:
                    det = json.loads(stage6.details)
                    screenshot_path = det.get("evidence_path", "")
                except Exception:
                    pass

            # Detect NXDOMAIN
            is_nxdomain = False
            domain = extract_domain(url)
            import socket
            try:
                socket.getaddrinfo(domain, 80)
            except OSError as e:
                if e.winerror in (11001,) or e.args[0] in (8, -2):
                    is_nxdomain = True

            if is_nxdomain or not text:
                text = domain

            # Check for parked domain pages
            from engine.core.training.auto_label import _is_parked_page
            stage3 = next((s for s in result.stages if s.stage == 3), None)
            html_text = stage3.details if stage3 and stage3.details else ""
            if _is_parked_page(html_text):
                console.print(f"  [yellow]⚠[/yellow] {url[:55]:55s} → parked domain, skipped from training")
                return False

            TRAINING_CSV.parent.mkdir(parents=True, exist_ok=True)
            new_file = not TRAINING_CSV.exists()
            with open(TRAINING_CSV, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new_file:
                    w.writerow(["text", "label", "source", "confidence", "url", "scanned_at"])
                w.writerow([
                    text[:5000].strip(), 1, "url_only" if is_nxdomain else "auto",
                    round(confidence, 4), url, datetime.now(UTC).isoformat(),
                ])

            if screenshot_path and Path(screenshot_path).exists():
                from engine.core.training.auto_label import _is_blank_screenshot
                if _is_blank_screenshot(Path(screenshot_path)):
                    Path(screenshot_path).unlink(missing_ok=True)
                    console.print(f"  [yellow]⚠[/yellow] {url[:55]:55s} → blank screenshot, skipped")
                else:
                    SCREENSHOTS_GAMBLING.mkdir(parents=True, exist_ok=True)
                    src, dst = Path(screenshot_path), SCREENSHOTS_GAMBLING / Path(screenshot_path).name
                    if not dst.exists():
                        shutil.move(str(src), str(dst))

            marker = " NXDOMAIN" if is_nxdomain else ""
            console.print(f"  [green]✓[/green] {url[:55]:55s} → {status.upper():10s} ({confidence:.0%}){marker}")
            return True
        except Exception as e:
            console.print(f"  [red]✗[/red] {url[:55]:55s} → {str(e)[:50]}")
            return False

    async def _process_safe(url: str):
        try:
            text = await _fetch_text_httpx(url)
            if not text:
                text = extract_domain(url)

            # Check for parked domain pages
            from engine.core.training.auto_label import _is_parked_page
            if _is_parked_page(text):
                console.print(f"  [yellow]⚠[/yellow] {url[:55]:55s} → parked domain, skipped from training")
                return False

            TRAINING_CSV.parent.mkdir(parents=True, exist_ok=True)
            new_file = not TRAINING_CSV.exists()
            with open(TRAINING_CSV, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new_file:
                    w.writerow(["text", "label", "source", "confidence", "url", "scanned_at"])
                w.writerow([
                    text[:5000].strip(), 0, "whitelist", 1.0, url, datetime.now(UTC).isoformat(),
                ])

            # Screenshot for visual training (if available)
            engine2 = ValidationEngine()
            try:
                result = await engine2.run_async(url, quick=False)
                stage6 = next((s for s in result.stages if s.stage == 6), None)
                if stage6 and stage6.details:
                    det = json.loads(stage6.details)
                    sp = det.get("evidence_path", "")
                    if sp and Path(sp).exists():
                        from engine.core.training.auto_label import _is_blank_screenshot
                        if _is_blank_screenshot(Path(sp)):
                            Path(sp).unlink(missing_ok=True)
                        else:
                            SCREENSHOTS_NOT_GAMBLING.mkdir(parents=True, exist_ok=True)
                            src, dst = Path(sp), SCREENSHOTS_NOT_GAMBLING / Path(sp).name
                            if not dst.exists():
                                shutil.move(str(src), str(dst))
            except Exception:
                pass

            console.print(f"  [green]✓[/green] {url[:55]:55s} → NOT_GAMBLING (100%)")
            return True
        except Exception as e:
            console.print(f"  [yellow]⚠[/yellow] {url[:55]:55s} → {str(e)[:50]}")
            return False

    # ── Execute ──
    sem = asyncio.Semaphore(concurrent)

    async def _run():
        results = {"gambling": 0, "nxdomain": 0, "safe": 0, "failed": 0}

        async def _with_sem(url, is_gambling):
            async with sem:
                ok = await (_process_gambling(url) if is_gambling else _process_safe(url))
            return ok

        if to_collect_gambling:
            console.print("\n[bold]Scanning gambling URLs...[/bold]")
            tasks = [_with_sem(u, True) for u in to_collect_gambling]
            for ok in await asyncio.gather(*tasks):
                if ok:
                    results["gambling"] += 1

        if to_collect_safe:
            console.print("\n[bold]Scanning safe URLs...[/bold]")
            tasks = [_with_sem(u, False) for u in to_collect_safe]
            for ok in await asyncio.gather(*tasks):
                if ok:
                    results["safe"] += 1

        return results

    results = asyncio.run(_run())

    # ── Summary ──
    console.print("\n[bold]Collection Summary:[/bold]")
    console.print(f"  Gambling:     {results['gambling']}")
    console.print(f"  Not Gambling: {results['safe']}")
    console.print(f"  NXDOMAIN:     {results['nxdomain']}")

    # ── Train models ──
    _train_models(SCREENSHOTS_GAMBLING, SCREENSHOTS_NOT_GAMBLING)


def _train_models(gambling_dir: Path, not_gambling_dir: Path):
    """Train ML classifier + visual classifier."""
    console.print("\n[bold yellow]Training ML Classifier (Stage 5)...[/bold yellow]")
    try:
        from engine.core.validation.ml_classifier import GamblingClassifier
        clf = GamblingClassifier()
        result = clf.train()
        console.print(f"  [green]✓[/green] {result['samples']} samples, accuracy {result['accuracy']:.1%}")
    except Exception as e:
        console.print(f"  [red]✗[/red] ML training failed: {e}")

    console.print("\n[bold yellow]Training Visual Classifier (Stage 6)...[/bold yellow]")
    g_paths = list(gambling_dir.glob("*.[jJ][pP][gG]")) + list(gambling_dir.glob("*.[pP][nN][gG]"))
    n_paths = list(not_gambling_dir.glob("*.[jJ][pP][gG]")) + list(not_gambling_dir.glob("*.[pP][nN][gG]"))
    if len(g_paths) < 5 or len(n_paths) < 5:
        console.print(f"  [yellow]⚠[/yellow] Need ≥5 screenshots per class (gambling={len(g_paths)}, safe={len(n_paths)})")
        console.print("  [dim]Run 'python -m engine data collect' again after more data is collected.[/dim]")
        return
    try:
        from engine.core.validation.visual_classifier import VisualClassifier
        vclf = VisualClassifier()
        result = vclf.train(gambling_dir, not_gambling_dir)
        console.print(f"  [green]✓[/green] {result['gambling']} gbl + {result['not_gambling']} safe, accuracy {result['accuracy']:.1%}")
    except Exception as e:
        console.print(f"  [yellow]⚠[/yellow] Visual training failed: {e}")
        console.print("  [dim]Run 'python -m engine ml train-visual' manually after collecting data.[/dim]")

    console.print("\n[green]✅ All models trained! Run 'python -m engine scan --url <url>' to test.[/green]")


# ── Run (autonomous loop) ─────────────────────────────────────
@app.command()
def run(
    interval: int = typer.Option(30, "--interval", "-i", help="Sleep minutes between cycles"),
    max_discover: int = typer.Option(50, "--max-discover", "-d", help="Max URLs to discover per cycle"),
    sqlite: bool = typer.Option(False, "--sqlite", help="Use SQLite"),
    headless: bool = typer.Option(True, "--headless", help="Minimal output (only JUDOL results)"),
):
    """Run BEBEK autonomously — discover, scan, learn, repeat."""
    if sqlite:
        os.environ["BEBEK_DATABASE_URL"] = "sqlite+aiosqlite:///bebek.db"
        os.environ["BEBEK_DATABASE_URL_SYNC"] = "sqlite:///bebek.db"

    console.print("[bold green]🚀 BEBEK Autonomous Run[/bold green]")
    console.print(f"[dim]Interval: {interval}m | Max discover: {max_discover} | Headless: {headless}[/dim]")

    import time

    from engine.core.discovery import discover_urls
    from engine.core.training.auto_label import on_scan_complete
    from engine.core.validation.engine import ValidationEngine

    engine = ValidationEngine()

    # Ensure database tables exist
    from engine.storage.database import init_db
    asyncio.run(init_db())

    known_gambling: set[str] = set()
    known_all: set[str] = set()

    # Load known gambling URLs from files
    d_dir = settings.DATA_DIR
    for fp in [settings.PROJECT_ROOT / "url-gambling.txt", d_dir / "urls" / "gambling.txt"]:
        if fp.exists():
            for line in fp.read_text(encoding="utf-8").splitlines():
                line = line.strip().lstrip("- ")
                if line.startswith("http") or "." in line:
                    url = line if line.startswith("http") else f"https://{line}"
                    known_gambling.add(url)
                    known_all.add(url)

    if not known_gambling:
        console.print("[yellow]No known gambling URLs found. Run 'scan' first to build initial data.[/yellow]")

    cycle = 0
    while True:
        cycle += 1
        console.print(f"\n[bold cyan]═══ Cycle {cycle} ═══[/bold cyan]")
        console.print(f"[dim]Known: {len(known_gambling)} gambling | {len(known_all)} total[/dim]")

        # 1. Discover
        console.print("[bold]Discovering new URLs...[/bold]")
        new_urls = asyncio.run(discover_urls(known_gambling, max_discover))
        new_urls.difference_update(known_all)
        console.print(f"  Found {len(new_urls)} new URLs")

        if not new_urls:
            console.print("[yellow]  No new URLs found. Sleeping...[/yellow]")
            time.sleep(interval * 60)
            continue

        # 2. Scan
        console.print("[bold]Scanning new URLs...[/bold]")
        scanned_gambling = 0
        for url in sorted(new_urls)[:max_discover]:
            try:
                result = asyncio.run(engine.run_async(url))
                known_all.add(url)

                if result.status.value == "GAMBLING":
                    scanned_gambling += 1
                    known_gambling.add(url)

                    # Auto-label (forces save to training data)
                    stage6 = next((s for s in result.stages if s.stage == 6), None)
                    evidence_path = None
                    if stage6 and stage6.details:
                        try:
                            det = json.loads(stage6.details)
                            evidence_path = det.get("evidence_path")
                        except Exception:
                            pass

                    on_scan_complete(
                        url=url,
                        status="gambling",
                        confidence=result.confidence,
                        stages=result.stages,
                        evidence_path=evidence_path,
                        force_label=True,
                    )

                    if headless:
                        console.print(f"  [green]JUDOL[/green] {url[:70]:70s} ({result.confidence:.0%})")
                    else:
                        # Show short summary
                        stage3 = next((s for s in result.stages if s.stage == 3), None)
                        stage6 = next((s for s in result.stages if s.stage == 6), None)
                        s3_sig = f"content={stage3.score:.0%}" if stage3 else ""
                        s6_sig = f"visual={stage6.score:.0%}" if stage6 and stage6.score >= 0.5 else ""
                        sigs = " | ".join(s for s in [s3_sig, s6_sig] if s)
                        console.print(f"  [green]JUDOL[/green] {url[:55]:55s} ({result.confidence:.0%}) [{sigs}]")
                else:
                    if not headless:
                        console.print(f"  [dim]BUKAN[/dim] {url[:70]:70s} ({result.confidence:.0%})")

                # ── Persist to PostgreSQL database (sync) ──
                try:
                    import json as _json

                    from engine.storage.database import sync_session
                    from engine.storage.models import Domain, ForensicEvidence
                    from engine.core.evidence.custody import add_entry as custody_add
                    from engine.core.evidence.custody import sanitize_domain

                    status_str = "gambling" if result.status.value == "GAMBLING" else "not_gambling"
                    stages_data = [
                        {
                            "stage": s.stage,
                            "name": s.name,
                            "score": s.score,
                            "details": s.details,
                            "result": s.result.value,
                        }
                        for s in result.stages
                    ]
                    stages_json = _json.dumps(stages_data, default=str)

                    # Fetch forensics (gambling only)
                    fe_data = None
                    fe_json = None
                    if result.status.value == "GAMBLING":
                        try:
                            html = _html_for_evidence(url, use_playwright=True)
                            if html:
                                from engine.core.evidence.extractor import extract_all
                                fe_data = extract_all(html)
                                if fe_data and any(
                                    v for v in fe_data.values() if isinstance(v, (list, dict)) and v
                                ):
                                    fe_json = _json.dumps(fe_data, default=str)
                        except Exception:
                            pass

                    # Sync DB persistence
                    with sync_session() as session:
                        from sqlalchemy import select

                        stmt = select(Domain).where(Domain.url == url)
                        existing = session.execute(stmt).scalar_one_or_none()
                        if existing:
                            existing.status = status_str
                            existing.confidence_score = result.confidence
                            existing.stages_result = stages_json
                            if fe_json:
                                existing.forensics = fe_json
                            existing.processed_at = datetime.now(UTC)
                            existing.last_active = datetime.now(UTC)
                            session.commit()
                        else:
                            new_domain = Domain(
                                url=url,
                                status=status_str,
                                confidence_score=result.confidence,
                                stages_result=stages_json,
                                forensics=fe_json,
                                processed_at=datetime.now(UTC),
                            )
                            session.add(new_domain)
                            session.commit()
                            session.refresh(new_domain)

                        # Get domain_id
                        stmt2 = select(Domain.id).where(Domain.url == url)
                        row = session.execute(stmt2).scalar_one_or_none()
                        if row:
                            domain_id = row

                            # Save screenshot evidence (Stage 6)
                            stage6 = next((s for s in result.stages if s.stage == 6), None)
                            if stage6 and stage6.score >= 0.5 and stage6.details and stage6.details.startswith("{"):
                                try:
                                    det = _json.loads(stage6.details)
                                    ev_path = det.get("evidence_path", "")
                                    ev_sha = det.get("evidence_sha256", "")
                                    if ev_path and ev_sha:
                                        from engine.storage.models import Evidence
                                        # Convert absolute path to relative (from data/)
                                        from pathlib import Path as _Path
                                        try:
                                            rel_path = str(_Path(ev_path).relative_to(settings.DATA_DIR))
                                        except ValueError:
                                            rel_path = ev_path
                                        session.add(Evidence(
                                            domain_id=domain_id,
                                            type="screenshot",
                                            path=rel_path,
                                            sha256=ev_sha,
                                        ))
                                        session.commit()
                                except Exception:
                                    pass

                            # Save forensic evidence (gambling only)
                            if result.status.value == "GAMBLING" and fe_data:
                                fe_items = []
                                for bank in fe_data.get("bank_accounts", []):
                                    fe_items.append(ForensicEvidence(
                                        domain_id=domain_id,
                                        evidence_type="bank_account",
                                        label=bank.get("bank", "UNKNOWN"),
                                        value=bank["number"],
                                        confidence=bank.get("confidence", 0.7),
                                        source="extractor",
                                    ))
                                for phone in fe_data.get("phones", []):
                                    fe_items.append(ForensicEvidence(
                                        domain_id=domain_id,
                                        evidence_type="whatsapp",
                                        label=phone.get("type", "phone"),
                                        value=phone["value"],
                                        confidence=phone.get("confidence", 0.7),
                                        source="extractor",
                                    ))
                                for tg in fe_data.get("telegram", []):
                                    fe_items.append(ForensicEvidence(
                                        domain_id=domain_id,
                                        evidence_type="telegram",
                                        label="telegram",
                                        value=tg["value"],
                                        confidence=tg.get("confidence", 0.9),
                                        source="extractor",
                                    ))
                                for em in fe_data.get("emails", []):
                                    fe_items.append(ForensicEvidence(
                                        domain_id=domain_id,
                                        evidence_type="email",
                                        label=em.get("label", "general"),
                                        value=em["value"],
                                        confidence=em.get("confidence", 0.9),
                                        source="extractor",
                                    ))
                                for ew in fe_data.get("ewallets", []):
                                    fe_items.append(ForensicEvidence(
                                        domain_id=domain_id,
                                        evidence_type="ewallet",
                                        label=ew.get("provider", "UNKNOWN"),
                                        value=ew["number"],
                                        confidence=ew.get("confidence", 0.8),
                                        source="extractor",
                                    ))
                                if fe_items:
                                    session.add_all(fe_items)
                                    session.commit()

                                # Save forensics JSON + chain of custody
                                domain_slug = sanitize_domain(url)
                                ev_dir = settings.DATA_DIR / "evidence" / domain_slug
                                ev_dir.mkdir(parents=True, exist_ok=True)
                                fe_path = f"forensics_{domain_slug}.json"
                                with open(ev_dir / fe_path, "w", encoding="utf-8") as f:
                                    _json.dump(fe_data, f, indent=2, default=str)
                                custody_add(domain_slug, fe_path, "forensics_extraction")

                                # Save raw HTML
                                raw = _raw_html_cache.get(url)
                                if raw:
                                    html_path = f"page_{domain_slug}.html"
                                    with open(ev_dir / html_path, "w", encoding="utf-8") as f:
                                        f.write(raw)
                                    custody_add(domain_slug, html_path, "page_source")

                except Exception as e:
                    console.print(f"  [yellow]DB save skipped: {e}[/yellow]")
            except Exception as e:
                console.print(f"  [red]ERR[/red]  {url[:70]:70s} → {str(e)[:40]}")

        console.print(f"[bold]Cycle {cycle} done: {scanned_gambling} JUDOL / {len(new_urls)} scanned[/bold]")
        if scanned_gambling > 0:
            console.print("[dim]Auto-retrain triggered automatically when enough samples collected.[/dim]")

        # 3. Sleep
        console.print(f"[dim]Sleeping {interval}m...[/dim]")
        time.sleep(interval * 60)


# ── Force commands ────────────────────────────────────────────
force_app = typer.Typer(help="Force operations: retrain, rescan, recollect")
app.add_typer(force_app, name="force")


@force_app.command()
def retrain():
    """Force retrain ML + visual classifiers."""
    from engine.core.validation.ml_classifier import GamblingClassifier
    from engine.core.validation.visual_classifier import VisualClassifier

    console.print("[bold yellow]Force retraining ML Classifier...[/bold yellow]")
    try:
        clf = GamblingClassifier()
        result = clf.train()
        console.print(f"  [green]✓[/green] {result['samples']} samples, accuracy {result['accuracy']:.1%}")
    except Exception as e:
        console.print(f"  [red]✗[/red] ML training failed: {e}")

    d_dir = settings.DATA_DIR
    gambling_dir = d_dir / "training" / "screenshots" / "gambling"
    not_gambling_dir = d_dir / "training" / "screenshots" / "not_gambling"

    console.print("[bold yellow]Force retraining Visual Classifier...[/bold yellow]")
    try:
        vclf = VisualClassifier()
        vg_paths = list(gambling_dir.glob("*.[jJ][pP][gG]")) + list(gambling_dir.glob("*.[pP][nN][gG]"))
        vn_paths = list(not_gambling_dir.glob("*.[jJ][pP][gG]")) + list(not_gambling_dir.glob("*.[pP][nN][gG]"))
        if len(vg_paths) < 5 or len(vn_paths) < 5:
            console.print(f"  [yellow]⚠[/yellow] Need ≥5 screenshots per class (gbl={len(vg_paths)}, safe={len(vn_paths)})")
        else:
            vresult = vclf.train(gambling_dir, not_gambling_dir)
            console.print(f"  [green]✓[/green] {vresult['gambling']} gbl + {vresult['not_gambling']} safe, accuracy {vresult['accuracy']:.1%}")
    except Exception as e:
        console.print(f"  [yellow]⚠[/yellow] Visual training failed: {e}")

    console.print("[green]✅ Force retrain complete[/green]")


@force_app.command()
def rescan(
    domain_id: int = typer.Option(0, "--id", "-d", help="Domain ID to rescan"),
    url: str = typer.Option("", "--url", "-u", help="URL to rescan"),
):
    """Rescan a domain and update its data."""
    if not domain_id and not url:
        console.print("[red]Provide --id or --url[/red]")
        raise typer.Exit(1)

    async def _rescan():
        from engine.core.training.auto_label import on_scan_complete
        from engine.core.validation.engine import ValidationEngine

        target_url = url
        if domain_id:
            from engine.storage.database import sync_session
            from engine.storage.models import Domain
            with sync_session() as session:
                domain = session.query(Domain).filter(Domain.id == domain_id).first()
                if not domain:
                    console.print(f"[red]Domain ID {domain_id} not found[/red]")
                    return
                target_url = domain.url

        if not target_url:
            console.print("[red]No URL to rescan[/red]")
            return

        console.print(f"[bold]Rescanning: {target_url}[/bold]")
        engine = ValidationEngine()
        result = await engine.run_async(target_url)
        console.print(f"  Result: {result.status.value} ({result.confidence:.0%})")

        if result.status.value == "GAMBLING":
            stage6 = next((s for s in result.stages if s.stage == 6), None)
            evidence_path = None
            if stage6 and stage6.details:
                try:
                    det = json.loads(stage6.details)
                    evidence_path = det.get("evidence_path")
                except Exception:
                    pass

            on_scan_complete(
                url=target_url, status="gambling",
                confidence=result.confidence, stages=result.stages,
                evidence_path=evidence_path, force_label=True,
            )

        console.print("[green]Rescan complete[/green]")

    asyncio.run(_rescan())


if __name__ == "__main__":
    app()

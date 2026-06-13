#!/usr/bin/env python3
"""
fetch_orca.py — Automatically downloads your ORCA transaction history CSV from myorca.com.

First run: opens a browser, fills your credentials, waits for you to check the
reCAPTCHA, then saves your session so future runs are fully headless (no CAPTCHA).

Usage:
    python fetch_orca.py           # headless after first run
    python fetch_orca.py --login   # force a fresh login (e.g. if session expires)
"""

import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path
from datetime import datetime

def find_chrome() -> str | None:
    """Return path to the user's real Chrome/Chromium installation, or None to use Playwright's bundled Chromium."""
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        shutil.which("google-chrome"),
        shutil.which("google-chrome-stable"),
        shutil.which("chromium"),
    ]
    return next((c for c in candidates if c and Path(c).exists()), None)

try:
    from playwright.async_api import async_playwright, TimeoutError as PWTimeout
except ImportError:
    print("❌  Playwright not installed. Run:\n    pip install playwright\n    playwright install chromium")
    sys.exit(1)

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

# ── Config ────────────────────────────────────────────────────────────────────
SCRIPT_DIR  = Path(__file__).parent
DATA_DIR    = SCRIPT_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

PROFILE_DIR = DATA_DIR / "browser_profile"   # persistent Chrome profile
LOG_FILE    = DATA_DIR / "fetch.log"

EMAIL       = os.environ.get("ORCA_EMAIL", "")
PASSWORD    = os.environ.get("ORCA_PASSWORD", "")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "")  # e.g. "ryandicicco/orca-dashboard"

def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")

COOKIE_CACHE = DATA_DIR / "session_cookies.json"


def save_session_cookies(cookies: list[dict]):
    """Persist cookies to disk so the next run can reuse them without re-login."""
    with open(COOKIE_CACHE, "w") as f:
        json.dump(cookies, f, indent=2)
    log(f"  → Session cookies saved ({len(cookies)} cookies)")


def load_session_cookies() -> list[dict]:
    """Load previously saved cookies. Returns [] if missing/stale."""
    if not COOKIE_CACHE.exists():
        return []
    try:
        with open(COOKIE_CACHE) as f:
            cookies = json.load(f)
        # Check freshness; auth cookies on myorca.com typically live ~24h
        age_hours = (time.time() - COOKIE_CACHE.stat().st_mtime) / 3600
        auth_names = [c["name"] for c in cookies
                      if "AspNetCore" in c.get("name", "") or "session" in c.get("name", "").lower()]
        log(f"  → Loaded {len(cookies)} saved cookies (age {age_hours:.1f}h); auth cookies: {auth_names}")
        return cookies
    except Exception as e:
        log(f"  → Could not load saved cookies ({e})")
        return []


def steal_chrome_cookies() -> list[dict]:
    """
    Read myorca.com session cookies straight from the user's real Chrome install.
    Requires: pip install browser-cookie3
    Works silently if Chrome isn't running or the library isn't installed.
    """
    try:
        import browser_cookie3
        # Search 'myorca.com' (no dot) so we catch cookies on www.myorca.com too
        jar = browser_cookie3.chrome(domain_name='myorca.com')
        cookies = []
        for c in jar:
            # Playwright: provide EITHER url OR domain+path, not both
            cookie: dict = {
                "name":   c.name,
                "value":  c.value,
                "domain": c.domain or "www.myorca.com",
                "path":   c.path or "/",
            }
            if c.secure:
                cookie["secure"] = True
            if c.expires and c.expires > 0:
                cookie["expires"] = float(c.expires)
            cookies.append(cookie)
        names = [c["name"] for c in cookies]
        log(f"  → Borrowed {len(cookies)} Chrome cookies: {names}")
        return cookies
    except Exception as e:
        log(f"  → Could not read Chrome cookies ({type(e).__name__}); will use normal login")
        return []


async def check_logged_in(page) -> bool:
    try:
        await page.goto("https://www.myorca.com/customeraccount/my-cards/",
                        wait_until="domcontentloaded", timeout=15000)
        return "sign-in" not in page.url and "login" not in page.url.lower()
    except Exception:
        return False

# ── Login ─────────────────────────────────────────────────────────────────────
async def login(page, context, headless: bool):
    if not EMAIL or not PASSWORD:
        log("❌  Set ORCA_EMAIL and ORCA_PASSWORD in .env")
        sys.exit(1)

    log("  → Navigating to sign-in page…")
    await page.goto("https://www.myorca.com/customeraccount/sign-in/",
                    wait_until="domcontentloaded", timeout=20000)

    # Fill by placeholder (we know these from the page's actual HTML)
    filled = False
    for email_sel, pwd_sel in [
        ('input[placeholder*="email" i]',    'input[placeholder*="password" i]'),
        ('input[name="Username"]',            'input[name="Password"]'),
        ('input[autocomplete="username"]',    'input[autocomplete*="password"]'),
        ('#LoginSimple-Username',             '#LoginSimple-Password'),
    ]:
        try:
            await page.locator(email_sel).first.fill(EMAIL, force=True, timeout=5000)
            await page.locator(pwd_sel).first.fill(PASSWORD, force=True, timeout=5000)
            log("  ✓ Credentials filled")
            filled = True
            break
        except Exception:
            continue

    if not filled:
        log("  ❌  Could not fill credentials. Saving screenshot.")
        await page.screenshot(path=str(DATA_DIR / "debug_no_fields.png"))
        return False

    if headless:
        try:
            for btn_sel in ['button[type="submit"]', 'input[type="submit"]',
                            'button:has-text("Sign In")', 'button:has-text("Login")']:
                try:
                    await page.locator(btn_sel).first.click(force=True, timeout=3000)
                    break
                except Exception:
                    continue
            await page.wait_for_url(is_account_page, timeout=15000)
        except PWTimeout:
            log("  ❌  Headless login failed (likely CAPTCHA or security question).")
            log("      Run with --login to complete it manually: python fetch_orca.py --login")
            return False
    else:
        print()
        print("  ┌──────────────────────────────────────────────────────────┐")
        print("  │  Credentials filled. Complete ALL steps in the browser:  │")
        print("  │                                                          │")
        print("  │   1. Check the reCAPTCHA box                             │")
        print("  │   2. Click SIGN IN                                       │")
        print("  │   3. Answer any security question                        │")
        print("  │      (check 'Remember this device' before submitting)    │")
        print("  │                                                          │")
        print("  │  Script will continue automatically once you reach       │")
        print("  │  your ORCA account page. Waiting up to 5 minutes…        │")
        print("  └──────────────────────────────────────────────────────────┘")
        print()
        try:
            await page.wait_for_url(is_account_page, timeout=300000)
        except PWTimeout:
            log("  ❌  Timed out. Please re-run and complete login within 5 minutes.")
            return False

    log("  ✓ Fully logged in! Profile saved — no login needed on future runs.")
    return True


def is_account_page(url: str) -> bool:
    """True once the user has passed all login/security steps and reached the account area."""
    return (
        "customeraccount" in url
        and "sign-in" not in url
        and "login" not in url.lower()
        and "security" not in url.lower()
        and "device" not in url.lower()
    )

# ── Find and download CSV ─────────────────────────────────────────────────────

async def _export_nth_card(page, context, index: int) -> tuple[str, Path] | tuple[None, None]:
    """
    On the already-loaded my-cards page, click the nth "Manage this card" button,
    then Card Activity, then Download CSV. Returns (card_name, tmp_path) or (None, None).
    Each call reloads the page first to reset DOM state.
    """
    CARDS_URL = "https://www.myorca.com/customeraccount/my-cards/"

    log(f"  → Reloading cards page for card index {index}…")
    await page.goto(CARDS_URL, wait_until="networkidle", timeout=20000)

    # Scroll to bottom so all card panels render, then back to top
    prev_height = -1
    for _ in range(10):
        height = await page.evaluate("document.body.scrollHeight")
        if height == prev_height:
            break
        prev_height = height
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await page.wait_for_timeout(600)
    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(300)

    if index == 0:
        await page.screenshot(path=str(DATA_DIR / "debug_01_cards.png"))

    # Grab the card name from the nth card panel heading before clicking anything
    card_name = f"Card {index + 1}"
    try:
        # Card names come from the editable nickname label (pencil icon next to the name)
        # Use JS to find them — they're typically the text nodes near the edit icon
        names = await page.evaluate("""
            () => {
                // Look for elements with edit/pencil icons (svg) alongside the card name
                const candidates = [];
                document.querySelectorAll('[class*="nickname"], [class*="card-name"], [class*="card-label"]').forEach(el => {
                    const txt = el.textContent.trim();
                    if (txt) candidates.push(txt);
                });
                // Fallback: h2/h3 that don't look like page titles or action buttons
                if (candidates.length === 0) {
                    const skip = ['my orca cards', 'welcome', 'notification', 'order history',
                                  'payment', 'account', 'link card', 'transfer balance',
                                  'unlink card', 'lock card', 'replace card', 'help'];
                    document.querySelectorAll('h2, h3').forEach(el => {
                        const txt = el.textContent.trim();
                        if (txt && !skip.some(s => txt.toLowerCase().includes(s))) {
                            candidates.push(txt);
                        }
                    });
                }
                return candidates;
            }
        """)
        if index < len(names):
            card_name = names[index]
    except Exception:
        pass

    # Click the nth "Manage this card" button
    MANAGE_SEL = 'button:has-text("Manage this card"), a:has-text("Manage this card"), button:has-text("Manage")'
    manage_btns = page.locator(MANAGE_SEL)
    count = await manage_btns.count()
    if count == 0:
        log("    ⚠️  No 'Manage this card' buttons found on page.")
        return None, None
    if index >= count:
        log(f"    ⚠️  Only {count} 'Manage' button(s) found; index {index} out of range.")
        return None, None

    btn = manage_btns.nth(index)
    log(f"    → Clicking 'Manage this card' (#{index}) for '{card_name}'…")
    await btn.scroll_into_view_if_needed()
    await btn.click()
    await page.wait_for_timeout(800)

    await page.screenshot(path=str(DATA_DIR / f"debug_02_manage_{index}.png"))

    # Click "Card Activity" tab — scope the search to THIS card's panel by walking
    # UP from the manage button until we find a container that holds the tab.
    # This avoids accidentally clicking another card's tab when all are in the DOM.
    log("    → Looking for Card Activity tab…")
    clicked = await btn.evaluate("""
        (manageBtn) => {
            let container = manageBtn.parentElement;
            for (let depth = 0; depth < 10; depth++) {
                if (!container || container === document.body) break;
                const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
                let node;
                while ((node = walker.nextNode())) {
                    if (node.textContent.trim().toUpperCase() === 'CARD ACTIVITY') {
                        const el = node.parentElement;
                        const style = window.getComputedStyle(el);
                        if (style.display !== 'none' && style.visibility !== 'hidden') {
                            el.click();
                            return el.tagName + ' (depth ' + depth + ')';
                        }
                    }
                }
                container = container.parentElement;
            }
            return null;
        }
    """)

    if not clicked:
        await page.screenshot(path=str(DATA_DIR / f"debug_02_no_activity_{index}.png"))
        log("    ⚠️  No Card Activity tab on this card — skipping.")
        return None, None

    log(f"    → Clicked Card Activity ({clicked}), waiting for content…")
    await page.wait_for_timeout(2000)

    # Scroll to bottom to reveal the Download CSV button, then click via JS
    log("    → Scrolling to find Download CSV button…")
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    await page.wait_for_timeout(1000)
    await page.screenshot(path=str(DATA_DIR / f"debug_03_ready_{index}.png"))

    log("    → Clicking Download CSV…")
    try:
        async with page.expect_download(timeout=30000) as dl:
            clicked_dl = await btn.evaluate("""
                (manageBtn) => {
                    let container = manageBtn.parentElement;
                    for (let depth = 0; depth < 10; depth++) {
                        if (!container || container === document.body) break;
                        const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
                        let node;
                        while ((node = walker.nextNode())) {
                            const txt = node.textContent.trim().toUpperCase();
                            if (txt === 'DOWNLOAD CSV' || txt === 'DOWNLOAD') {
                                const el = node.parentElement;
                                const style = window.getComputedStyle(el);
                                if (style.display !== 'none' && style.visibility !== 'hidden') {
                                    el.click();
                                    return el.tagName + ': ' + node.textContent.trim();
                                }
                            }
                        }
                        container = container.parentElement;
                    }
                    return null;
                }
            """)
            if not clicked_dl:
                await page.screenshot(path=str(DATA_DIR / f"debug_03_no_btn_{index}.png"))
                log("    ⚠️  Download CSV button not found.")
                return None, None
        download = await dl.value
        tmp = DATA_DIR / f"_card_{index}_{download.suggested_filename}"
        await download.save_as(str(tmp))
        log(f"    ✓ Downloaded: {tmp.name} ({tmp.stat().st_size:,} bytes)")
        return card_name, tmp
    except PWTimeout:
        await page.screenshot(path=str(DATA_DIR / f"debug_03_no_btn_{index}.png"))
        log("    ⚠️  Download timed out.")
        return None, None


async def download_csv(page, context) -> bool:
    import csv

    # First, load the my-cards page and count "Manage this card" buttons
    CARDS_URL = "https://www.myorca.com/customeraccount/my-cards/"
    log("  → Loading My Cards page…")
    await page.goto(CARDS_URL, wait_until="networkidle", timeout=20000)

    # Scroll the full page so lazy-loaded card panels all render before we count
    prev_height = -1
    for _ in range(10):
        height = await page.evaluate("document.body.scrollHeight")
        if height == prev_height:
            break
        prev_height = height
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await page.wait_for_timeout(600)
    await page.evaluate("window.scrollTo(0, 0)")  # back to top before clicking
    await page.wait_for_timeout(300)

    MANAGE_SEL = 'button:has-text("Manage this card"), a:has-text("Manage this card"), button:has-text("Manage")'
    card_count = await page.locator(MANAGE_SEL).count()
    log(f"  ✓ Found {card_count} card(s) on page")

    if card_count == 0:
        log("  ⚠️  No cards found. Taking screenshot and aborting.")
        await page.screenshot(path=str(DATA_DIR / "debug_01_cards.png"))
        return False

    # Download each card's CSV (reload page between each to reset dropdown state)
    downloads = []
    for i in range(card_count):
        name, path = await _export_nth_card(page, context, i)
        if path:
            downloads.append((name, path))

    if not downloads:
        log("  ❌  No CSVs downloaded. Check debug screenshots in data/")
        return False

    # Merge all CSVs (deduplicate by row content, sort by date)
    output = DATA_DIR / "orca_trips.csv"
    if output.exists():
        shutil.copy2(output, DATA_DIR / f"orca_trips_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")

    all_rows = []
    headers = None
    seen_rows = set()

    for name, path in downloads:
        with open(path, newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            if headers is None:
                headers = reader.fieldnames or []
            for row in reader:
                key = tuple(row.values())
                if key not in seen_rows:
                    seen_rows.add(key)
                    all_rows.append(row)
        path.unlink()

    date_keys = [k for k in (headers or []) if "date" in k.lower()]
    if date_keys:
        all_rows.sort(key=lambda r: r.get(date_keys[0], ""), reverse=True)

    with open(output, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=headers or [])
        writer.writeheader()
        writer.writerows(all_rows)

    log(f"  ✓ Merged {len(all_rows)} transactions from {len(downloads)} card(s) → {output}")
    return True

# ── Main ──────────────────────────────────────────────────────────────────────
async def run(force_login: bool = False, headless: bool = True):
    log(f"Starting ORCA fetch (headless={headless}, force_login={force_login})…")

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    fresh_profile = not any(PROFILE_DIR.iterdir())
    if fresh_profile:
        log("  → No saved profile found — will open browser for first-time setup.")

    async with async_playwright() as p:
        # Use the user's real Chrome if available — reCAPTCHA is far more lenient
        # with real Chrome than with Playwright's bundled Chromium.
        chrome_exe = find_chrome()
        if chrome_exe:
            log(f"  → Using Chrome at {chrome_exe}")

        def make_context(hdls: bool):
            return p.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE_DIR),
                headless=hdls,
                slow_mo=50 if not hdls else 0,
                accept_downloads=True,
                executable_path=chrome_exe,   # None = bundled Chromium
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-infobars",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
                ignore_default_args=["--enable-automation"],
            )

        # launch_persistent_context saves ALL browser state between runs:
        # cookies, localStorage, IndexedDB, and the device-trust token myorca uses.
        context = await make_context(headless)
        page = await context.new_page()

        logged_in = False

        if not force_login:
            # Strategy 1: load cookies we explicitly saved after our last successful login
            saved_cookies = load_session_cookies()
            if saved_cookies:
                await context.add_cookies(saved_cookies)
                logged_in = await check_logged_in(page)
                if logged_in:
                    log("  ✓ Logged in via saved session cookies — no CAPTCHA needed!")
                else:
                    log("  → Saved cookies expired; trying other methods…")

            # Strategy 2: borrow fresh cookies from the user's real Chrome
            if not logged_in:
                chrome_cookies = steal_chrome_cookies()
                if chrome_cookies:
                    await context.add_cookies(chrome_cookies)
                    logged_in = await check_logged_in(page)
                    if logged_in:
                        log("  ✓ Logged in via Chrome cookies — no CAPTCHA needed!")

            # Strategy 3: check if the persistent profile already has a valid session
            if not logged_in and not fresh_profile:
                log("  → Checking saved browser profile…")
                logged_in = await check_logged_in(page)
                if logged_in:
                    log("  ✓ Already logged in via saved profile")
                else:
                    log("  → Profile session expired; will log in again")

        if not logged_in:
            logged_in = await login(page, context, headless=headless)
            # Save cookies immediately after a successful login so the next run can skip this
            if logged_in:
                all_cookies = await context.cookies()
                save_session_cookies(all_cookies)

        # If headless login failed (CAPTCHA / security question), reopen headed
        if not logged_in and headless:
            log("  → Headless login failed — reopening browser so you can complete it…")
            await context.close()
            context = await make_context(False)
            page = await context.new_page()
            logged_in = await login(page, context, headless=False)
            if logged_in:
                all_cookies = await context.cookies()
                save_session_cookies(all_cookies)

        if not logged_in:
            await context.close()
            return False

        success = await download_csv(page, context)
        await context.close()
        return success


def git_push_data():
    """
    If GITHUB_REPO is set in .env, commit and push orca_trips.csv to the repo.
    This lets the GitHub Pages dashboard always serve fresh data.
    Silently skips if git isn't set up or push fails.
    """
    if not GITHUB_REPO:
        return
    import subprocess
    csv_path = DATA_DIR / "orca_trips.csv"
    if not csv_path.exists():
        return
    try:
        # Run git commands from the project root
        root = str(SCRIPT_DIR)
        def run(cmd):
            return subprocess.run(cmd, cwd=root, capture_output=True, text=True)
        run(["git", "add", str(csv_path)])
        result = run(["git", "diff", "--cached", "--quiet"])
        if result.returncode == 0:
            log("  → git: data unchanged, skipping push")
            return
        run(["git", "commit", "-m", f"auto: update orca_trips.csv [{datetime.now().strftime('%Y-%m-%d')}]"])
        push = run(["git", "push"])
        if push.returncode == 0:
            log(f"  ✓ Pushed data to GitHub — dashboard at https://{GITHUB_REPO.split('/')[0]}.github.io/{GITHUB_REPO.split('/')[1]}/")
        else:
            log(f"  ⚠️  git push failed: {push.stderr.strip()}")
    except Exception as e:
        log(f"  ⚠️  git push skipped ({e})")


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--login",   action="store_true", help="Force fresh login (solve CAPTCHA again)")
    parser.add_argument("--headless",action="store_true", help="Force headless mode")
    args = parser.parse_args()

    # First run or --login: use headed browser so user can solve CAPTCHA/security question.
    # Subsequent runs: headless (persistent profile handles auth automatically).
    # We know the profile is "real" when Chromium has written its Default/ subdirectory.
    profile_ready = (PROFILE_DIR / "Default").exists()
    headless = args.headless or (not args.login and profile_ready)

    success = asyncio.run(run(force_login=args.login, headless=headless))

    if success:
        log("✅  Done! data/orca_trips.csv is up to date.")
        git_push_data()
    else:
        log("❌  Failed. See logs and debug screenshots in data/")
        sys.exit(1)

if __name__ == "__main__":
    main()

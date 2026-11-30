#!/usr/bin/env python3
"""Kista-mediated seed sign-in for Yrsa's OWN accounts into a persistent fleet profile.

Design (house reuse):
- Credential custody: Kista on Mimir (Volmarr's vault system). The value is pulled
  ONLY through the sanctioned CLI (kista --agent yrsa get <service>) over ssh,
  into this process's memory. It never appears in argv, a log, a file, or stdout.
- Token-at-rest pattern after Runmal ADR-0003 / webface security.py: what persists
  is the browser session in the profile; no credential copy is kept fleet-side.
- Browser input: the browser's own fill mechanism (Playwright page.fill) - the
  value travels the automation channel in memory, never a command line.

Usage:
  FLEET_KISTA_HOST=<ssh-host-for-mimir> seed_session.py --dry-run
  FLEET_KISTA_HOST=<ssh-host-for-mimir> seed_session.py facebook
Status output is words only: DRY_RUN_OK / ALREADY_SEEDED / SEEDED /
CHECKPOINT_REACHED / LOGIN_NOT_CONFIRMED / PARSE_FAILED / KISTA_UNREACHABLE.
"""
import asyncio, json, os, re, subprocess, sys
HOME = os.path.expanduser('~')
SERVICE_URLS = {'facebook': 'https://www.facebook.com/'}
LOGIN_FORMS = {'facebook': ('input[name=email]', 'input[name=pass]')}
def kista_status_ok(host):
    r = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', host,
                        'kista', '--agent', 'yrsa', 'status'], capture_output=True, text=True, timeout=30)
    return r.returncode == 0 and 'facebook' in r.stdout
def kista_pull(host, service):
    """Returns (username, secret) in memory only, or None. Never prints the value."""
    r = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', host,
                        'kista', '--agent', 'yrsa', 'get', service], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        return None
    out = r.stdout
    user = secret = None
    try:
        d = json.loads(out)
        if isinstance(d, dict):
            user = d.get('username') or d.get('email') or d.get('login')
            secret = d.get('password') or d.get('secret') or d.get('value')
    except Exception:
        pass
    if secret is None:
        for line in out.splitlines():
            m = re.match(r'\s*(username|email|login)\s*[:=]\s*(.+)', line, re.I)
            if m: user = m.group(2).strip()
            m = re.match(r'\s*(password|secret)\s*[:=]\s*(.+)', line, re.I)
            if m: secret = m.group(2).strip()
    out = None
    if not secret:
        return None
    return (user, secret)
async def seed(service, creds):
    from camoufox.async_api import AsyncCamoufox
    udd = f'{HOME}/agent-browsers/profiles/yrsa-camoufox'
    email_sel, pass_sel = LOGIN_FORMS[service]
    async with AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=udd) as ctx:
        pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await pg.goto(SERVICE_URLS[service], wait_until='domcontentloaded')
        await pg.wait_for_timeout(2500)
        names = [c['name'] for c in await ctx.cookies(SERVICE_URLS[service])]
        if 'c_user' in names:
            return 'ALREADY_SEEDED'
        if creds is None:  # dry-run: form presence is the proof
            ok = await pg.query_selector(email_sel) and await pg.query_selector(pass_sel)
            return 'DRY_RUN_OK' if ok else 'LOGIN_NOT_CONFIRMED'
        user, secret = creds
        if user:
            await pg.fill(email_sel, user)
        await pg.fill(pass_sel, secret)
        secret = None; creds = None
        # FIXED (agent-harness): original click selector resolved to a hidden <input type=submit> and timed out ("element is not visible"). Agent-native submit: Enter key, then visible-button, then form submit.
        try:
            await pg.press(pass_sel, 'Enter')
        except Exception:
            pass
        await pg.wait_for_timeout(3000)
        _names=[c['name'] for c in await ctx.cookies(SERVICE_URLS[service])]
        if 'c_user' not in _names:
            try:
                btn=pg.get_by_role('button', name='Log in')
                await btn.first.click(timeout=5000)
            except Exception:
                try:
                    await pg.evaluate("document.querySelector('form').requestSubmit ? document.querySelector('form').requestSubmit() : document.querySelector('form').submit()")
                except Exception:
                    pass
        await pg.wait_for_timeout(6000)
        names = [c['name'] for c in await ctx.cookies(SERVICE_URLS[service])]
        if 'c_user' in names and 'xs' in names:
            return 'SEEDED'
        body = (await pg.inner_text('body'))[:2000].lower()
        if any(k in body for k in ('checkpoint', 'two-factor', 'authentication code', 'confirm your identity', 'enter the code')):
            return 'CHECKPOINT_REACHED'
        return 'LOGIN_NOT_CONFIRMED'
def main():
    host = os.environ.get('FLEET_KISTA_HOST')
    if not host:
        print('SEED_STATUS: KISTA_UNREACHABLE (FLEET_KISTA_HOST not set - config, never code)')
        return
    dry = '--dry-run' in sys.argv
    service = 'facebook' if dry else sys.argv[1]
    if not kista_status_ok(host):
        print('SEED_STATUS: KISTA_UNREACHABLE'); return
    creds = None if dry else kista_pull(host, service)
    if not dry and creds is None:
        print('SEED_STATUS: PARSE_FAILED'); return
    print('SEED_STATUS:', asyncio.run(seed(service, creds)))
if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Agent harness for Yrsa's Camoufox fleet profile.
Subcommands: health, persist-cycle
Run with fleet venv python. No credentials handled here.
"""
import asyncio, json, os, sys, time
HOME = os.path.expanduser('~')
PROFILE = f'{HOME}/agent-browsers/profiles/yrsa-camoufox'

async def _health_one(ctx, url):
    pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
    try:
        await pg.goto(url, wait_until='domcontentloaded', timeout=60000)
    except Exception as e:
        return pg, f'navigation_error: {e}'
    await pg.wait_for_timeout(3500)
    return pg, None

async def health():
    from camoufox.async_api import AsyncCamoufox
    result = {}
    async with AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE) as ctx:
        # Facebook
        pg, err = await _health_one(ctx, 'https://www.facebook.com/')
        if err:
            result['facebook'] = {'state': 'unknown', 'identity': None, 'detail': err}
        else:
            body = ''
            try: body = (await pg.inner_text('body'))[:6000]
            except Exception: pass
            has_login = bool(await pg.query_selector('input[name=email]')) and bool(await pg.query_selector('input[name=pass]'))
            cookies = [c['name'] for c in await ctx.cookies('https://www.facebook.com/')]
            identity = None
            if 'Yrsa Freydisdottir' in body:
                identity = 'Yrsa Freydisdottir'
            if has_login:
                state = 'signed_out'
            elif 'c_user' in cookies:
                state = 'signed_in'
                if not identity:
                    # try aria-label profile elements
                    try:
                        identity = await pg.evaluate("""() => { const els=[...document.querySelectorAll('[aria-label]')]; const m=els.find(e=>/profile|account/i.test(e.getAttribute('aria-label')||'')); return m ? (m.getAttribute('aria-label')||null) : null; }""")
                    except Exception: pass
            else:
                state = 'signed_out' if ('Log in' in body or 'Log In' in body or 'login' in body.lower()[:2000]) else 'unknown'
            result['facebook'] = {'state': state, 'identity': identity}
        # Google
        pg2 = await ctx.new_page()
        try:
            await pg2.goto('https://myaccount.google.com/', wait_until='domcontentloaded', timeout=60000)
            await pg2.wait_for_timeout(3500)
            url_now = pg2.url
            body2 = ''
            try: body2 = (await pg2.inner_text('body'))[:6000]
            except Exception: pass
            cookies_g = [c['name'] for c in await ctx.cookies('https://myaccount.google.com/')]
            has_email_input = bool(await pg2.query_selector('input[type=email]'))
            if 'accounts.google.com' in url_now and ('signin' in url_now or has_email_input):
                gstate = 'signed_out'; gident = None
            elif 'SID' in cookies_g:
                gstate = 'signed_in'; gident = None
                if 'Yrsa' in body2: gident = 'Yrsa Freydisdottir'
            elif has_email_input or 'Sign in' in body2:
                gstate = 'signed_out'; gident = None
            else:
                gstate = 'signed_out' if 'SID' not in cookies_g else 'signed_in'; gident = None
            result['google'] = {'state': gstate, 'identity': gident}
        except Exception as e:
            result['google'] = {'state': 'unknown', 'identity': None, 'detail': str(e)}
    print(json.dumps(result))

async def persist_cycle():
    from camoufox.async_api import AsyncCamoufox
    value = str(int(time.time()))
    # launch 1: set
    async with AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE) as ctx:
        pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await pg.goto('https://example.org', wait_until='domcontentloaded', timeout=60000)
        await pg.wait_for_timeout(1000)
        exp = int(time.time()) + 86400*30
        await ctx.add_cookies([{'name': 'abf_test', 'value': value, 'domain': 'example.org', 'path': '/', 'expires': exp, 'httpOnly': False, 'secure': False, 'sameSite': 'Lax'}])
        await pg.evaluate(f"document.cookie = 'abf_test={value}; path=/; max-age=2592000'")
        await pg.evaluate(f"localStorage.setItem('abf_test', '{value}')")
    await asyncio.sleep(2)
    # launch 2: read back
    read_cookie = None; read_ls = None
    async with AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE) as ctx:
        pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await pg.goto('https://example.org', wait_until='domcontentloaded', timeout=60000)
        await pg.wait_for_timeout(1000)
        for c in await ctx.cookies('https://example.org'):
            if c['name'] == 'abf_test': read_cookie = c['value']
        try: read_ls = await pg.evaluate("localStorage.getItem('abf_test')")
        except Exception as e: read_ls = f'error:{e}'
    ok = (read_cookie == value and read_ls == value)
    print(('PERSIST_OK' if ok else 'PERSIST_FAIL') + f' expected={value} cookie={read_cookie} localStorage={read_ls}')


import subprocess, tarfile, shutil, glob
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(BASE, 'state')
SNAP_DIR = os.path.join(BASE, 'snapshots')

async def read_marker():
    from camoufox.async_api import AsyncCamoufox
    async with AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE) as ctx:
        pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await pg.goto('https://example.org', wait_until='domcontentloaded', timeout=60000)
        await pg.wait_for_timeout(1000)
        rc=None
        for c in await ctx.cookies('https://example.org'):
            if c['name']=='abf_test': rc=c['value']
        ls=None
        try: ls=await pg.evaluate("localStorage.getItem('abf_test')")
        except Exception as e: ls=f'error:{e}'
        print(f'MARKER cookie={rc} localStorage={ls}')

async def export_state():
    from camoufox.async_api import AsyncCamoufox
    os.makedirs(STATE_DIR, exist_ok=True)
    out = os.path.join(STATE_DIR, 'storage_state.json')
    async with AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=PROFILE) as ctx:
        pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await pg.goto('https://example.org', wait_until='domcontentloaded', timeout=60000)
        await pg.wait_for_timeout(800)
        await ctx.storage_state(path=out)
    import json as _j
    d=_j.load(open(out))
    names=sorted(set(c['name'] for c in d.get('cookies',[])))
    origins=d.get('origins',[])
    print(f"EXPORT_OK path={out} cookie_count={len(d.get('cookies',[]))} cookie_names={names} origins={len(origins)}")

async def import_state():
    import json as _j
    path = os.path.join(STATE_DIR, 'storage_state.json')
    if not os.path.exists(path): print('IMPORT_FAIL no_state_file'); return
    d=_j.load(open(path))
    fresh = os.path.join(STATE_DIR, 'fresh-profile')
    shutil.rmtree(fresh, ignore_errors=True); os.makedirs(fresh, exist_ok=True)
    from camoufox.async_api import AsyncCamoufox
    matched_cookie=False; matched_ls=False; cookie_names=[]
    async with AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=fresh) as ctx:
        if d.get('cookies'):
            try: await ctx.add_cookies(d['cookies'])
            except Exception as e: print(f'add_cookies_warn={e}')
        pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
        expected=None
        for origin in d.get('origins',[]):
            url=origin.get('origin')
            items={i['name']:i['value'] for i in origin.get('localStorage',[])}
            if 'abf_test' in items: expected=items['abf_test']
            try:
                await pg.goto(url, wait_until='domcontentloaded', timeout=60000); await pg.wait_for_timeout(600)
                for k,v in items.items():
                    await pg.evaluate(f"localStorage.setItem({k!r}, {v!r})")
            except Exception as e: print(f'origin_warn={url}:{e}')
        await pg.goto('https://example.org', wait_until='domcontentloaded', timeout=60000); await pg.wait_for_timeout(800)
        for c in await ctx.cookies('https://example.org'):
            cookie_names.append(c['name'])
            if c['name']=='abf_test' and expected and c['value']==expected: matched_cookie=True
        try:
            ls=await pg.evaluate("localStorage.getItem('abf_test')")
            matched_ls = (ls==expected and expected is not None)
        except Exception: pass
    ok = matched_cookie and matched_ls
    print(('IMPORT_OK' if ok else 'IMPORT_FAIL')+f" fresh_profile={fresh} cookie_names={sorted(set(cookie_names))} cookie_matched={matched_cookie} localStorage_matched={matched_ls}")

def snapshot():
    os.makedirs(SNAP_DIR, exist_ok=True)
    ts=time.strftime('%Y%m%d-%H%M%S')
    out=os.path.join(SNAP_DIR, f'{ts}.tar')
    r=subprocess.run(['tar','-cf',out,'-C',os.path.join(HOME,'agent-browsers/profiles'),'yrsa-camoufox'], capture_output=True, text=True)
    if r.returncode!=0: print(f'SNAPSHOT_FAIL {r.stderr[:500]}'); return
    print(f'SNAPSHOT_OK path={out} size={os.path.getsize(out)}')

def restore(path):
    if not path or not os.path.exists(path): print('RESTORE_FAIL no_file'); return
    profiles=os.path.join(HOME,'agent-browsers/profiles')
    target=os.path.join(profiles,'yrsa-camoufox')
    bak=os.path.join(SNAP_DIR, f'backup-{time.strftime("%Y%m%d-%H%M%S")}')
    os.makedirs(SNAP_DIR, exist_ok=True)
    shutil.move(target, os.path.join(bak,'yrsa-camoufox')) if False else None
    # atomic-ish swap: move current aside into snap dir, extract, keep backup path printed
    os.makedirs(bak, exist_ok=True)
    shutil.move(target, os.path.join(bak,'yrsa-camoufox'))
    os.makedirs(target, exist_ok=True)
    r=subprocess.run(['tar','-xf',path,'-C',profiles], capture_output=True, text=True)
    if r.returncode!=0: print(f'RESTORE_FAIL {r.stderr[:500]} backup={bak}'); return
    print(f'RESTORE_OK restored={path} backup_of_pre_restore={bak}')

def main():
    if len(sys.argv) < 2:
        print('usage: harness.py health|persist-cycle'); return 2
    if sys.argv[1] == 'health': asyncio.run(health())
    elif sys.argv[1] == 'persist-cycle': asyncio.run(persist_cycle())
    elif sys.argv[1] == 'read-marker': asyncio.run(read_marker())
    elif sys.argv[1] == 'export-state': asyncio.run(export_state())
    elif sys.argv[1] == 'import-state': asyncio.run(import_state())
    elif sys.argv[1] == 'snapshot': snapshot()
    elif sys.argv[1] == 'restore': restore(sys.argv[2] if len(sys.argv)>2 else None)
    else: print('unknown subcommand'); return 2
if __name__ == '__main__':
    sys.exit(main() or 0)

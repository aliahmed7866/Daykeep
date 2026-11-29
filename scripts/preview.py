"""Isolated development preview; never uses the owner's real data directory."""
import os
import hashlib
import json
import secrets
import time
from datetime import date, timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['DAYKEEP_DATA_DIR'] = str(ROOT / '.preview-data')
os.environ['DAYKEEP_ALLOW_REMOTE_SETUP'] = '1'
os.environ['DAYKEEP_TRUST_PROXY'] = '1'
os.environ['DAYKEEP_ALLOWED_HOSTS'] = '*'


def preview_app():
    """Synthetic-data QA app. Never shipped as the normal server entry point."""
    from fastapi.responses import JSONResponse, HTMLResponse
    from daykeep.app import create_app, _password_hash
    from daykeep.db import utcnow
    app = create_app(start_worker=False)
    repo = app.state.repo
    if not repo.has_password():
        with repo.connection() as con:
            con.execute('INSERT INTO auth VALUES(1,?)', (_password_hash(secrets.token_urlsafe(40)),))
    if not repo.get('demo_state', 'seeded'):
        today = date.today()
        document = repo.ingest_document('Example-broadband-bill.txt',
            ('EXAMPLE DOCUMENT — demonstration only\nNorthline Broadband\n'
             'Total due: GBP 32.00\nPayment due: ' + (today + timedelta(days=3)).isoformat()).encode())
        receipt = repo.ingest_document('Example-headphones-receipt.txt',
            'EXAMPLE DOCUMENT — demonstration only\nSoundroom\nHeadphones\nTotal: GBP 89.00\nCheck retailer policy for return and warranty dates.'.encode())
        for identifier, kind, title, merchant, amount, offset, recurrence, doc in [
            ('demo-bill', 'bill', 'Broadband payment', 'Northline', 3200, 3, 'monthly', document['id']),
            ('demo-subscription', 'subscription', 'Music subscription', 'Example Music', 1099, 5, 'monthly', None),
            ('demo-return', 'return', 'Return headphones', 'Soundroom', 8900, 2, 'none', receipt['id']),
            ('demo-warranty', 'warranty', 'Headphones warranty', 'Soundroom', None, 330, 'none', receipt['id']),
            ('demo-task', 'task', 'Review home insurance renewal', '', None, 8, 'none', None),
        ]:
            repo.save('items', {'id':identifier,'kind':kind,'title':title,'merchant':merchant,
                'amount_minor':amount,'currency':'GBP','due_date':(today+timedelta(days=offset)).isoformat(),
                'recurrence':recurrence,'status':'active','notes':'Synthetic demonstration record.',
                'document_id':doc,'confirmed':True,'anchor_day':(today+timedelta(days=offset)).day,
                'created_at':utcnow(),'updated_at':utcnow()})
        repo.notify('Your paperwork is together', 'Example reminder: the headphones receipt is linked to both the return and warranty.',
                    item_id='demo-return', document_id=receipt['id'], dedupe_key='demo-welcome')
        repo.save('demo_state', {'id':'seeded'})

    @app.middleware('http')
    async def demo_context(request, call_next):
        response = await call_next(request)
        if request.url.path == '/api/state' and response.status_code == 200:
            payload = json.loads(b''.join([part async for part in response.body_iterator]))
            payload['capabilities']['demo'] = True
            headers = {key: value for key,value in response.headers.items() if key.lower() not in {'content-length','content-type'}}
            response = JSONResponse(payload, headers=headers)
        if request.url.path == '/':
            raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            with repo.connection() as con:
                con.execute('DELETE FROM sessions WHERE expires<?', (time.time(),))
                con.execute('INSERT INTO sessions VALUES(?,?,?)', (hashlib.sha256(raw.encode()).hexdigest(), csrf, time.time()+86400))
            response.set_cookie('daykeep_session', raw, httponly=True, secure=request.url.scheme=='https', samesite='strict')
            response.headers['X-Frame-Options'] = 'SAMEORIGIN'
            response.headers['Content-Security-Policy'] = response.headers.get('Content-Security-Policy','').replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        if request.url.path == '/preview-mobile':
            response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'unsafe-inline'; frame-src 'self'"
        return response

    @app.get('/preview-mobile')
    def mobile_preview():
        return HTMLResponse('''<!doctype html><html><head><title>Daykeep mobile preview</title>
        <style>body{margin:0;background:#dce5e7;font-family:system-ui;display:grid;place-items:center;min-height:100vh}main{text-align:center;padding:20px}p{color:#30454c;font-size:14px}iframe{width:390px;height:844px;border:0;border-radius:25px;box-shadow:0 15px 60px #142d3033;background:white}</style>
        </head><body><main><p>Daykeep · 390px mobile viewport · synthetic demo data</p><iframe title="Daykeep mobile app" src="/"></iframe></main></body></html>''')
    return app

if __name__ == '__main__':
    import argparse
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=int(os.environ.get('PORT', '3000')))
    args, _ = parser.parse_known_args()
    uvicorn.run(preview_app(), host=args.host,
                port=args.port, proxy_headers=True,
                forwarded_allow_ips='*')

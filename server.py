"""Local-only HTTP transport. The browser never receives the API token."""
import sys,os,threading,hashlib
from pathlib import Path
from flask import Flask,request,jsonify
from werkzeug.serving import make_server
from engine import Engine
from crm import CRM

ROOT=Path(__file__).resolve().parent

def build(engine):
    app=Flask(__name__,static_folder=str(ROOT/'static'))
    app.config.update(TRUSTED_HOSTS=['localhost','127.0.0.1'],MAX_CONTENT_LENGTH=16384)
    @app.before_request
    def guard():
        if request.method=='POST':
            if (not request.is_json or request.headers.get('Origin')!=request.host_url.rstrip('/')
                or request.headers.get('Sec-Fetch-Site','same-origin')!='same-origin'):
                return jsonify(error='Use the review app on this computer.'),403
    @app.after_request
    def headers(resp):
        resp.headers['Cache-Control']='no-store'
        resp.headers['X-Content-Type-Options']='nosniff'
        resp.headers['X-Frame-Options']='DENY'
        resp.headers.setdefault('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        return resp
    @app.get('/')
    def index(): return app.send_static_file('index.html')
    @app.get('/state')
    def state(): return jsonify(engine.state())
    @app.post('/<action>')
    def post(action):
        try:
            body=request.get_json()
            if not isinstance(body,dict): raise ValueError('Expected an object.')
            if action=='sync': return jsonify(engine.sync())
            if action=='reset': return jsonify(engine.reset())
            if action=='decision' and set(body)<={'id','decision','reason'}:
                return jsonify(engine.decide(body.get('id'),body.get('decision'),body.get('reason','')))
            return jsonify(error='Unknown action or unexpected fields.'),400
        except (ValueError,RuntimeError) as e: return jsonify(error=str(e)),409
        except Exception:
            app.logger.exception('Local operation failed')
            return jsonify(error='Could not complete the operation. Inspect the local log and sync before retrying.'),500
    return app

def main(token,args):
    action=args[0] if args else 'practice'
    if action not in ('serve','practice','sync'): raise SystemExit('Use practice, serve or sync.')
    if action=='sync' and not token: raise SystemExit('Set BH_TOKEN for daily sync.')
    live=bool(token) and action!='practice'
    api=CRM(token) if live else None
    key='-'+hashlib.sha256(token.encode()).hexdigest()[:12] if live else ''
    e=Engine(ROOT,api,key)
    if not e.state() or action=='sync':
        s=e.sync()
        print(len(s['locations']),'communities,',len(s['accounts']),'accounts,',
              sum(x['status']=='pending' for x in s['proposals']),'pending.')
    if action=='sync': return
    app=build(e)
    if live:
        practice=Engine(ROOT)
        if not practice.state(): practice.sync()
        try:
            preview=make_server('127.0.0.1',8766,build(practice),threaded=True)
            threading.Thread(target=preview.serve_forever,daemon=True).start()
        except (SystemExit,OSError): print('Practice port already in use.')
    port=8765 if live else 8766
    print(f'Open http://127.0.0.1:{port} · {e.mode}',flush=True)
    app.run(host='127.0.0.1',port=port,debug=False,use_reloader=False,threaded=True)

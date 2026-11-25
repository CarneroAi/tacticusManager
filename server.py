import base64, ctypes, datetime, json, os, threading, time, urllib.error, urllib.request
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT=Path(__file__).resolve().parent; DATA=ROOT/'data'; STORE=DATA/'state.json'; PORT=65501; API='https://api.tacticusgame.com/api/v1'
DATA.mkdir(exist_ok=True)
lock=threading.RLock()
def fresh(): return {'apiKey':'','guild':{},'raid':{},'syncedAt':None,'syncError':'','nicknames':{},'warActions':{},'records':[]}
def load():
 try:
  d=json.loads(STORE.read_text(encoding='utf-8')); base=fresh(); base.update(d); return base
 except Exception:return fresh()
state=load()
class BLOB(ctypes.Structure): _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_byte))]
def crypt(value, decrypt=False):
 raw=base64.b64decode(value[6:]) if decrypt else value.encode('utf-8'); buf=ctypes.create_string_buffer(raw); src=BLOB(len(raw),ctypes.cast(buf,ctypes.POINTER(ctypes.c_byte))); out=BLOB()
 fn=ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
 if decrypt:
  ok=fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(out))
 else: ok=fn(ctypes.byref(src),'Tacticus Management',None,None,None,1,ctypes.byref(out))
 if not ok: raise OSError('Windows DPAPI encryption error')
 try:
  data=ctypes.string_at(out.pbData,out.cbData)
  return data.decode('utf-8') if decrypt else 'dpapi:'+base64.b64encode(data).decode('ascii')
 finally:ctypes.windll.kernel32.LocalFree(out.pbData)
def save():
 with lock: STORE.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
def api(path,key=None):
 if key is None: key=crypt(state.get('apiKey',''),True) if state.get('apiKey') else ''
 if not key: raise ValueError('API-ключ ещё не добавлен.')
 req=urllib.request.Request(API+path,headers={'X-API-KEY':key,'Accept':'application/json','User-Agent':'TacticusGuildTools/0.1'})
 try:
  with urllib.request.urlopen(req,timeout=25) as r:return json.loads(r.read().decode('utf-8'))
 except urllib.error.HTTPError as e:
  if e.code in (401,403):raise ValueError('API отклонил ключ. Проверьте, что у него есть разрешения Guild и Guild Raid, а владелец — лидер или соруководитель.') from None
  raise ValueError('Официальный Tacticus API вернул ошибку HTTP '+str(e.code)+'.') from None
 except (urllib.error.URLError,TimeoutError):raise ValueError('Не удалось связаться с официальным Tacticus API.') from None
def sync():
 try:
  g=api('/guild').get('guild',{}); raid=api('/guildRaid')
  with lock:
   state['guild']=g; state['raid']=raid; state['syncedAt']=datetime.datetime.now().astimezone().isoformat(timespec='seconds'); state['syncError']=''; save()
 except Exception as e:
  with lock:state['syncError']=str(e); save()
def periodic():
 while True: time.sleep(300); sync()
def safe_state():
 with lock:
  g=state.get('guild') or {}; raid=state.get('raid') or {}; nick=state.get('nicknames',{}); war=state.get('warActions',{}); entries=raid.get('entries') or []; rc={}
  for item in entries:
   uid=str(item.get('userId','')); rc[uid]=rc.get(uid,0)+1
  members=[]
  for m in g.get('members',[]):
   uid=str(m.get('userId','')); members.append({'userId':uid,'nickname':nick.get(uid,''),'level':m.get('level','—'),'role':m.get('role',''), 'lastActivityOn':m.get('lastActivityOn'),'war':int(war.get(uid,0) or 0),'raids':rc.get(uid,0)})
  return {'guild':{'name':g.get('name',''), 'tag':g.get('guildTag',''), 'level':g.get('level',''),'members':members},'season':raid.get('season'), 'raidEntries':len(entries), 'syncedAt':state.get('syncedAt'),'syncError':state.get('syncError'),'hasKey':bool(state.get('apiKey')),'records':state.get('records',[])}
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def send_json(self,obj,status=200):
  raw=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
 def do_GET(self):
  if self.path=='/api/state':self.send_json(safe_state()); return
  if self.path=='/':self.path='/index.html'
  f=(ROOT/'static'/self.path.lstrip('/')).resolve()
  if ROOT/'static' not in f.parents or not f.is_file():self.send_error(404); return
  data=f.read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8' if f.suffix=='.html' else 'text/'+('javascript' if f.suffix=='.js' else 'css')+'; charset=utf-8'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
 def do_POST(self):
  try:
   size=int(self.headers.get('Content-Length','0')); d=json.loads(self.rfile.read(size) or b'{}')
   if self.path=='/api/settings':
    key=str(d.get('apiKey','')).strip()
    if not key and not state.get('apiKey'):raise ValueError('Введите API-ключ.')
    if key:
     test=api('/guild',key); raid=api('/guildRaid',key)
     with lock:state['apiKey']=crypt(key); state['guild']=test.get('guild',{});state['raid']=raid;state['syncedAt']=datetime.datetime.now().astimezone().isoformat(timespec='seconds');state['syncError']='';save()
    else: sync()
    self.send_json({'ok':True,'state':safe_state()});return
   if self.path=='/api/sync':sync(); self.send_json({'ok':not state.get('syncError'),'state':safe_state()});return
   if self.path=='/api/war/reset':
    with lock:state['warActions']={};save()
    self.send_json({'ok':True,'state':safe_state()});return
   if self.path=='/api/nickname':
    uid=str(d.get('userId','')); name=str(d.get('nickname','')).strip()[:40]
    if not uid:raise ValueError('Нет идентификатора участника.')
    with lock:
     if name:state['nicknames'][uid]=name
     else:state['nicknames'].pop(uid,None)
     save()
    self.send_json({'ok':True,'state':safe_state()});return
   if self.path=='/api/war':
    uid=str(d.get('userId','')); n=max(0,min(99,int(d.get('count',0))))
    with lock:state['warActions'][uid]=n;save()
    self.send_json({'ok':True,'state':safe_state()});return
   if self.path=='/api/record':
    kind=d.get('kind'); uid=str(d.get('userId','')); description=str(d.get('description','')).strip()[:300]
    if kind not in ('violation','warning') or not uid or not description:raise ValueError('Выберите участника и укажите описание.')
    with lock:state['records'].insert(0,{'id':str(int(time.time()*1000)),'kind':kind,'userId':uid,'description':description,'created':datetime.datetime.now().astimezone().isoformat(timespec='seconds')});save()
    self.send_json({'ok':True,'state':safe_state()});return
   if self.path=='/api/record/delete':
    with lock:state['records']=[r for r in state.get('records',[]) if r.get('id')!=str(d.get('id'))];save()
    self.send_json({'ok':True,'state':safe_state()});return
   self.send_error(404)
  except Exception as e:self.send_json({'error':str(e)},400)
if __name__=='__main__':
 if state.get('apiKey') and not state.get('guild'): sync()
 threading.Thread(target=periodic,daemon=True).start()
 print('Tacticus Management listening on http://127.0.0.1:%d'%PORT,flush=True)
 ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()

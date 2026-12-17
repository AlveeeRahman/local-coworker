import sqlite3, json, sys, datetime
import os, pathlib
HOME=os.environ.get('HERMES_HOME') or str(pathlib.Path(__file__).resolve().parents[2])
c=sqlite3.connect(f'file:{HOME}/state.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
n=int(sys.argv[1]) if len(sys.argv)>1 else 1
for s in reversed(c.execute("select * from sessions order by started_at desc limit ?",(n,)).fetchall()):
    ms=c.execute("select role,tool_name,tool_calls,timestamp,length(content) lc,length(coalesce(reasoning,'')||coalesce(reasoning_content,'')) lr from messages where session_id=? order by id",(s['id'],)).fetchall()
    print('===',s['id'][:12],s['model'],datetime.datetime.fromtimestamp(s['started_at']).strftime('%H:%M:%S'),'in',s['input_tokens'],'out',s['output_tokens'],'cache',s['cache_read_tokens'])
    prev=None; mt=tt=0; calls=0; rc=0
    for m in ms:
        dt=(m['timestamp']-prev) if prev else 0; prev=m['timestamp']; names=''
        if m['tool_calls']:
            try:
                names=','.join((t.get('function',{}).get('name','?')+':'+json.loads(t['function'].get('arguments') or '{}').get('calls',[{}])[0].get('name','') if t.get('function',{}).get('name')=='tool_call' else t.get('function',{}).get('name','?')) for t in json.loads(m['tool_calls']))
            except Exception as e: names='?'
        if m['role']=='assistant': mt+=dt; calls+=1; rc+=m['lr']
        elif m['role']=='tool': tt+=dt
        print(f"  {m['role'][:5]:5} +{dt:6.1f}s content={m['lc'] or 0:6} reasoning={m['lr']:5} {m['tool_name'] or ''} {names}")
    print(f'  TOTAL model {mt:.0f}s / {calls} calls = {mt/max(calls,1):.1f}s per call; tools {tt:.1f}s; reasoning chars {rc}')

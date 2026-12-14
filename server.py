import os,random,secrets,math,time
from flask import Flask,send_from_directory,request
from flask_socketio import SocketIO,emit,join_room
app=Flask(__name__,static_folder='static'); io=SocketIO(app,async_mode='threading'); rooms={}; sessions={}
@app.route('/')
def home(): return send_from_directory('static','index.html')
def state(r):
 a=rooms[r]; io.emit('state',dict(players=[{k:v for k,v in p.items() if k not in ('role','token','sid')} for p in a['players'].values()],phase=a['phase'],host=a['host'],code=r,bodies=a['bodies'],sabotage=a['sabotage'],winner=a['winner'],settings=a['settings']),to=r)
def ctx():
 x=sessions.get(request.sid); return (rooms[x[0]],x[0],x[1]) if x and x[0] in rooms else (None,None,None)
def check(a):
 if a['phase'] not in ('play','meeting'):return
 p=list(a['players'].values()); i=sum(x['alive'] and x['role']=='impostor' for x in p); c=sum(x['alive'] and x['role']=='crew' for x in p)
 if not i or all(x['tasks']>=4 for x in p if x['role']=='crew'):a['winner']='Crew';a['phase']='end'
 elif i>=c:a['winner']='Impostors';a['phase']='end'
@io.on('enter')
def enter(d):
 r=str(d.get('code','')).upper(); token=str(d.get('token','')); name=str(d.get('name','Player'))[:20]
 if d.get('create'):
  r=secrets.token_hex(3).upper();rooms[r]=dict(players={},host=None,phase='lobby',bodies=[],sabotage=None,winner=None,settings={'impostors':1},votes={})
 if r not in rooms:return emit('error_msg','Room not found')
 a=rooms[r]; p=next((p for p in a['players'].values() if p['token']==token and token),None)
 if not p:
  if a['phase']!='lobby' or len(a['players'])>=15:return emit('error_msg','Room unavailable')
  id=secrets.token_hex(5);p=dict(id=id,name=name,token=secrets.token_hex(16),x=1200,y=800,alive=True,role='crew',tasks=0,done=[],color=len(a['players']),online=True,last=0);a['players'][id]=p
  if not a['host']:a['host']=id
 p['sid']=request.sid;p['online']=True;sessions[request.sid]=(r,p['id']);join_room(r);emit('joined',dict(code=r,id=p['id'],token=p['token'],role=p['role']));state(r)
@io.on('disconnect')
def disc():
 a,r,i=ctx();sessions.pop(request.sid,None)
 if a and a['players'][i].get('sid')==request.sid:a['players'][i]['online']=False;state(r)
@io.on('act')
def act(d):
 a,r,i=ctx()
 if not a:return
 p=a['players'][i]; t=d.get('type'); now=time.time()
 if t=='chat':io.emit('chat',{'name':p['name'],'text':str(d.get('text',''))[:300]},to=r if p['alive'] else request.sid);return
 if t=='settings' and i==a['host'] and a['phase']=='lobby':a['settings']['impostors']=max(1,min(3,int(d.get('n',1))))
 if t=='kick' and i==a['host'] and a['phase']=='lobby':
  target=d.get('target');q=a['players'].get(target)
  if q and target!=i:io.emit('error_msg','Removed by host',to=q['sid']);sessions.pop(q['sid'],None);io.server.leave_room(q['sid'],r);del a['players'][target]
 if t=='start' and i==a['host'] and a['phase'] in ('lobby','end'):
  if len(a['players'])<4:return emit('error_msg','Need at least 4 players')
  a.update(phase='play',bodies=[],sabotage=None,winner=None,votes={}); ids=random.sample(list(a['players']),min(a['settings']['impostors'],(len(a['players'])-1)//2))
  for q in a['players'].values():q.update(role='impostor' if q['id'] in ids else 'crew',alive=True,tasks=0,done=[],x=1200,y=800,last=0);io.emit('role',q['role'],to=q['sid'])
 if a['phase']=='play':
  if t=='move':
   dx=max(-1,min(1,float(d.get('dx',0))));dy=max(-1,min(1,float(d.get('dy',0))));p['x']=max(25,min(2375,p['x']+dx*8));p['y']=max(25,min(1575,p['y']+dy*8))
  if t=='task' and p['role']=='crew':
   for j,(x,y) in enumerate([(250,250),(2150,250),(250,1350),(2150,1350)]):
    if math.hypot(p['x']-x,p['y']-y)<65 and j not in p['done']:p['done'].append(j);p['tasks']=len(p['done']);break
  if p['alive']:
   if t=='kill' and p['role']=='impostor' and now-p['last']>15:
    q=next((q for q in a['players'].values() if q['alive'] and q['role']=='crew' and math.hypot(p['x']-q['x'],p['y']-q['y'])<65),None)
    if q:q['alive']=False;p['last']=now;a['bodies'].append({'x':q['x'],'y':q['y']})
   if t=='vent' and p['role']=='impostor' and min(math.hypot(p['x']-x,p['y']-800) for x in (250,2150))<65:p['x']=2150 if p['x']<1200 else 250;p['y']=800
   if t=='sabotage' and p['role']=='impostor':a['sabotage']=d.get('kind') if d.get('kind') in ('lights','oxygen','doors') else 'lights'
   if t=='repair' and math.hypot(p['x']-1200,p['y']-250)<65:a['sabotage']=None
   if t=='meeting' and (math.hypot(p['x']-1200,p['y']-800)<75 or any(math.hypot(p['x']-b['x'],p['y']-b['y'])<75 for b in a['bodies'])):a['phase']='meeting';a['votes']={}
 if a['phase']=='meeting' and t=='vote' and p['alive'] and i not in a['votes']:
  v=d.get('target');
  if v=='skip' or v in a['players'] and a['players'][v]['alive']:a['votes'][i]=v
  if len(a['votes'])>=sum(q['alive'] and q['online'] for q in a['players'].values()):
   from collections import Counter
   counts=Counter(a['votes'].values()).most_common();v=counts[0][0]
   if v!='skip' and (len(counts)==1 or counts[0][1]>counts[1][1]):a['players'][v]['alive']=False
   a.update(phase='play',bodies=[],votes={})
 check(a);state(r)
@io.on('signal')
def signal(d):
 a,r,i=ctx()
 if a and d.get('target') in a['players']:io.emit('signal',{'from':i,'data':d.get('data')},to=a['players'][d['target']]['sid'])
if __name__=='__main__':io.run(app,host='0.0.0.0',port=int(os.getenv('PORT',8080)),allow_unsafe_werkzeug=True)

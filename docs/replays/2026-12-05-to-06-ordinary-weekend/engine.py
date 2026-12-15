import argparse, copy, fcntl, json, os, sys, tempfile
from pathlib import Path

ROLES = ('BJ','SH','LZ','YC','FZ')
SLOTS = ('morning','evening')
DATES = {1:'12-05',2:'12-06'}

def need(ok, message):
    if not ok: raise ValueError(message)

def words(x):
    return isinstance(x,str) and bool(x.strip())

def string_map(x):
    return isinstance(x,dict) and all(words(k) and words(v) for k,v in x.items())

def init(data):
    roles, move = data['roles'], data['move']
    need(set(roles)==set(ROLES),'initial roles must be BJ,SH,LZ,YC,FZ')
    need(set(move)=={'id','text'} and string_map(move) and not move['id'].startswith('msg:'),'invalid move')
    for r in ROLES:
        p = roles[r]
        need(words(p['name']) and bool(p['profile']), 'missing identity/profile: '+r)
        need(set(p['actors'])=={'1','2'} and string_map(p['actors']), 'missing day actor: '+r)
        need(all(string_map(p[k]) for k in ('known','open')),'invalid fact or commitment: '+r)
        need(not set(p['known']) & set(p['open']), 'overlapping initial IDs: '+r)
        need(all(not k.startswith('msg:') and k != move['id'] for k in [*p['known'],*p['open']]),'reserved initial ID: '+r)
        c = p['contacts']
        need(isinstance(c,list) and all(words(k) and k!=r for k in c) and len(set(c))==len(c),'invalid contacts: '+r)
    need(len({v for p in roles.values() for v in p['actors'].values()})==10,'actors must be distinct across roles and days')
    result = {'version':1,'initial':copy.deepcopy(data),'day':1,
            'roles':{r:{**{k:copy.deepcopy(roles[r][k]) for k in ('known','open')},'closed':{}} for r in ROLES},
            'mail':{},'history':{},'world':[{'date':DATES[1],'time':'08:00','synthetic_time':True,'visible_to':['YC'],**move}]}
    result['roles']['YC']['known'][move['id']]=move['text']
    return result

def packet(s,r,day):
    need(r in ROLES and day==s['day'] and day in DATES,'role/day unavailable')
    p = s['initial']['roles'][r]
    a = s['roles'][r]
    mail = [{k:m[k] for k in ('id','from','date','slot')} for m in s['mail'].values() if m['to']==r and not m['opened']]
    result = {'role':r,'actor':p['actors'][str(day)],'day':day,'date':DATES[day],'name':p['name'],'profile':p['profile'],
              'contacts':p['contacts'],'known':a['known'],'open':a['open'],'unread':mail}
    if r=='YC' and day==1:
        result['verified_world_updates']=s['world']
    return result

def unique_strings(xs):
    return isinstance(xs,list) and all(words(x) for x in xs) and len(xs)==len(set(xs))

def batch(s, outputs):
    need(isinstance(outputs,list) and len(outputs)==5 and all(isinstance(o,dict) for o in outputs),'batch must have five outputs')
    by={o['role']:o for o in outputs}
    need(set(by)==set(ROLES),'missing or repeated role')
    day=by['BJ']['day']
    need(type(day)==int and day in DATES,'invalid day')
    receipt=[by[r] for r in ROLES]
    if str(day) in s['history']:
        need(s['history'][str(day)]==receipt,'conflicting re-submission')
        return s
    need(day==s['day'],'wrong day')
    nxt=copy.deepcopy(s)
    for r in ROLES:
        o,p=by[r],packet(s,r,day)
        need(type(o['day'])==int and o['day']==day and o['actor']==p['actor'],'wrong authenticated actor/day: '+r)
        choices=o['decisions']
        need(isinstance(choices,list) and len(choices)==2 and all(isinstance(d,dict) for d in choices) and [d['slot'] for d in choices]==list(SLOTS),'expected ordered morning/evening: '+r)
        a=nxt['roles'][r]; unlocked=set(); seen_envelopes={m['id'] for m in p['unread']}
        for d in choices:
            slot=d['slot']
            marker=f'{DATES[day]}:{r}:{slot}'
            need(d['kind'] in ('act','defer') and words(d['action']),'missing decision: '+marker)
            need(all(unique_strings(d[k]) for k in ('uses','opens','close')),'invalid references: '+marker)
            allowed=set(a['known']) | set(a['open'])
            need(set(d['uses'])<=allowed,'unknown/not-yet-visible reference: '+marker)
            need(set(d['opens'])<=seen_envelopes-unlocked,'unavailable or repeated envelope: '+marker)
            need(set(d['close'])<=set(a['open']),'unknown or already closed commitment: '+marker)
            need(d['kind']=='act' or not (d['send'] or d['add'] or d['close'] or d['opens']),'defer cannot mutate state: '+marker)
            for k in d['close']: a['closed'][k]={'text':a['open'].pop(k),'at':marker}
            need(isinstance(d['add'],list) and isinstance(d['send'],list),'add/send must be arrays: '+marker)
            for item in d['add']:
                need(set(item)=={'id','text'} and string_map(item),'malformed commitment: '+marker)
                k=item['id']
                need(k not in allowed and k not in a['open'] and k not in a['closed'] and k != s['initial']['move']['id'] and not k.startswith('msg:'),'duplicate/reserved commitment ID: '+marker)
                a['open'][k]=item['text']
            for i,m in enumerate(d['send'],1):
                need(set(m)=={'to','text'} and m['to'] in p['contacts'] and words(m['text']),'unauthorized/invalid recipient: '+marker)
                k=f'msg:{marker}:{i}'
                nxt['mail'][k]={'id':k,'from':r,'to':m['to'],'text':m['text'],'date':DATES[day],'slot':slot,'opened':False}
            a['known'][f'own:{marker}']=d['action']
            unlocked.update(d['opens'])
        for k in sorted(unlocked):
            nxt['mail'][k]['opened']=True
            a['known'][k]=nxt['mail'][k]['text']
    nxt['history'][str(day)]=copy.deepcopy(receipt)
    nxt['day']+=1
    return nxt

def verify(s):
    need(set(s['history']) in (set(),{'1'},{'1','2'}),'out-of-order receipt log')
    replay=init(s['initial'])
    for day in sorted(s['history']): replay=batch(replay,s['history'][day])
    need(replay==s,'checkpoint does not match replay')
    return {'next_day':s['day'] if s['day']<=2 else None,'complete':s['day']==3,
            'decision_markers':[f'{DATES[int(day)]}:{o["role"]}:{d["slot"]}' for day,os in s['history'].items() for o in os for d in o['decisions']],
            'simulated_dispatches':len(s['mail']),'verified':True}

def read(path):
    def no_dup(pairs):
        d=dict(pairs); need(len(d)==len(pairs),'duplicate JSON key')
        return d
    return json.loads(Path(path).read_text(), object_pairs_hook=no_dup)

def save(path,data):
    directory=Path(path).resolve().parent
    fd,tmp=tempfile.mkstemp(dir=directory)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False); f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def selftest():
    base=init({'roles':{r:{'actors':{str(day):f'actor-{day}-{r}' for day in DATES},'name':r,'profile':'test', 'known':{'a':'fixture'},'open':{'keep':'fixture'},'contacts':[x for x in ROLES if x!=r]} for r in ROLES},'move':{'id':'move','text':'fixture move'}})
    def fixture(day):
        return [{'day':day,'role':r,'actor':f'actor-{day}-{r}','decisions':[{'slot':slot,'kind':'act','action':'fixture','uses':[],'opens':[],'send':[],'close':[],'add':[]} for slot in SLOTS]} for r in ROLES]
    def fails(state,ds):
        try: batch(state,ds)
        except ValueError: return
        raise AssertionError('invalid batch accepted')
    d1=fixture(1); d1[0]['decisions'][0]['send']=[{'to':'SH','text':'fixture seal'}]
    wrong=copy.deepcopy(d1); wrong[0]['decisions'][0]['uses']=['move']; fails(base,wrong)
    assert packet(base,'YC',1)['verified_world_updates'][0]['time']=='08:00'
    d1[3]['decisions'][0]['uses']=['move']; first=batch(base,d1)
    assert batch(first,d1)==first and verify(first)['next_day']==2
    env=packet(first,'SH',2)['unread'][0]; assert 'text' not in env and 'fixture seal' not in str(packet(first,'SH',2))
    d2=fixture(2); d2[1]['decisions'][0]['opens']=[env['id']]
    wrong=copy.deepcopy(d2); wrong[1]['decisions'][1]['uses']=[env['id']]; fails(first,wrong)
    wrong=copy.deepcopy(d2); wrong[0]['decisions'][0]['uses']=['unknown']; fails(first,wrong)
    wrong=copy.deepcopy(d2); wrong[0]['actor']='coordinator'; fails(first,wrong)
    fails(first,d2[:-1])
    d2[2]['decisions'][0]['close']=['keep']
    end=batch(first,d2); assert verify(end)['complete'] and end['roles']['LZ']['closed']['keep']['text']=='fixture'
    assert end['roles']['SH']['known'][env['id']]=='fixture seal'
    return {'selftest':'passed'}

def main(argv):
    p=argparse.ArgumentParser(); subs=p.add_subparsers(dest='cmd',required=True)
    for cmd,args in [('init',('initial','state')),('packet',('state','role','day')),('batch',('state','decisions')),('verify',('state',)),('selftest',())]:
        sub=subs.add_parser(cmd)
        for x in args: sub.add_argument(x,type=int if x=='day' else str)
    a=p.parse_args(argv)
    if a.cmd=='selftest': return selftest()
    if a.cmd=='packet':
        s=read(a.state); verify(s); return packet(s,a.role,a.day)
    if a.cmd=='verify': return verify(read(a.state))
    with open(a.state+'.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if a.cmd=='init':
            need(not Path(a.state).exists(),'state already exists'); s=init(read(a.initial)); save(a.state,s)
        else:
            old=read(a.state); verify(old); s=batch(old,read(a.decisions))
            if s!=old: save(a.state,s)
        return verify(s)

if __name__=='__main__':
    try: print(json.dumps(main(sys.argv[1:]),ensure_ascii=False,indent=2))
    except (ValueError,TypeError,AttributeError,KeyError,OSError) as e: sys.exit('validator: '+str(e))


"""Durable, forward-only, offline life simulation. System Python + SQLite."""
import argparse
import contextlib
import datetime as dt
import hashlib
import json
import secrets
import sqlite3
from pathlib import Path

FORMAT = "%Y-%m-%dT%H:%M:%SZ"
UTC = dt.timezone.utc
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS actors(id TEXT PRIMARY KEY,profile TEXT NOT NULL,contacts TEXT NOT NULL,state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resources(id TEXT PRIMARY KEY,owner TEXT NOT NULL,channel TEXT NOT NULL,audience TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS world(id TEXT PRIMARY KEY,resource TEXT NOT NULL,published TEXT NOT NULL,effective TEXT NOT NULL,expires TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mail(id TEXT PRIMARY KEY,sender TEXT NOT NULL,recipient TEXT NOT NULL,sent TEXT NOT NULL,text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS seen(actor TEXT,kind TEXT,id TEXT,at TEXT NOT NULL,PRIMARY KEY(actor,kind,id));
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,actor TEXT NOT NULL,due TEXT NOT NULL,context TEXT NOT NULL,
    retry TEXT NOT NULL,token TEXT,lease TEXT,snapshot TEXT,opened TEXT NOT NULL DEFAULT '[]',result TEXT,digest TEXT,attempts INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS due_jobs ON jobs(due,retry,actor);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_job ON jobs(actor) WHERE result IS NULL;
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,at TEXT NOT NULL,origin TEXT NOT NULL,kind TEXT NOT NULL,data TEXT NOT NULL);
"""
def j(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",",":"))
def r(x): return json.loads(x)
def need(ok, why):
    if not ok: raise ValueError(why)
def parse(v):
    need(isinstance(v,str),"UTC timestamp required")
    t=dt.datetime.strptime(v,FORMAT).replace(tzinfo=UTC)
    need(t.strftime(FORMAT)==v,"canonical UTC seconds required")
    return t
def plus(v,s): return (parse(v)+dt.timedelta(seconds=s)).strftime(FORMAT)
def now_utc(): return dt.datetime.now(UTC).strftime(FORMAT)
def from_sh(v): return (dt.datetime.fromisoformat(v).replace(tzinfo=dt.timezone(dt.timedelta(hours=8)))).astimezone(UTC).strftime(FORMAT)
def words(t, n=2800, empty=False):
    need(isinstance(t,str) and len(t)<=n and (empty or t.strip()),"invalid text")
    return t
def key(t):
    words(t,100)
    need(all(c.isascii() and (c.isalnum() or c in "-_.:") for c in t),"invalid identifier")
    return t
@contextlib.contextmanager
def tx(db, create=False):
    p=Path(db)
    if not create and not p.is_file(): raise ValueError("state file not initialized")
    c=sqlite3.connect(p,timeout=5,isolation_level=None)
    c.row_factory=sqlite3.Row
    try:
        if create:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")
    except BaseException:
        if c.in_transaction: c.execute("ROLLBACK")
        raise
    finally: c.close()
def clock(c, at):
    parse(at)
    m=c.execute("SELECT v FROM meta WHERE k='clock'").fetchone()
    need(m is not None and at>=m["v"],"operation would go backwards in simulation time")
    c.execute("UPDATE meta SET v=? WHERE k='clock'",(at,))
def event(c,eid,at,origin,kind,data):
    c.execute("INSERT INTO events VALUES(?,?,?,?,?)",(eid,at,origin,kind,j(data)))
def view_context(x):
    need(isinstance(x,dict) and set(x)=={"at","place","reason","channels"},"invalid next opportunity")
    parse(x["at"]); words(x["place"],100); words(x["reason"],240)
    channels=x["channels"]
    need(isinstance(channels,list) and len(channels)<=8, "invalid subscriptions")
    need(len(set(channels))==len(channels),"duplicate channels")
    for a in channels: key(a)
    return x
def queue(c,actor,context,eid):
    view_context(context)
    c.execute("INSERT INTO jobs(id,actor,due,context,retry) VALUES(?,?,?,?,?)",(eid,actor,context["at"],j(context),context["at"]))
def init(db, profiles, seed, cutoff, resources, mail=(), source_hash=None):
    parse(cutoff)
    need(set(profiles)==set(seed) and profiles,"seed and profiles disagree")
    with tx(db,create=True) as c:
        need(not c.execute("SELECT 1 FROM meta").fetchone(),"state already initialized")
        c.execute("INSERT INTO meta VALUES('clock',?)",(cutoff,))
        for a in sorted(seed):
            key(a)
            s=seed[a]; contacts=s["contacts"]; state=s["state"]
            need(isinstance(state,dict) and all(isinstance(k,str) and isinstance(v,str) for k,v in state.items()),"invalid actor state")
            need(len(state)<=48 and all(x in seed and x!=a for x in contacts),"invalid contacts or state")
            c.execute("INSERT INTO actors VALUES(?,?,?,?)",(a,j(profiles[a]),j(contacts),j(state)))
            if s.get("next"):
                need(s["next"]["at"]>cutoff,"seed job has to be after checkpoint")
                queue(c,a,s["next"],"seed-"+a)
        for a in resources:
            key(a["id"]); key(a["owner"]); key(a["channel"])
            need(all(x in seed for x in a["audience"]),"unknown audience")
            c.execute("INSERT INTO resources VALUES(?,?,?,?)",(a["id"],a["owner"],a["channel"],j(a["audience"])))
        for a in mail:
            key(a["id"])
            need(a["sender"] in seed and a["recipient"] in seed[a["sender"]]["contacts"],"invalid historical mail")
            need(parse(a["at"])<=parse(cutoff),"future historical mail")
            c.execute("INSERT INTO mail VALUES(?,?,?,?,?)",(a["id"],a["sender"],a["recipient"],a["at"],words(a["text"])))
            if a.get("read_at"):
                need(parse(a["at"])<=parse(a["read_at"])<=parse(cutoff),"invalid historical read")
                c.execute("INSERT INTO seen VALUES(?,?,?,?)",(a["recipient"],"mail",a["id"],a["read_at"]))
        event(c,"genesis",cutoff,"operator","genesis",{"source_sha256":source_hash})
def publish(db, *, principal, notice, now):
    """Trusted world ingress; actor providers receive no DB or publish capability."""
    need(set(notice)=={"id","resource","effective","expires","status","title","detail"},"invalid world notice")
    for k in ("id","resource"): key(notice[k])
    t=notice["effective"]; expire=notice["expires"]
    need(parse(t)<parse(expire) and parse(now)<parse(expire),"invalid effective interval")
    need(notice["status"] in ("restricted","open","closed"),"invalid world status")
    words(notice["title"],160); words(notice["detail"])
    with tx(db) as c:
        src=c.execute("SELECT * FROM resources WHERE id=?",(notice["resource"],)).fetchone()
        need(src is not None and src["owner"]==principal,"resource owner mismatch")
        prev=c.execute("SELECT * FROM world WHERE id=?",(notice["id"],)).fetchone()
        if prev:
            need(r(prev["payload"])==notice,"world event ID collision")
            return notice["id"]
        clock(c,now)
        c.execute("INSERT INTO world VALUES(?,?,?,?,?,?)",(notice["id"],notice["resource"],now,t,expire,j(notice)))
        event(c,"world-"+notice["id"],now,principal,"world",notice)
        return notice["id"]
def packet(c,row,at):
    a=row["actor"]; info=c.execute("SELECT * FROM actors WHERE id=?",(a,)).fetchone()
    context=r(row["context"]); envelopes=[]
    world = {}
    for w in c.execute("""SELECT w.*,z.channel,z.owner,z.audience FROM world w JOIN resources z ON w.resource=z.id
                       WHERE w.published<=? ORDER BY w.effective DESC,w.published DESC,w.rowid DESC""",(at,)):
        if w["channel"] not in context["channels"] or a not in r(w["audience"]): continue
        current, future = world.setdefault(w["resource"], [None,None])
        if w["effective"]<=at and current is None: world[w["resource"]][0]=w
        if w["effective"]>at and w["expires"]>at: world[w["resource"]][1]=w
    for current,future in world.values():
        for bucket,w in (("current",current),("upcoming",future)):
            if w is not None:
                envelopes.append({"kind":"world","id":w["id"],"channel":w["channel"],"resource":w["resource"],
                                  "published":w["published"],"phase":"last_known" if bucket=="current" and w["expires"]<=at else bucket})
    for m in c.execute("""SELECT m.* FROM mail m LEFT JOIN seen s ON s.actor=? AND s.kind='mail' AND s.id=m.id
                           WHERE m.recipient=? AND m.sent<? AND s.id IS NULL ORDER BY m.sent,m.id LIMIT 40""",(a,a,at)):
        envelopes.append({"kind":"mail","id":m["id"],"from":m["sender"],"sent":m["sent"]})
    owned=list(c.execute("SELECT at,data FROM events WHERE origin=? AND kind=\'decision\' ORDER BY rowid DESC LIMIT 3",(a,)))
    recent=[{"at":e["at"],"lived":r(e["data"])["decision"]["lived"],"action":r(e["data"])["decision"]["action"]} for e in reversed(owned)]
    return {"actor":a,"as_of":at,"queued_for":row["due"],"context":context,"recent":recent,
            "profile":r(info["profile"]),"state":r(info["state"]),"contacts":r(info["contacts"]),"envelopes":envelopes}
def claim(db_path: str, now: str, lease_seconds: int=300):
    need(type(lease_seconds) is int and 1<=lease_seconds<=7200,"invalid lease")
    with tx(db_path) as c:
        clock(c,now)
        q=c.execute("""SELECT * FROM jobs WHERE result IS NULL AND due<=? AND retry<=? AND (lease IS NULL OR lease<=?)
                    ORDER BY due,id LIMIT 1""",(now,now,now)).fetchone()
        if not q: return None
        pk=packet(c,q,now)
        token=secrets.token_hex(20)
        c.execute("""UPDATE jobs SET token=?,lease=?,snapshot=?,opened='[]',attempts=attempts+1 WHERE id=?""",
                  (token,plus(now,lease_seconds),j(pk),q["id"]))
        return {"actor":q["actor"],"job_id":q["id"],"token":token,"packet":pk}
def lease(c,job_id,token,now):
    q=c.execute("SELECT * FROM jobs WHERE id=?",(job_id,)).fetchone()
    need(q is not None and token and q["token"]==token,"lease mismatch")
    need(q["result"] is None and q["lease"]>now,"lease expired or complete")
    return q
def inspect(db_path: str, job_id: str, token: str, request_list, now: str):
    need(isinstance(request_list,list) and 0<len(request_list)<=10,"invalid inspection request")
    with tx(db_path) as c:
        clock(c,now); q=lease(c,job_id,token,now)
        pk=r(q["snapshot"]); prior=r(q["opened"])
        allowed={(x["kind"],x["id"]) for x in pk["envelopes"]}
        out=[]
        for e in request_list:
            need(isinstance(e,dict) and set(e)=={"kind","id"} and (e["kind"],e["id"]) in allowed,"item not visible to this actor")
            if e["kind"]=="mail":
                m=c.execute("SELECT * FROM mail WHERE id=?",(e["id"],)).fetchone()
                out.append({**e,"from":m["sender"],"sent":m["sent"],"text":m["text"]})
            else:
                w=c.execute("SELECT w.*,z.owner FROM world w JOIN resources z ON z.id=w.resource WHERE w.id=?",(e["id"],)).fetchone()
                phase=next(x["phase"] for x in pk["envelopes"] if (x["kind"],x["id"])==("world",e["id"]))
                out.append({**e,"owner":w["owner"],"published":w["published"],"phase":phase,**r(w["payload"])})
            if e not in prior: prior.append(e)
        c.execute("UPDATE jobs SET opened=? WHERE id=?",(j(prior),job_id))
        return out
def commit(db_path: str, job_id: str, token: str, decision: dict, now: str):
    parse(now)
    sig=hashlib.sha256(j(decision).encode()).hexdigest()
    with tx(db_path) as c:
        done=c.execute("SELECT * FROM jobs WHERE id=?",(job_id,)).fetchone()
        if done and done["result"] is not None:
            need(done["token"]==token and done["digest"]==sig,"committed receipt mismatch")
            return r(done["result"])
        clock(c,now); q=lease(c,job_id,token,now)
        a=q["actor"]; pk=r(q["snapshot"]); opened=r(q["opened"])
        need(isinstance(decision,dict) and set(decision)=={"lived","action","state_set","state_drop","uses","send","next"},"invalid decision shape")
        words(decision["lived"])
        need(decision["action"] in ("act","rest","defer","observe"),"unknown choice")
        uses=decision["uses"]
        need(isinstance(uses,list) and len({j(x) for x in uses})==len(uses) and all(x in opened for x in uses),"cites unopened or duplicated source")
        # Inspecting a body is seeing it, even when the actor chooses not to use it.
        for x in opened: c.execute("INSERT OR IGNORE INTO seen VALUES(?,?,?,?)",(a,x["kind"],x["id"],now))
        changes=decision["state_set"]; drops=decision["state_drop"]
        need(isinstance(changes,dict) and len(changes)<=12 and isinstance(drops,list) and len(drops)<=12,"invalid private state update")
        state=dict(pk["state"])
        for k in drops: state.pop(words(k,80),None)
        for k,v in changes.items(): state[words(k,80)]=words(v,800)
        need(len(state)<=48,"private state limit")
        sent=[]
        sends=decision["send"]
        need(isinstance(sends,list) and len(sends)<=4,"invalid send list")
        for i,m in enumerate(sends):
            need(isinstance(m,dict) and set(m)=={"to","text"} and m["to"] in pk["contacts"],"unknown or unauthorized contact")
            mid=f"m-{job_id}-{i+1}"
            c.execute("INSERT INTO mail VALUES(?,?,?,?,?)",(mid,a,m["to"],now,words(m["text"])))
            sent.append(mid)
        nxt=decision["next"]
        if nxt is not None:
            view_context(nxt); need(nxt["at"]>now,"next opportunity must be in future")
        c.execute("UPDATE actors SET state=? WHERE id=?",(j(state),a))
        outcome={"id":job_id,"actor":a,"at":now,"sent":sent,"opened":opened}
        c.execute("UPDATE jobs SET result=?,digest=? WHERE id=?",(j(outcome),sig,job_id))
        if nxt is not None:
            queue(c,a,nxt,"wake-"+secrets.token_hex(12))
        event(c,"step-"+job_id,now,a,"decision",{"decision":decision,"observed_at":pk["as_of"],"opened":opened,"sent":sent})
        return outcome
def defer(db_path: str, job_id: str, token: str, now: str, delay_seconds: int=60):
    need(type(delay_seconds) is int and 1<=delay_seconds<=86400,"invalid retry delay")
    with tx(db_path) as c:
        clock(c,now); lease(c,job_id,token,now)
        c.execute("UPDATE jobs SET token=NULL,lease=NULL,snapshot=NULL,opened='[]',retry=? WHERE id=?",(plus(now,delay_seconds),job_id))
def offer(db, actor, opening_id, context, now):
    """Trusted observation opportunity, not a forced action or calendar rewrite."""
    key(opening_id); key(actor); view_context(context)
    need(parse(context["at"])>=parse(now),"observation due before it was offered")
    with tx(db) as c:
        existing=c.execute("SELECT actor,context FROM jobs WHERE id=?",("offer-"+opening_id,)).fetchone()
        if existing:
            need(existing["actor"]==actor and r(existing["context"])==context,"opportunity ID collision")
            return "offer-"+opening_id
        clock(c,now)
        need(c.execute("SELECT 1 FROM actors WHERE id=?",(actor,)).fetchone() is not None,"unknown actor")
        need(c.execute("SELECT 1 FROM jobs WHERE actor=? AND result IS NULL",(actor,)).fetchone() is None,"actor already has an opportunity")
        queue(c,actor,context,"offer-"+opening_id)
        event(c,"opportunity-"+opening_id,now,"operator","opportunity",{"actor":actor,**context})
        return "offer-"+opening_id
def summary(db):
    with tx(db) as c:
        return {"time":c.execute("SELECT v FROM meta WHERE k='clock'").fetchone()["v"],
                "events":{q["kind"]:q["n"] for q in c.execute("SELECT kind,count(*) n FROM events GROUP BY kind")},
                "pending":[dict(x) for x in c.execute("SELECT actor,due,retry FROM jobs WHERE result IS NULL ORDER BY due,id")]}
def records(db):
    """Trusted local export only, not a provider input."""
    with tx(db) as c:
        return [{"id":q["id"],"at":q["at"],"origin":q["origin"],"kind":q["kind"],"data":r(q["data"])} for q in c.execute("SELECT * FROM events ORDER BY rowid")]
def load_v2(db, path, prompts_path, profiles_path, world_path):
    raw=Path(path).read_bytes(); old=r(raw)
    profiles=r(Path(profiles_path).read_text()); openings=r(Path(prompts_path).read_text())
    contacts={a:[] for a in profiles}
    for a,b in (("BJ","SH"),("SH","LZ"),("LZ","YC"),("YC","FZ")): contacts[a].append(b); contacts[b].append(a)
    entries={q["id"]:q for q in old["events"]}
    seed={}
    for a in profiles:
        own=[e for e in old["events"] if e["actor"]==a]
        # Preserve recent owned evidence and durable summary; never import other actors' content.
        state={"续跑摘要":openings[a]["state"],"导入时最近观察":entries[old["actors"][a]["last_observation"]]["lived"]}
        state.update({f"近期自述 {i+1}":e.get("carry","") for i,e in enumerate(own[-3:])})
        seed[a]={"contacts":contacts[a],"state":state,"next":openings[a]["next"]}
    seen={(e["actor"],e["mail"]):e["at"] for e in old["events"] if e["kind"]=="inbox" and e["action"]=="read"}
    mail=[{"id":x["id"],"sender":x["sender"],"recipient":x["to"],"at":from_sh(x["at"]),"text":x["text"],"read_at":from_sh(seen[x["to"],x["id"]]) if (x["to"],x["id"]) in seen else None} for x in old["mail"].values()]
    init(db,profiles,seed,from_sh(old["cutoff"]),r(Path(world_path).read_text()),mail,hashlib.sha256(raw).hexdigest())
def main():
    p=argparse.ArgumentParser()
    p.add_argument("db")
    sp=p.add_subparsers(dest="command",required=True)
    for x in ("summary","records"): sp.add_parser(x)
    b=sp.add_parser("bootstrap"); b.add_argument("v2"); b.add_argument("openings"); b.add_argument("profiles"); b.add_argument("resources")
    a=sp.add_parser("offer"); a.add_argument("actor"); a.add_argument("id"); a.add_argument("now"); a.add_argument("data")
    a=sp.add_parser("claim"); a.add_argument("now"); a.add_argument("--lease",type=int,default=300)
    a=sp.add_parser("publish"); a.add_argument("principal"); a.add_argument("now"); a.add_argument("notice")
    for n in ("commit","inspect"):
        a=sp.add_parser(n); a.add_argument("job"); a.add_argument("token"); a.add_argument("now"); a.add_argument("data")
    v=p.parse_args()
    if v.command=="bootstrap":
        load_v2(v.db,v.v2,v.openings,v.profiles,v.resources); out=summary(v.db)
    elif v.command=="summary": out=summary(v.db)
    elif v.command=="records": out=records(v.db)
    elif v.command=="claim": out=claim(v.db,v.now,v.lease)
    else:
        data=r(Path(v.notice if v.command=="publish" else v.data).read_text())
        if v.command=="publish": out=publish(v.db,principal=v.principal,notice=data,now=v.now)
        elif v.command=="offer": out=offer(v.db,v.actor,v.id,data,v.now)
        elif v.command=="inspect": out=inspect(v.db,v.job,v.token,data,v.now)
        else: out=commit(v.db,v.job,v.token,data,v.now)
    print(json.dumps(out,ensure_ascii=False,sort_keys=True,indent=2))
if __name__=="__main__": main()


from pathlib import Path
import argparse, collections, datetime as dt, hashlib, json

BASE = Path(__file__).resolve().parent
START = "2026-11-23T07:00"
END = "2026-12-15T22:35"
EDGES = {"BJ":{"SH"}, "SH":{"BJ","LZ"}, "LZ":{"SH","YC"}, "YC":{"LZ","FZ"}, "FZ":{"YC"}}
def read(path): return json.loads(path.read_text())
def text(data): return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)+"\n"
def must(ok, msg):
    if not ok: raise ValueError(msg)
def stamp(s):
    must(START<=s<=END and dt.datetime.fromisoformat(s).isoformat(timespec="minutes")==s, "out-of-run or invalid time")
def event_key(e): return (e["at"],{"observation":0,"effect":1,"inbox":2}[e["kind"]],e["actor"],e["id"])
def events():
    result = []
    for actor in sorted(EDGES):
        rows=read(BASE/"actors"/(actor+".json"))
        must(isinstance(rows,list) and len(rows)>1, "empty actor trajectory")
        must(rows[-1]["at"].startswith("2026-12-15"), "actor misses final date")
        for i,d in enumerate(rows):
            must(set(d)=={"at","lived","carry","send"}, "bad actor receipt")
            stamp(d["at"])
            must(bool(d["lived"].strip()) and bool(d["carry"].strip()), "empty observation")
            must(i==0 or d["at"]>rows[i-1]["at"], "bad actor chronology")
            result.append(dict(d, kind="observation", actor=actor, id=f"{actor}-o{i+1:02d}"))
    for f in sorted((BASE/"interactions").glob("*.json")):
        for d in read(f):
            must(set(d)=={"actor","at","mail","action","lived","carry","send","anchor"}, "bad inbox decision")
            must(d["action"] in {"read","defer"}, "unsupported inbox action")
            stamp(d["at"])
            result.append(dict(d, kind="inbox", id=f'{d["actor"]}-i-{d["mail"]}-{d["at"]}'))
    for d in read(BASE/"effects.json"):
        must(set(d)=={"actor","at","anchor","mail","lived","carry"}, "bad observed effect")
        stamp(d["at"])
        result.append(dict(d, kind="effect", send=None, id=f'{d["actor"]}-effect-{d["anchor"]}'))
    return sorted(result,key=event_key)
def fresh():
    return {"version":"life-v2","cutoff":START,"actors":{a:{"seen":[],"last_observation":None,"last_receipt":None} for a in EDGES},"events":[],"mail":{}}
def apply(s,e):
    if any(r["id"]==e["id"] for r in s["events"]):
        must(any(r==e for r in s["events"]), "receipt ID collision")
        return s
    stamp(e["at"])
    must(e["at"]>=s["cutoff"], "rewind not permitted")
    actor=e["actor"]; p=s["actors"][actor]
    if e["kind"]=="inbox":
        m=s["mail"].get(e["mail"])
        must(m and m["to"]==actor and m["at"]<e["at"], "unavailable or private mail")
        # A same-time observation is applied before inbox. Its event ID names
        # the actor-chosen window; checking this against all input is done in verify.
        if e["action"]=="read":
            must(m["id"] not in p["seen"], "already read")
            p["seen"].append(m["id"])
        else:
            must(e["send"] is None, "can't reply without opening")
    elif e["kind"]=="effect":
        must(e["mail"] in p["seen"], "effect requires earlier opened source")
    else:
        p["last_observation"]=e["id"]
    if (msg:=e["send"]) is not None:
        must(set(msg)=={"to","text"} and msg["to"] in EDGES[actor] and bool(msg["text"].strip()), "unavailable contact or empty text")
        if e["kind"]=="inbox":
            must(msg["to"]==s["mail"][e["mail"]]["sender"], "reply must address source sender")
        s["mail"][e["id"]]=dict(msg,id=e["id"],at=e["at"],sender=actor)
    s["events"].append(e); p["last_receipt"]=e["id"]; s["cutoff"]=e["at"]
    return s
def audit_anchors(ev):
    obs={a["id"]:a for a in ev if a["kind"]=="observation"}
    for a in ev:
        if a["kind"] in {"inbox","effect"}:
            b=obs.get(a["anchor"])
            must(b and b["at"]==a["at"] and b["actor"]==a["actor"], "invalid inbox anchor")
def replay(ev, cutoff, initial=None):
    stamp(cutoff); s=initial if initial is not None else fresh()
    must(s["cutoff"]<=cutoff, "checkpoint after cutoff")
    for e in ev:
        if e["at"]<=cutoff: apply(s,e)
    s["cutoff"]=cutoff
    return s
def verify(ev):
    audit_anchors(ev)
    s=replay(ev,END)
    observed=collections.Counter(e["actor"] for e in ev if e["kind"]=="observation")
    inbox=collections.Counter(e["action"] for e in ev if e["kind"]=="inbox")
    read={i for x in s["actors"].values() for i in x["seen"]}
    return {"observations":dict(observed),"inbox_actions":dict(inbox),"simulated_sent":len(s["mail"]),
            "observed_effects":sum(e["kind"]=="effect" for e in ev),"simulated_read":len(read),"unread":sorted(set(s["mail"])-read),"cutoff":s["cutoff"]}
def selftest():
    ev=events(); report=verify(ev)
    halfway="2026-12-04T23:59"
    before=replay(ev,halfway)
    from_disk=json.loads(text(before))
    after=replay(ev,END,from_disk)
    must(text(after)==text(replay(ev,END)), "restart differs")
    must(text(after)==text(replay(ev,END,after)), "repeat differs")
    if after["mail"]:
        i,m=next(iter(after["mail"].items()))
        a={"id":"bad","at":END,"kind":"inbox","actor":m["sender"],"mail":i,"action":"read","send":None}
        try: apply(after,a)
        except ValueError as exc: must("private mail" in str(exc),"unexpected error")
        else: raise RuntimeError("private body accepted")
    print(text(report),end="")
    print("PASS: anchored inbox, delivery/address/prior-read ordering, duplicate suppression, isolated checkpoint rebuild")
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("cmd",choices=["verify","checkpoint","resume"])
    p.add_argument("arg",nargs="?")
    a=p.parse_args()
    if a.cmd=="verify": selftest()
    elif a.cmd=="checkpoint":
        ev=events(); audit_anchors(ev)
        print(text(replay(ev,a.arg or END)),end="")
    else:
        ev=events(); audit_anchors(ev)
        checkpoint=read(Path(a.arg))
        must(checkpoint==replay(ev,checkpoint["cutoff"]), "tampered checkpoint")
        print(text(replay(ev,END,checkpoint)),end="")


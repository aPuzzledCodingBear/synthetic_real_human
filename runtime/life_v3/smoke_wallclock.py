"""Real-clock smoke, isolated temp DB and local fixture; never invokes a model."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from runtime.life_v3 import runtime as rt

PROVIDER = """
import json,sys
q=json.load(sys.stdin)
assert set(q)=={'actor','as_of','queued_for','profile','state','contacts','context','envelopes','recent'}
assert q['as_of']>=q['queued_for']
other='B' if q['actor']=='A' else 'A'
assert other not in q['state']
print(json.dumps({'lived':'fixture observed','action':'observe','state_set':{q['actor']:'seen'},
'state_drop':[],'uses':[],'send':[],'next':None}))
"""
def main():
    worker=Path(__file__).with_name("worker.py")
    with tempfile.TemporaryDirectory() as t:
        db=str(Path(t)/"live.sqlite")
        start=rt.now_utc()
        def op(n):
            return {"next":{"at":rt.plus(start,n),"place":"fixture","reason":"clock test","channels":[]},"contacts":[],"state":{}}
        rt.init(db,{"A":{"name":"A"},"B":{"name":"B"}},{"A":op(2),"B":op(5)},start,[])
        for actor, n in (("A",2),("B",5)):
            s=subprocess.run([sys.executable,"-B",str(worker),"--db",db,"--poll-seconds","0.15","--max-jobs","1","--","python3","-c",PROVIDER],capture_output=True,text=True,timeout=15)
            if s.returncode: raise RuntimeError(s.stderr)
            x=[r for r in rt.records(db) if r["kind"]=="decision"]
            assert len(x)==(1 if actor=="A" else 2) and x[-1]["origin"]==actor and x[-1]["at"]>=rt.plus(start,n)
        assert rt.summary(db)["pending"]==[]
        print("PASS: two independent real-clock worker processes picked up their due jobs from the same SQLite file, neither early, no leftovers (local fixture)")
if __name__=="__main__": main()


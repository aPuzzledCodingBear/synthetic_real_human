"""Replay the authored v3 continuation through the actual queue and permissions."""
import json
from pathlib import Path
import tempfile

from runtime.life_v3 import runtime as rt

HERE = Path(__file__).resolve().parent
V2 = HERE.parents[1] / "docs/replays/2026-11-23-to-12-15-life-v2/final.json"
def main():
    case = json.loads((HERE/"continuation_case.json").read_text())
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d)/"isolated.sqlite")
        rt.load_v2(db,V2,HERE/"openings.json",HERE/"profiles.json",HERE/"resources.json")
        for event in case["timeline"]:
            at=event["at"]
            if event["kind"]=="world":
                rt.publish(db,principal=event["principal"],notice=event["notice"],now=at)
            else:
                job=rt.claim(db,at)
                assert job is not None and job["actor"]==event["who"], (job,event)
                packet=job["packet"]
                actual={e["id"] for e in packet["envelopes"]}
                assert set(event["required_envelopes"])<=actual
                assert not actual.intersection(event["forbidden_envelopes"])
                opened=event.get("inspect")
                if opened:
                    rt.inspect(db,job["job_id"],job["token"],opened,at)
                rec=rt.commit(db,job["job_id"],job["token"],event["decision"],at)
                assert rec==rt.commit(db,job["job_id"],job["token"],event["decision"],at)
        result=rt.summary(db)
        assert result["events"]["decision"]==case["expected"]["turns"]
        assert result["events"]["world"]==1
        records=rt.records(db)
        venue_reads=[x["origin"] for x in records if x["kind"]=="decision" and {"kind":"world","id":"venue-20261216-1"} in x["data"]["opened"]]
        assert venue_reads==case["expected"]["venue_reads"], venue_reads
        print(json.dumps(result,indent=2,ensure_ascii=False))
        print("PASS: actual agent decisions re-applied to rolling v3 state, per-person envelopes checked, duplicate commits unchanged")
if __name__=="__main__": main()


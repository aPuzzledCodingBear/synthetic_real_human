import tempfile
import unittest
from pathlib import Path
from runtime.life_v3 import runtime as rt

def moment(s):
    return "2026-12-16T"+s+":00Z"
def opening(at,channels):
    return {"at":moment(at),"place":"home","reason":"unforced observation","channels":channels}
def decision(**patch):
    return dict({"lived":"quiet", "action":"rest","state_set":{},"state_drop":[],"uses":[],"send":[],"next":None},**patch)
class DurableWorld(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=str(Path(self.tmp.name)/"state.db")
        rt.init(self.db,{"A":{"name":"A"},"B":{"name":"B"},"C":{"name":"C"}},
            {"A":{"contacts":["B"],"state":{"mine":"held"},"next":opening("04:00",["venue"])},
             "B":{"contacts":["A"],"state":{"other-private":"hidden"},"next":opening("04:04",["venue"])},
             "C":{"contacts":[],"state":{},"next":opening("04:10",[])}},
            moment("00:00"), [{"id":"wall","owner":"staff","channel":"venue","audience":["A"]}],
            [{"id":"own-old","sender":"B","recipient":"A","at":moment("00:00"),"text":"body"}])
        self.notice={"id":"w1","resource":"wall","status":"restricted","effective":moment("04:02"),"expires":moment("04:05"),"title":"Close","detail":"Do not infer reopening"}
    def world(self): return rt.publish(self.db,principal="staff",notice=self.notice,now=moment("03:00"))
    def a(self): return rt.claim(self.db,moment("04:00"),60)
    def receipt(self,j,d,at): return rt.commit(self.db,j["job_id"],j["token"],d,moment(at))
    def test_actor_scope_no_unopened_claims_and_next_after_cutoff(self):
        self.world(); a=self.a()
        pkt=a["packet"]; self.assertNotIn("other-private",str(pkt)); self.assertNotIn("Do not infer",str(pkt))
        self.assertEqual(pkt["envelopes"][0]["phase"],"upcoming")
        with self.assertRaisesRegex(ValueError,"not visible"):
            rt.inspect(self.db,a["job_id"],a["token"],[{"kind":"mail","id":"w1"}],moment("04:00"))
        req={"kind":"world","id":"w1"}
        with self.assertRaisesRegex(ValueError,"unopened"):
            self.receipt(a,decision(uses=[req]),"04:00")
        read=rt.inspect(self.db,a["job_id"],a["token"],[req],moment("04:00"))
        self.assertEqual(read[0]["status"],"restricted")
        d=decision(uses=[req],next=opening("04:07",["venue"]),state_set={"h":"remember"})
        first=self.receipt(a,d,"04:00")
        self.assertEqual(self.receipt(a,d,"04:00"),first)
        self.assertIsNone(rt.claim(self.db,moment("04:01")))
        b=rt.claim(self.db,moment("04:04")); self.assertEqual(b["actor"],"B")
        self.assertEqual(b["packet"]["envelopes"],[]); self.receipt(b,decision(),"04:04")
        revived=rt.claim(self.db,moment("04:07")); self.assertEqual(revived["packet"]["state"]["h"],"remember")
        w=revived["packet"]["envelopes"][0]; self.assertEqual(w["id"],"w1"); self.assertEqual(w["phase"],"last_known")
    def test_expired_lease_reclaimed_and_other_actors_not_blocked(self):
        a=self.a()
        later=rt.claim(self.db,moment("04:06")); self.assertEqual(later["job_id"],a["job_id"])
        self.assertNotEqual(later["token"],a["token"])
        with self.assertRaisesRegex(ValueError,"lease mismatch"): self.receipt(a,decision(),"04:06")
        b=rt.claim(self.db,moment("04:06")); self.assertEqual(b["actor"],"B")
        self.receipt(b,decision(),"04:06")
        rt.defer(self.db,later["job_id"],later["token"],moment("04:06"),60)
        self.assertIsNone(rt.claim(self.db,moment("04:06")))
        self.assertEqual(rt.claim(self.db,moment("04:07"))["actor"],"A")
    def test_owner_and_idempotence(self):
        with self.assertRaisesRegex(ValueError,"owner"):
            rt.publish(self.db,principal="A",notice=self.notice,now=moment("03:00"))
        self.assertEqual(self.world(),self.world())
        self.assertEqual(rt.summary(self.db)["events"]["world"],1)
        self.assertEqual(self.a()["packet"]["envelopes"][1]["id"],"own-old")
    def test_world_reopening_requires_new_owner_event(self):
        self.world()
        a=self.a(); self.receipt(a,decision(next=opening("04:08",["venue"])),"04:00")
        b=rt.claim(self.db,moment("04:04")); self.receipt(b,decision(),"04:04")
        self.assertEqual(rt.publish(self.db,principal="staff",notice=dict(self.notice,id="w2",status="open",effective=moment("04:07"),expires=moment("04:15")),now=moment("04:06")),"w2")
        self.assertEqual(rt.claim(self.db,moment("04:08"))["packet"]["envelopes"][0]["id"],"w2")
    def test_invalid_send_rolls_back_and_mail_waits_until_later_observation(self):
        a=self.a()
        with self.assertRaisesRegex(ValueError,"contact"):
            self.receipt(a,decision(send=[{"to":"B","text":"send"},{"to":"C","text":"unknown"}]),"04:00")
        pp=self.receipt(a,decision(send=[{"to":"B","text":"genuine"}]),"04:00")
        p=rt.claim(self.db,moment("04:04"))
        env=p["packet"]["envelopes"][0]
        self.assertEqual(env["id"],pp["sent"][0]); self.assertNotIn("genuine",str(p["packet"]))
        self.assertEqual(rt.inspect(self.db,p["job_id"],p["token"],[{"kind":"mail","id":env["id"]}],moment("04:04"))[0]["text"],"genuine")
    def test_none_means_no_wake(self):
        a=self.a(); self.receipt(a,decision(),"04:00")
        self.assertNotIn("A",[x["actor"] for x in rt.summary(self.db)["pending"]])
        self.assertIsNone(rt.claim(self.db,moment("04:01")))
        o=opening("04:03",[])
        self.assertEqual(rt.offer(self.db,"A","second",o,moment("04:01")),"offer-second")
        self.assertEqual(rt.offer(self.db,"A","second",o,moment("04:01")),"offer-second")
        with self.assertRaisesRegex(ValueError,"already"):
            rt.offer(self.db,"A","third",o,moment("04:01"))
        self.assertEqual(rt.claim(self.db,moment("04:03"))["actor"],"A")
if __name__=="__main__": unittest.main()


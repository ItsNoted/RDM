import json,os,sqlite3,threading,unittest
from unittest.mock import patch
from datetime import datetime,timezone
from daily_scan import DailyScan,SETTING,slots,EASTERN

class ScheduleTests(unittest.TestCase):
 def setUp(self):
  self.c=sqlite3.connect(':memory:');self.c.row_factory=sqlite3.Row
  self.c.executescript("CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE sources(id INTEGER PRIMARY KEY,url TEXT,kind TEXT,status TEXT,last_scan TEXT,enabled INT); INSERT INTO sources VALUES(1,'https://publisher.example/archive','publisher','Ready','',1),(2,'https://publisher.example/disabled','publisher','Ready','',0);")
  self.at=datetime(2026,12,13,17,48,tzinfo=EASTERN);self.calls=[]
 def sql(self,q,args=(),one=False):
  with self.c:
   c=self.c.execute(q,args)
   if c.description:
    r=[dict(x) for x in c]
    return (r[0] if r else None) if one else r
 def scan(self, sid):
  self.calls.append(sid)
  self.sql("UPDATE sources SET status='3 PDF links found',last_scan=? WHERE id=?", (self.at.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),sid))
 def scanner(self):
  with patch.dict(os.environ, {'MDM_DAILY_SCAN': 'on'}):
   return DailyScan(self.sql,threading.RLock(),self.scan,active_urls={'https://publisher.example/archive','https://publisher.example/disabled'},now=lambda:self.at)
 def test_slots(self):
  for h,due,following in ((0,21,3),(3,3,9),(9,9,15),(15,15,21),(21,21,3),(23,21,3)):
   a,b=slots(self.at.replace(hour=h,minute=0));self.assertEqual((a.hour,b.hour),(due,following))
  for dt in (datetime(2027,3,14,2,5,tzinfo=EASTERN),datetime(2027,11,7,1,30,tzinfo=EASTERN,fold=1)):
   a,b=slots(dt);self.assertEqual((a.hour,b.hour),(21,3));self.assertLess(a.astimezone(timezone.utc),b.astimezone(timezone.utc))
 def test_upgrade_and_restart(self):
  self.sql("INSERT INTO settings VALUES (?,?)",(SETTING,json.dumps({'enrolled_after':'2026-12-12','last_window':'2026-12-13','last_completed':'previous'})))
  w=self.scanner();self.assertFalse(w.run_due());self.assertEqual(w.status()['completed_at'],'previous');self.assertIn('T21:00:',w.status()['next_at']);self.assertEqual(w.status()['interval_hours'],6)
  self.at=self.at.replace(hour=21,minute=0)
  self.assertTrue(w.run_due());self.assertEqual(self.calls,[1]);self.assertFalse(self.scanner().run_due())
  self.at=self.at.replace(day=14,hour=3)
  self.assertTrue(self.scanner().run_due());self.assertEqual(self.calls,[1,1]);self.assertEqual(len(w.status()['recent_completed_slots']),2)
 def test_busy_then_resume(self):
  w=self.scanner();self.assertFalse(w.run_due())
  self.at=self.at.replace(hour=21,minute=0)
  self.sql("UPDATE sources SET status='Scanning' WHERE id=1")
  self.assertFalse(w.run_due());self.assertEqual(self.calls,[])
  self.sql("UPDATE sources SET status='Ready' WHERE id=1")
  self.assertTrue(w.run_due());self.assertEqual(self.calls,[1])
if __name__=='__main__':unittest.main()

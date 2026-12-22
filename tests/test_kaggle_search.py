import unittest
from kaggle_search import scan
class FullSearch(unittest.TestCase):
    def test_all_pages(self):
        calls=[]
        def page(q,f,c,b,i):
            calls.append(c)
            return {"items":[{"event_id":str(len(calls))}],"next_cursor":"next" if not c else None,"scanned":100}
        result=scan("","",lambda:False,page,lambda items,c:list(items),{"api_order":True})
        self.assertEqual(calls,["","next"])
        self.assertEqual(len(result["items"]),2)
        self.assertEqual(result["scanned"],200)
    def test_progress(self):
        updates=[]
        def page(*args):return {'items':[{'event_id':'1'}],'scanned':42,'scan_unit':'contracts'}
        result=scan('','',lambda:False,page,list,{'api_order':True},progress=updates.append)
        self.assertEqual(updates[0]['scanned'],0)
        self.assertEqual(updates[-1]['stage'],'finalizing')
        self.assertEqual(updates[-1]['scanned'],42)
        self.assertEqual(updates[-1]['matches'],1)
        self.assertEqual(updates[-1]['unit'],'contracts')
        self.assertEqual(result['scanned'],42)
    def test_cancel_after_request(self):
        calls=[]
        def page(*args):
            calls.append(1)
            return {"items":[{"event_id":"1"}],"next_cursor":"next"}
        self.assertIsNone(scan("","",lambda:bool(calls),page,None,{}))
    def test_repeated_cursor(self):
        def page(*args):return {"items":[],"next_cursor":"next"}
        with self.assertRaises(RuntimeError):scan("","",lambda:False,page,None,{})

class ResultStorage(unittest.TestCase):
    def test_large_result_roundtrip(self):
        from kaggle_search import encode_result, decode_result
        result={"state":"done","items":["x"*1024]*10000}
        packed=encode_result(result)
        self.assertLess(len(packed),8*1024*1024)
        self.assertEqual(decode_result(packed),result)
    def test_legacy_result(self):
        from kaggle_search import decode_result
        self.assertEqual(decode_result('{"state":"error"}'),{"state":"error"})
    def test_nonfinite_rejected(self):
        from kaggle_search import encode_result
        with self.assertRaises(ValueError):encode_result({"value":float("nan")})

import os
@unittest.skipUnless(os.getenv("MARKETLAB_TEST_REDIS"),"Isolated Redis integration only")
class RedisProtocol(unittest.TestCase):
    def setUp(self):
        import redis, uuid
        from kaggle_search import P
        self.db=redis.Redis.from_url(os.environ["MARKETLAB_TEST_REDIS"],decode_responses=True)
        self.job=str(uuid.uuid4())
        self.db.delete(P+"queue",P+"processing")
        self.db.set(P+"ready","1",ex=60)
    def test_submit_once_and_cancel(self):
        from kaggle_search import submit,cancel,status,P
        data={"id":self.job}
        self.assertEqual(submit(self.db,data)["state"],"queued")
        self.assertEqual(submit(self.db,data)["state"],"queued")
        self.assertEqual(self.db.llen(P+"queue"),1)
        cancel(self.db,self.job)
        self.assertEqual(status(self.db,self.job)["state"],"cancelled")
        self.assertEqual(submit(self.db,data)["state"],"cancelled")
        self.assertEqual(self.db.llen(P+"queue"),0)
    def test_recover_processing(self):
        from kaggle_search import submit,P
        submit(self.db,{"id":self.job})
        self.assertEqual(self.db.lmove(P+"queue",P+"processing","LEFT","RIGHT"),self.job)
        self.assertEqual(self.db.lmove(P+"processing",P+"queue","RIGHT","LEFT"),self.job)
        self.assertEqual(self.db.lpop(P+"queue"),self.job)

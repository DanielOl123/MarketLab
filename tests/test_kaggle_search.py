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
    def test_cancel_after_request(self):
        calls=[]
        def page(*args):
            calls.append(1)
            return {"items":[{"event_id":"1"}],"next_cursor":"next"}
        self.assertIsNone(scan("","",lambda:bool(calls),page,None,{}))
    def test_repeated_cursor(self):
        def page(*args):return {"items":[],"next_cursor":"next"}
        with self.assertRaises(RuntimeError):scan("","",lambda:False,page,None,{})

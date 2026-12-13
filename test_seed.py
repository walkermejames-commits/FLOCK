import unittest,sqlite3,flock
class Test(unittest.TestCase):
 def setUp(self):
    self.d=sqlite3.connect(':memory:')
    flock.setup(self.d)
    self.d.execute("insert into jobs values(1,'a','test','tiny',null)")
    self.d.commit()
    self.addCleanup(self.d.close)
 def test_resume(self):
    def fake(path,body=None):
        return {'models':[{'name':'tiny'}]} if path=='tags' else {'message':{'content':'ok'},'done':True}
    with self.assertRaises(TimeoutError): flock.run(self.d,1,lambda path: (_ for _ in ()).throw(TimeoutError()))
    self.assertEqual(flock.run(self.d,1,fake),'ok')
    self.assertEqual(flock.run(self.d,1,None),'ok')
 def test_cloud(self):
    with self.assertRaises(ValueError): flock.run(self.d,1,lambda path:{'models':[{'name':'tiny','remote_host':'remote'}]})
 def test_partial(self):
    with self.assertRaises(ValueError): flock.run(self.d,1,lambda *args:{'models':[{'name':'tiny'}],'message':{'content':'partial'},'done':False})
    self.assertIsNone(self.d.execute('select answer from jobs').fetchone()[0])

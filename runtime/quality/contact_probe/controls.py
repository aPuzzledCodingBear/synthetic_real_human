import unittest
import numpy as np
from probe import scan,contact,reject_grip,support

class ContactControls(unittest.TestCase):
    def test_layers(self):
        a=[[0,0,0],[2,0,0],[0,2,0]]
        b=[[.4,.4,-1],[.4,.4,1],[.8,.4,1]]
        c=np.array(a)+[0,0,3]
        d=np.array(b)+[0,0,3]
        v=np.array([a+b+list(c)+list(d)],'f')
        x=scan(v,[[0,1,2],[3,4,5]],[[6,7,8],[9,10,11]])
        self.assertEqual(x[0,:,0].tolist(),[1,0,1])
        self.assertEqual(scan(v,[[0,1,2]],[[3,4,5]])[0,1,0],1)
        self.assertEqual(scan(v,[[0,1,2]],[[6,7,8]])[0,1,0],0)

    def test_grasp(self):
        f=lambda x:contact([[x,0,0]],np.zeros(3),np.eye(3),[1,1,1])
        for a,b,expected in [(1,1,False),(.99,1,True),(1,1.02,True),(1.02,1,True)]:
            self.assertEqual(reject_grip([f(a),f(b)],[True,True],.002,.0001),expected)

    def test_support(self):
        for y,held,bad in [(0,False,False),(-.01,True,True),(.01,False,True),(.01,True,False)]:
            self.assertEqual(support([[0,y,0]],0,not held,.001),bad)

    def test_transit(self):
        # Endpoint-only sampling misses this intermediate intrusion.
        points=[[-2,0,0],[2,0,0]]
        gap=lambda x:contact([x],np.zeros(3),np.eye(3),[.05]*3)
        self.assertGreater(min(map(gap,points)),0)
        self.assertLess(gap(np.mean(points,axis=0)),0)
    def test_box(self):
        from box import overlaps
        # A wide triangle cuts a thin object while every vertex is outside.
        t=np.array([[[-2,-2,0],[2,-2,0],[0,2,0]]],float)
        self.assertEqual(overlaps(t,[.2,.1,.1]).tolist(),[0])
        self.assertEqual(len(overlaps(t+[0,0,.2],[.2,.1,.1])),0)
        self.assertEqual(len(overlaps(t+[0,0,.1],[.2,.1,.1])),0)
if __name__=='__main__':
    unittest.main()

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
    def test_invalid_evidence(self):
        from box import overlaps
        v = np.zeros((1, 3, 3), dtype=np.float32)
        p = [[0, 0, 0]]
        identity = np.eye(3)
        tri = [[[0,0,0], [1,0,0], [0,1,0]]]
        invalid = [
            (reject_grip, ([], [], .002, 0)),
            (reject_grip, ([0], [True, False], .002, 0)),
            (reject_grip, ([0], [1], .002, 0)),
            (reject_grip, ([0j], [True], .002, 0)),
            (reject_grip, ([float("nan")], [True], .002, 0)),
            (reject_grip, ([0], [True], -1, 0)),
            (reject_grip, ([0], [True], .002, float("inf"))),
            (reject_grip, ([0], [True], [.002], 0)),
            (contact, ([], [0]*3, identity, [1]*3)),
            (contact, (p, [0]*3, identity.astype(complex), [1]*3)),
            (contact, ([0, 0, 0], [0]*3, identity, [1]*3)),
            (contact, (p, [0], identity, [1]*3)),
            (contact, (p, [0]*3, identity*2, [1]*3)),
            (contact, (p, [0]*3, identity[:, :2], [1]*3)),
            (contact, (p, [0]*3, identity, [1,1,0])),
            (contact, (p, [0]*3, identity, [1])),
            (support, ([], 0, True, .001)),
            (support, ([[0,0]], 0, True, .001)),
            (support, (p, 0, True, -1)),
            (support, (p, "0", True, .001)),
            (support, (p, float("nan"), True, .001)),
            (support, (p, 0, True, float("inf"))),
            (support, (p, 0, "false", .001)),
            (scan, (v, [[0,1,2]], [[0,1], [2,0], [1,2]])),
            (scan, (v, [], [[0,1,2]])),
            (overlaps, (np.empty((0,3,3)), [1]*3)),
            (overlaps, (tri, 1)),
            (overlaps, (np.array(tri, complex), [1]*3)),
            (overlaps, (tri, [1,1,-1])),
        ]
        for func, args in invalid:
            with self.subTest(function=func.__name__, args=repr(args)):
                with self.assertRaises(ValueError):
                    func(*args)

if __name__=='__main__':
    unittest.main()

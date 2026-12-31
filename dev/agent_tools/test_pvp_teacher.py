import unittest

from pvp_teacher import create_model, DriverError, Row, update, validate_turn, result

try:
    import torch
except ImportError:
    torch = None


class Protocol(unittest.TestCase):
    def test_reject_all_masked(self):
        names=("A0","A1","B0","B1")
        obs={k:{"features":[0.0,0.1],"legal":[True,False]} for k in names}
        validate_turn({"terminal":False,"tick":1,"agents":obs},2,2)
        obs["A0"]["legal"]=[False,False]
        with self.assertRaisesRegex(DriverError,"no valid action"):
            validate_turn({"terminal":False,"tick":1,"agents":obs},2,2)

    def test_timeout_not_win(self):
        self.assertEqual(result({"terminal":True,"reason":"timeout","winner":None}),("timeout",None))
        with self.assertRaisesRegex(DriverError,"Invalid match outcome"):
            result({"terminal":True,"reason":"timeout","winner":"A"})


@unittest.skipUnless(torch is not None,"PyTorch unavailable")
class TeacherMath(unittest.TestCase):
    def test_mask_and_finite_update(self):
        # This verifies tensor operations, not a match or training outcome.
        torch.manual_seed(21)
        torch.set_num_threads(1)
        m=create_model(torch,2,3,width=16)
        logits,v=m(torch.zeros((2,2)),torch.tensor([[True,False,True],[False,True,False]]))
        d=torch.distributions.Categorical(logits=logits)
        self.assertEqual(float(d.probs[0,1]),0)
        self.assertEqual(int(d.sample()[1]),1)
        optimizer=torch.optim.Adam(m.parameters(),lr=3e-4)
        batch=[Row([0.0,0.0],[True,False,True],0,float(d.log_prob(torch.tensor([0,1]))[0].detach()),float(v[0].detach()),1),
               Row([0.0,0.0],[False,True,False],1,0,float(v[1].detach()),-1)]
        loss=update(m,optimizer,batch,torch)
        self.assertTrue(abs(loss)<100)


if __name__=="__main__":
    unittest.main()
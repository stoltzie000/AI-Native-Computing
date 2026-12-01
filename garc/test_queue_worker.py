import unittest
from queue_worker import plan
from controller import BRANCHES
from queue_worker import CONTROLLER_BRANCH
class QueueTests(unittest.TestCase):
    def test_pause_and_dedup(self):
        head = "a"*40
        entry = {"branch":BRANCHES[0],"task":{"id":"one","revision":head,"operation":"inspect_state"}}
        q = {"version":1,"paused":True,"tasks":[entry]}
        self.assertEqual(plan(q,{BRANCHES[0]:head},set()),[])
        q["paused"] = False
        self.assertEqual(plan(q,{BRANCHES[0]:head},set()),[entry])
        self.assertEqual(plan(q,{BRANCHES[0]:head},{("one",head)}),[])
        q["tasks"].append(entry)
        with self.assertRaises(ValueError):
            plan(q,{BRANCHES[0]:head},set())

    def test_controller_branch_accepts_only_garc_validation_task(self):
        head = "c"*40
        entry = {"branch":CONTROLLER_BRANCH,
                 "task":{"id":"garc-check","revision":head,"operation":"validate_garc"}}
        queue = {"version":1,"paused":False,"tasks":[entry]}
        self.assertEqual(plan(queue,{CONTROLLER_BRANCH:head},set()),[entry])
        entry["task"]["operation"] = "inspect_state"
        with self.assertRaises(ValueError):
            plan(queue,{CONTROLLER_BRANCH:head},set())

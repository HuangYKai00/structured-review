"""独立审查、同范围和互相破坏的回归样例。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'structured-review'
sys.path.insert(0, str(SKILL/'scripts'))
from convergence import converge
import review


class Convergence(unittest.TestCase):
    def setUp(self):
        self.req = json.loads((SKILL/'references/convergence.md').read_text('utf8').split('```json')[1].split('```')[0])
        self.base = self.req['rounds'].pop()
        self.keys = converge(self.req)['cases']

    def add(self, version='one', fail=(), attempt=()):
        rows = self.req['rounds']
        r = dict(self.base, review='检查'+str(len(rows)), version=version, attempted=[self.keys[i] for i in attempt],
                 results={k:['fail' if i in fail else 'pass', '报告第'+str(i)+'项'] for i,k in enumerate(self.keys)})
        r["views"]=dict(r["views"],challenge="独立反查记录"+str(len(rows)))
        r["trial"]=dict(probe="失败时点"+str(len(rows)), evidence="独立日志"+str(len(rows)))
        rows.append(r)
        return r

    def last(self):
        return converge(self.req)['history'][-1]

    def test_file(self):
        with patch('sys.argv',['review.py','converge','-']), patch('sys.stdin',__import__('io').StringIO(json.dumps(self.req))):
            result = review.run(ROOT,review.parse_args())
        self.assertFalse(result['executed'])
        self.assertEqual(result['inventory']['保存']['extra'], ['重试'])
        self.assertEqual(len(result['cases']), 4)

    def test_same_build_only(self):
        self.add()
        self.add('two')
        self.assertEqual(self.last()['streak'],1)
        self.add('two')
        self.assertEqual(self.last()['state'],'稳定收敛')

    def test_gaps_reset(self):
        self.add()
        self.add()['results'].pop(self.keys[1])
        self.assertEqual(self.last()['state'],'待验证')
        self.add()
        self.assertEqual(self.last()['streak'],1)

    def test_open_even_without_new(self):
        self.add(fail=[0])
        self.add(fail=[0])
        self.assertFalse(self.last()['first'])
        self.assertEqual(self.last()['state'],'未收敛')

    def test_swap_and_sticky_stop(self):
        self.add('R1',[0])
        self.add('R2',[1],[0])
        self.add('R3',[1])
        self.add('R4',[0],[1])
        self.assertEqual(set(self.last()['stop']),set(self.keys[:2]))
        self.add()
        self.assertEqual(self.last()['state'],'停修待决')

    def test_twice(self):
        for i in range(3):
            self.add('V'+str(i),[2],[2] if i else [])
        self.assertEqual(self.last()['stop'],[self.keys[2]])

    def test_renamed_evidence(self):
        self.add()
        r=self.add()
        for key,val in [('review','检查0'), ('scope','仅正常'), ('attempted',['无此项'])]:
            old=r[key]
            r[key]=val
            with self.assertRaises(ValueError):
                self.last()
            r[key]=old

    def test_extra_gaps(self):
        self.add()['gaps']=['未核对正常入口']
        self.assertEqual(self.last()['streak'],0)
        self.add()['open']=['D77']
        self.assertEqual(self.last()['open'],['D77'])
        self.add()['results'][self.keys[0]]=['pass','通过']
        with self.assertRaises(ValueError):
            self.last()

    def test_relabel_cannot_prove_independence(self):
        a=self.add()
        b=self.add()
        b['views']=dict(a['views'])
        b['trial']=dict(a['trial'])
        with self.assertRaisesRegex(ValueError,'重复证据'):
            self.last()

    def test_changed_challenge_label_is_not_a_new_trial(self):
        self.add().pop('trial')
        self.add().pop('trial')
        self.assertNotEqual(self.last()['state'], '稳定收敛')

    def test_cannot_drop_unclosed_external_issue_or_gap(self):
        row=self.add()
        row['open']=['F-9']
        row['gaps']=['旧页']
        self.add()
        final=self.add()
        self.assertEqual(self.last()['open'],['F-9'])
        self.assertIn('旧页',self.last()['gaps'])
        final['resolved']={'F-9':'本版读回记录 13','旧页':'双页测试 14'}
        self.assertEqual(self.last()['streak'],1)
        self.add()
        self.assertEqual(self.last()['state'],'稳定收敛')

    def test_closure_needs_precedent(self):
        self.add()['resolved']={'F-77':'本版复查'}
        with self.assertRaises(ValueError):
            self.last()

    def test_reuse_probe_or_log_rejected(self):
        a=self.add()
        b=self.add()
        b['trial']['probe']=a['trial']['probe']
        with self.assertRaises(ValueError):
            self.last()

    def test_missed_observation_does_not_reset_attempts(self):
        self.add('one',[2])
        self.add('two',[2],[2])
        self.add('two')['results'].pop(self.keys[2])
        self.add('three',[2],[2])
        self.assertEqual(self.last()['state'],'停修待决')

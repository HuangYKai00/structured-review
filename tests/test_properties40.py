"""属性回归、适配器扩展及边界语义。"""
import json
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"structured-review/scripts"))
from probe_run import compare, probe, expand, domain
from semantic_inputs import semantic_values
from property_check import properties
from counter_run import counter_check


def expected(c):
    return dict(ok=True,output=c['x'],stable=True)


def old(c):
    return dict(ok=True,output='bad',stable=True)


def new(c):
    return dict(ok=True,output=c['x'],stable=False)


class CompareProperties(unittest.TestCase):
    def setUp(self):
        self.guard=domain(x=str)
        self.spec=expand([dict(x='v')],self.guard,8)
        self.first=probe("old",self.spec,"保持幂等及文本",expected,old)

    def pair(self,**kwargs):
        return compare("old","new",self.first["record"],expected,old,new,self.guard,**kwargs)

    def test_double(self):
        a=self.pair(fresh=[dict(x="novel")])
        for k in ("C000","D000"):
            self.assertEqual(a['regressions'][k],[["stable"]])
            self.assertEqual(a['properties'][k]['repaired'],[['output']])
        self.assertIn("C000",a["check"]["regressed"])
        self.assertNotIn("C000",a["check"]["repaired"])

    def test_typed(self):
        r=properties({'a':True,'b':[1]},{'a':True,'b':[2]},{'a':1,'b':[1]})
        self.assertEqual(r['regressed'],[['a']])
        self.assertEqual(r['repaired'],[['b']])

    def test_nested_missing(self):
        self.assertEqual(properties({'a':{'x':None}},{'a':{'x':None}}, {})['regressed'],[['a','x']])

    def test_root(self):
        self.assertEqual(properties(True,True,1)['regressed'],[[]])

    def test_missing_before(self):
        self.assertEqual(properties({'y':3},{},{'y':0})['remaining'],[['y']])

    def test_errors(self):
        def oracle(c):
            if c['x']=='boom':raise LookupError()
            return expected(c)
        a=compare("old","new",self.first['record'],oracle,old,new,self.guard,fresh=[dict(x='boom')])
        self.assertIn('D000',a['unknown'])
        self.assertNotIn('D000',a['regressions'])

    def test_drift(self):
        with self.assertRaises(ValueError):
            compare("old","new",self.first["record"],lambda c:dict(ok=False),old,new,self.guard)

    def test_roundtrip(self):
        data=json.loads(json.dumps(self.first["record"]))
        self.assertEqual(counter_check({'before':data})['measured'],len(self.spec['samples']))

    def test_guard(self):
        self.assertFalse(domain(x=int)(dict(x=True)))
        self.assertFalse(domain(x=int)(dict(x=1,y='a')))
        with self.assertRaises(ValueError):expand([dict(x=1)],self.guard)

    def test_domain_respected(self):
        ok=lambda x:type(x) is int and 0<=x<=3
        spec=expand([{'x':2}],domain(x=ok))
        self.assertEqual({row['x'] for row in spec['samples']},{0,1,2,3})
        self.assertTrue(all(ok(row['x']) for row in spec['samples']))

    def test_refusal(self):
        r=expand([{'x':2}],domain(x=lambda v:type(v) is int and v==2))
        p=probe("f",r,"字面量",expected,old)
        self.assertTrue(p['coverage']['needs_adapter'])

    def test_mixed(self):
        g=domain(x=lambda x:type(x) in (int,bool,float,str))
        s=expand([dict(x=1)],g)
        self.assertEqual({type(c['x']) for c in s['samples']},{int,str,float,bool})

    def test_variants(self):
        s=expand([dict(x='abc')],self.guard)
        vals={r['x'] for r in s['samples']}
        self.assertTrue({'abc\nabc','abc\f','abc\r\n','é','e\u0301'}<=vals)

    def test_limit(self):
        self.assertEqual(len(self.spec['samples']),8)
        self.assertTrue(self.spec['truncated'])
        self.assertEqual(self.spec,expand([dict(x='v')],self.guard,8))

    def test_semantics(self):
        allowed=semantic_values("identity")
        spec=expand([dict(mode="same")],domain(mode=lambda v:v in allowed),semantics={'mode':'identity'})
        self.assertEqual({row['mode'] for row in spec['samples']},set(allowed))

    def test_nested(self):
        spec=expand([dict(v={'arr':[1,2]})],domain(v=lambda v:isinstance(v,dict) and 'arr' in v))
        self.assertIn(['v','arr',0],spec['paths'])

    def test_tamper(self):
        r=self.first['record']
        r['spec']['samples'][0]['x']='replaced'
        with self.assertRaises(ValueError):counter_check({'before':r})

    def test_invalid_permission(self):
        with self.assertRaises(ValueError):expand([dict(x='x')],lambda c:1)

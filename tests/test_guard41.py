"""R41 适配器见证、跨分支和自动语义。"""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'structured-review/scripts'))
from probe_run import domain,expand,probe,compare
from probe_guard import expression
from auto_semantics import triggered
from semantic_inputs import semantic_values


def expected(c):
    return dict(ok=True,value=c['x'])


def before(c):
    return dict(ok=True,value=c['x'] if c['x']=='aa' else 'bad')


def after(c):
    return dict(ok=True,value=c['x'] if c['x']!='bb' else 'bad')


class Guards(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(x=0),dict(x=1)]
        self.valid=domain(x=lambda s:s in ['a','aa','bb'])
        self.spec=expand([dict(x='aa'),dict(x='a'),dict(x='bb')],self.valid)
        self.kw=dict(build=lambda c:c['x'],axes=['x'],witnesses={'long':lambda x:len(x)>1})
        self.src=probe("old",self.spec,"值不变",expected,before,**self.kw)

    def check_pair(self,fn,need=('one','many'),fields=('value',)):
        branches={'root':(lambda c:'many' if len(c['x'])>1 else 'one',need,fields)}
        return compare('old','new',self.src['record'],expected,before,fn,
                       self.valid,branches=branches,**self.kw)['branches']

    def test_absorb(self):
        self.assertEqual(expression(self.rows,lambda c:1)['pairs']['x'],'absorbed')

    def test_confounded(self):
        self.assertEqual(expression([dict(x=1,y=0),dict(x=2,y=1)],dict)['pairs']['x'],'confounded')

    def test_projection(self):
        self.assertEqual(expression(self.rows,dict,axes=['y'])['gaps'],['y'])

    def test_error(self):
        self.assertFalse(expression(self.rows,lambda c:1/0)['complete'])

    def test_missing_position(self):
        r=expression(self.rows,lambda c:' '*c['x']+'>>> s',witnesses={'inner':lambda x:'>>>  ' in x})
        self.assertEqual(r['gaps'],['inner'])

    def test_positions(self):
        r=expand([dict(x='>>> a')],domain(x=str),8)
        self.assertIn({'x':'>>>   a'},r['samples'])
        self.assertIn({'x':'  >>> a'},r['samples'])

    def test_semantic(self):
        for name in ['identity','sequence','numeric','representation']:
            tags=semantic_values(name)
            r=expand([{name:tags[0]}],domain(**{name:lambda x:x in tags}))
            self.assertEqual([c[name] for c in r['samples']],tags)

    def test_domain(self):
        r=expand([dict(mode='same')],domain(mode=lambda s:s=='same'),source='x is y')
        self.assertEqual(len(r['samples']),1)
        self.assertIn('identity',triggered(r,'x is y')['unsupported'])

    def test_infer(self):
        s=expand([dict(mode='once')],domain(mode=lambda x:x in semantic_values('sequence')),source='cache')
        self.assertIn(dict(mode='retry'),s['samples'])

    def test_complete(self):
        self.assertTrue(self.src['coverage']['adapter']['complete'])
        self.assertTrue(self.check_pair(lambda c:expected(c))['complete'])

    def test_partial(self):
        r=self.check_pair(after)['roots']['root']
        self.assertEqual(r['blocked'],['many'])
        self.assertIn('repaired',r['groups']['one'])

    def test_missing(self):
        r=self.check_pair(after,('one','many','empty'))['roots']['root']
        self.assertEqual(r['missing'],['empty'])

    def test_unknown(self):
        self.assertFalse(self.check_pair(after,fields=['extra'])['complete'])

    def test_regression(self):
        r=self.check_pair(lambda c:dict(ok=True,value='wrong'))
        self.assertIn('regressed',r['roots']['root']['groups']['many'])

    def test_guard(self):
        with self.assertRaises(ValueError):
            self.check_pair(after,('one',))

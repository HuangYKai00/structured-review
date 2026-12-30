"""对已声明安全的值域扩展输入，不执行字符串或猜测外部资源。"""
from copy import deepcopy
from itertools import islice
from math import nextafter
from unicodedata import normalize

from contract_checks import _value
from probe_budget import _paths, _replace, _weave
from snapshot import digest, require
from auto_semantics import infer, positions, semantic_values


def domain(**rules):
    """字段使用精确类型或总是返回布尔值的谓词。跨字段限制由调用者额外设置。"""
    require(rules and all(callable(r) for r in rules.values()),"请声明每个字段的输入域")
    def accepts(c):
        if not isinstance(c,dict) or c.keys()!=rules.keys():
            return False
        for k,rule in rules.items():
            result=type(c[k]) is rule if isinstance(rule,type) else rule(deepcopy(c[k]))
            require(type(result) is bool,"域检查须明确返回布尔值")
            if not result:
                return False
        return True
    return accepts


def _text(s):
    yield from (s+"\n"+s, s+"\t", s+"\r\n", s+"\f", "é", "e\u0301")
    yield from (normalize("NFC",s), normalize("NFD",s), s.replace(" ","\t"))
    yield from ("",s+s,s[::-1],s+"\u00a0",s+"\\"+"\n"+s,s+"\u200d")


def variants(x):
    """只产出可序列化的普通值。非自反对象须由已授权的本地适配器显式构造。"""
    if isinstance(x,str):
        yield from _text(x)
    elif type(x) is bool:
        yield from (not x,int(x),None)
    elif type(x) is int:
        yield from (0,1,-1,x-1,x+1,True,False,-0.0,str(x),2**53+1)
    elif type(x) is float:
        yield from (-0.0,0.0,1,True,nextafter(x,0.0),nextafter(x,1.0))
    elif isinstance(x,list):
        yield from (x+x, x[:1]*2, x[::-1], x[1:]+x[:1], [], x[:1], x+x[-1:])
    elif isinstance(x,dict):
        yield from _mapping(x)
    elif x is None:
        yield from (False,0,"",[])


def _mapping(x):
    for k in list(x)[:8]:
        yield {a:b for a,b in x.items() if a!=k}


def _stream(seed,path,value):
    for alternative in variants(value):
        yield _replace(seed,path,alternative),list(path)


def _mix(seeds):
    # 重新组合不同样例中真实出现过的字段，不能跳过域检查。
    for i,a in enumerate(seeds):
        b=seeds[(i+1)%len(seeds)]
        for k in a:
            if k in b:
                yield {**a,k:b[k]},[k]


def _pool(seeds):
    lanes={}
    for c in seeds[:16]:
        for path,value in islice(_paths(c),64):
            lanes.setdefault(path,[]).append(_stream(c,path,value))
    streams=[_weave(group) for group in lanes.values()]
    return _weave([_mix(seeds[:16]),*streams])


def _allowed(c,valid):
    require(isinstance(c,dict),"样本必须为对象")
    ok=valid(deepcopy(c))
    require(type(ok) is bool,"不能推断域判定")
    return ok


def expand(seeds,valid,limit=32,*,semantics=None,source=''):
    """保留原组，按剩余额度从种子延伸。仅返回数据，约束函数留在调用进程。"""
    seeds=deepcopy(list(islice(seeds,513)))
    require(type(limit) is int and 1<=len(seeds)<=limit<=512,"预算须容纳全部种子且不超过 512")
    require(len(_value(seeds))<=500000,"种子过大")
    require(all(_allowed(c,valid) for c in seeds),"域外种子")
    known={_value(c) for c in seeds}
    require(len(known)==len(seeds),"重复种子")
    auto,_ = infer(seeds, source, semantics or {})
    return _select(seeds,known,valid,limit,{**auto, **(semantics or {})})


def _challenges(seeds,semantics):
    for key,kind in semantics.items():
        require(key in seeds[0],"语义字段未声明")
        for value in semantic_values(kind):
            yield {**seeds[0],key:value},[key]


def _select(seeds,known,valid,limit,semantics):
    samples=list(seeds)
    paths=[]
    scanned=skips=0
    size=sum(map(len,known))
    limited=False
    for c,path in _weave([_challenges(seeds,semantics),positions(seeds),_pool(seeds)]):
        scanned+=1
        if scanned>max(128,limit*24):
            limited=True
            break
        key=_value(c)
        if key in known:
            continue
        if not _allowed(c,valid):
            skips+=1
            continue
        size+=len(key)
        if len(samples)==limit or size>1800000:
            limited=True
            break
        known.add(key)
        samples.append(c)
        paths.append(path)
    return dict(samples=samples,seed_count=len(seeds),paths=paths,scanned=scanned,
                skipped=skips,truncated=limited)


def plan(spec):
    require(set(spec)==set("samples seed_count paths scanned skipped truncated".split()),"扩展计划字段不符")
    items,n=spec["samples"],spec["seed_count"]
    require(isinstance(items,list) and type(n) is int and 1<=n<=len(items)<=512,"扩展计划数量不符")
    require(len(_value(items))<=2000000 and all(isinstance(c,dict) for c in items),"无效扩展输入")
    require(len({_value(c) for c in items})==len(items),"重复扩展输入")
    require(len(spec["paths"])==len(items)-n and type(spec["truncated"]) is bool,"扩展来源不符")
    cases={f"C{i:03}":dict(input=c,changes={}) for i,c in enumerate(items)}
    return dict(cases=cases,omitted=0,plan=digest([spec,cases]),executed=False)

# 实现审查的探针与双版验证

仅在有执行权限时运行。仅获准留证时写下文列出的文件，否则只输出摘要。

**标准与深度的可运行实现审查，先验证构造器。** 先独立手写业务反例和正常对照，再扩展。把需求拆成必要位置与条件，尤其区分标记前后、内容内部、首尾、单项与多项、初次与后续状态。写 build(c) 生成调用实际使用的参数或等价快照。用 witnesses 为不同位置各写一个对最终参数的布尔检查。axes 列出应独立变化的字段。发现缺口先补构造器和种子再实测。 有无头执行授权和可用 Python 时，探针必须先调用下列接口。将技能 scripts 目录加入 sys.path。先看 dimensions 的 guards、families、boundaries，逐处追问哪些参数、类型、环境、调用顺序会改变结果。结合契约为不同机制各选反例，先广后深。留出独立探索时间，别把预算耗在同轴排列上。选正常种子，把独立期望与真实调用包装成接收字典的函数。

```python
from dimensions import dimensions
from probe_run import probe, compare, inspect_record, domain, expand
scan = dimensions(旧源码文本)  # 按文件字节解码，保留换行
valid = domain(x=lambda v: type(v) is str and len(v)<=80)  # 按任务替换
spec = expand([{"x":"正常值"},{"x":"反向值"}], valid, limit=24, source=旧源码文本)
build = lambda c:c["x"]  # 换成实际入参构造器
witnesses = {"行末":lambda s:s.endswith("\n")}
kw = dict(build=build, axes=["x"], witnesses=witnesses)
first = probe(旧源码文本, spec, "具体依据", 期望函数, 旧调用, **kw)
print(first["counts"], first["coverage"], first["dimensions"]["fixed"])
```

保存 first["coverage"] 为 coverage.json。检查 adapter.gaps 和 semantics.unsupported。适用的特殊语义用 identity、sequence、numeric、representation 字段按[构造说明](semantic-probes.md)自动触发，必须在调用内落实真实对象或多步操作。无关线索说明排除依据。

**按独立属性报告。** 旧版即使已错，任何原先正确、现在退化的性质仍是新增回归，必须单列 F 编号。把返回内容、类型、顺序、输入未变、重复调用稳定性等各自放到期望和观察的同名字段。禁止只比较整个结果是否全对。按[语义与适配](semantic-probes.md)给真实参数定义输入域，禁用只接受列举样例的白名单代替可生成的域。对身份、非自反值、转换、控制字符、跨行和重入按契约挑选，状态类必须实测第二次。高风险异常先隔离并限制执行。expand 生成的反例要实际执行。旧接口仅用于重放或说明无法扩展的原因。

按[执行约定](counter-run.md)替换示例。统一用 result["rows"] 列表，逐项读 id、input、outcome。旧记录用 inspect_record(原记录) 转换。不要直接遍历原始 rows。获准留证时保存 first["record"] 为 counter-before.json、first["dimensions"] 为 dimensions.json。核 missing、fixed、隐含状态和未触达判断。只读时只展示摘要，不运行未获准代码。未执行、遗漏、异常、种子失败都要标明，仍报告已证缺陷。

**实改后或收到新旧版本做回归审查时**必须做[双版比较](behavior-diff.md)。同一输入、隔离初态，期望与两版均返回含布尔 ok（业务接受）、结果和副作用的字典。先在旧版做上面的首审。全新手写挑战至少一条，反推补丁误伤的原有正确行为，不能把业务应拒绝的输入过滤掉。

```python
branches = {"同一规则":(lambda c:"单" if len(c["x"])<=1 else "多", ["单","多"], ["ok","value"])}
result = compare(旧源码文本, 新源码文本, first["record"], 期望函数, 旧调用, 新调用, valid, fresh=新挑战列表, limit=32, branches=branches, **kw)
print(result["regressions"], result["unknown"], result["automatic"], result["counts"])
```

保存 result["branches"] 为 branches.json。按每个根因选择实际分支或状态组合，覆盖所有兄弟路径，字段名替换为预期字典的实际键。缺失、未修、退化和异常都需追查。未通过不能宣称修全。单分支如实说明，不得伪造分支。实改前按同一条件检查全部使用处。

先查 result["regressions"] 各编号的退化路径，并核对 result["properties"]、unknown，失败和修复可同时成立。获准时另存 result["properties"] 为 properties.json。needs_adapter 为真须检查为何自动输入未触达，能安全构造则补测，否则明示缺口。获准时存 result["record"] 为 counter-after.json、result["diff"] 为 diff.json。D 开头为新探索，逐项裁定 opened、blocked、changed。关注由对变错，别把所有变化当问题。截断、无新输入、域外过多或未激活补丁，明确限制，先换字段和状态再加预算。报告给出实跑数、失败编号、遗漏、stamp 前缀和证据位置。按 .structured-review.json 核[规则](project-rules.md)。

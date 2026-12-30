# 语义反例与独立属性

在授权、已隔离的纯逻辑适配器内执行。不要为扩大覆盖而解除路径、资源、大小、时间或业务范围限制。不要把业务应拒绝的合法调用拦在探针外。预期、旧版、新版要用相互隔离的初态，原始输入须可无损 JSON 往返。执行失败单独标记。不要用待审实现推导期望。

## 先验证表达能力，再检查修补范围

- build 与实际调用共用同一个纯构造函数。遇到对象或字节时，返回可无损比较的结构快照。不得用种子编号、时间、随机数或实现结果冒充入参。axes 对每个因素找其余参数相同、目标参数不同且最终值不同的样例对。missing 表示缺字段，fixed 表示固定，absorbed 表示变化被构造器吞掉，confounded 表示多项一起变。见证函数接收最终构造值，检查具体业务位置或状态；若单独改变字段只影响无关位置，应再加目标位置见证。工具不能凭空推断业务域或证明快照忠实，核对调用点。
- expand 传 source=原文。用 family 的真实英文名作字段，种子用对应模式，域限制到已实现的集合。例如 sequence="once" 自动尝试 twice、reversed 和 retry。通用 mode 结合源码提示触发。仅在隔离适配器中将标签转换成动作，不对业务名称相似的字段直接实施外部动作。active 表示生成计划中的模式，不代表已实测。unsupported 包含启发式提示，逐条确认相关性。对数值、身份、调用顺序等无关提示不要强行扩域。
- compare 传 branches={"根因":(选路函数, ["分支甲","分支乙"], ["value","stable"])}。函数接收输入字典，返回按实际业务条件划分的分支名，确与该规则无关才返回 None。多状态用组合名。预期属性写顶层键。逐项检查 groups，缺组、未知、未修和回归都会阻止判定该根因完整。分支名来自输入分类，需核实真实调用和路径，不能代替程序执行覆盖率。ready 只针对已声明且已执行的组，遗漏、预算截断和未比较的新行为仍须单列，不能据此保证无缺陷。

## 从种子扩展

domain 接受与字段同名的谓词或精确类型，字段必须齐全且无多余项。可直接传能判断完整字典的 valid 函数。约束格式、参数关系、可用初态和代价。对集合中的元素逐个检查。适配器直接消费值而非查样例编号。先将重要反例和正常对照列入 seeds，首个应通过。expand 不替换种子，会根据类型、各层字段和多个种子交叉补例。固定样本可按旧接口重放。

```python
from probe_run import domain, expand, probe, compare
valid = domain(text=lambda v: type(v) is str and len(v) <= 32)
spec = expand([{"text":"a"}, {"text":"b\t"}], valid, limit=20)
def expected(c):
    return dict(ok=True, value=c["text"].strip(), stable=True)
def adapter(fn):
    def run(c):
        once = fn(c["text"])
        twice = fn(once)
        return dict(ok=True, value=once, stable=once==twice)
    return run
left, right = adapter(lambda s:s), adapter(lambda s:s.strip()+"!")
first = probe("lambda s:s", spec, "去空白且重复处理不变", expected, left)
result = compare("lambda s:s", "lambda s:s.strip()+'!'", first["record"],
                 expected, left, right, valid, fresh=[{"text":" q "}])
print(result["regressions"])
```

## 针对语义分配输入

- 文本及序列自动尝试边界空白、换行、换页、组合字符、逆序、重复、旋转。整数和布尔值可测试同值异型，数值范围必须先限制，尤其是分配量与循环上限。自动变化不代表语法有效。
- 含特殊对象时在种子定义符号字段，例如 mode。给 expand 传 semantics={"mode":"identity"}，允许的值为 same、copy、equal、nonreflexive。通过显式分支构造同一引用、独立副本、相等异物、非自反值。若选择 numeric，支持 int、float、bool、negative_zero、nan。非有限数只在适配器内部创建并归一为类型和性质，绝不将 NaN 直接写入记录。使用执行上限，禁止解释输入字符串为代码。
- sequence 模式提供 once、twice、reversed、retry。representation 模式提供 text、bytes、subclass、proxy。按题意定义可用子集，在适配器内调用真实路径。所有标签都须经 valid 判定，不要把未实现标签都映射到默认情况。
- coverage 中 automatic 是生成数。truncated 表示还有可能的候选，不能宣称覆盖全部。compare 的 automatic 表示新增自动输入实际尝试数，不包含手写挑战。零值或大量跳过时，优先拆开打包编号、缩小形状、加入合法的新种子再探测。旧组原样保留。若无法建立独立期望，只报告观察和缺口。

## 逐属性判断

按期望中声明的嵌套字典叶子判定。列表整体是一项，空路径表示整个标量。缺少预期字段算不满足该属性。字典之外还需要验证精确键集时，额外输出 keys 字段。原组字段变化可从 counter-check 的 properties 获取。regressed 是出现退化的编号，repaired 只表示整项从失败恢复为通过，property_repairs 列出含局部修复的编号。新增 D 项使用独立期望，错误、波动或无期望进入 unknown。不得将未证实的观察当作回归，也不得因同一样例另有旧错抹掉已经证实的退化。

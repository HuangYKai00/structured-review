# 执行同一条规则，比较修前与修后

标准或深度首审中，多入口、重复、解析分支或恢复易漏时使用。先按需求确定每步应观察的值，再做一组小的完整交叉。快速、单路径或纯文档任务可用同表推演，静态结论不能填作运行证据。

在项目根目录用 `python -B -X utf8 <技能目录>/scripts/review.py contracts -` 读取 JSON。示例中同一编号只累计一次，清空后归零。JSON 数据不会当成代码执行。

```json
{"rule":"重复提交仅计一次","entries":["按钮","快捷键"],"paths":{"连续":["提交","提交"],"重置":["提交","清空"]},"variants":{"normal":{"input":1,"expect":{"连续":[1,1],"重置":[1,0]}},"同值":{"input":"1","relation":"same"},"改值":{"input":2,"relation":"change","expect":{"连续":[2,2],"重置":[2,0]}}}}
```

1. 从[入口盘点](entry-inventory.md)选择适用的入口。路径可取 [matrix](frontload.md) 的状态动作前缀。每条路径从独立初态执行，每步记录一次业务结果。入口、路径、变换的名称均不含斜杠。单规则最多 4096 例，每条 1 至 32 步。拆分互斥组合并保留排除依据。
2. `normal` 是合法对照。每次只改一个条件，`input` 可含初态、数据、故障时机。`same` 保持对照的全部预期，`change` 为各路径列明逐步预期，至少改变一步。预期与实测按 JSON 值严格匹配，布尔与数字区分。需要多项不变量时用对象表示一次观察，事先确定观察字段。
3. 返回 `plan` 指纹及 `cases`，键为“入口/路径/变换”。在获准的隔离环境用项目测试工具执行，确认命中入口和前置条件，再从页面或真实接口读回。命令不代跑。每版记录格式为 `{"version":"快照标识","plan":"上一步指纹","results":{"按钮/连续/normal":{"actual":[1,1],"evidence":"日志第3行"}}}`。证据须来自该版本的真实运行，保留能回查的原始日志。未执行、夹具错误、超时或入口不存在时不填该键，单列原因。
4. 把原版记录加到原请求的 `baseline`，修后加不同版本的 `candidate`，仍用原命令核对。计划改变须在两版重放。只给原版时 `ready` 表示本表均通过，两版时还要求原版可比且候选全过。缺步且尚未见错记待验证，`prefix` 截至首个失败步骤，不代表已搜索全局最短序列。正常对照未通过时同入口同路径的变体标“对照失效”，保留直接判定 `direct`，核实夹具或产品原因。疑似回归须核对修复因果，两个版本都失败也可能成因不同。此表无法证明范围完整或整体收敛。

## Python 隔离适配器

把技能的 scripts 目录加入当前测试的模块路径。仅在已授权执行的测试内直接传入可信函数。每次调用收到入口、路径、变体、输入和动作，不含预期。回调返回实测记录，未执行返回 None。以下函数演示接口，实际审查须替换为被测实现并保存真实观察定位。

```python
from contract_checks import contracts, observe

def run(case):
    seen, values = set(), []
    for step in case["steps"]:
        if step == "提交":
            seen.add(int(case["input"]))
        else:
            seen.clear()
        values.append(sum(seen))
    return {"actual": values, "evidence": f"计数器读回 {case['entry']} {values}"}

# spec 是上面的 JSON 解析结果
spec["baseline"] = observe(spec, "演示快照一", run)
print(contracts(spec)["ready"])
```

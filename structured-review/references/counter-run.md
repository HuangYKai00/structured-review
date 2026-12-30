# 反例实跑

probe 和 compare 的顶层 stamp 都指向本次原组实测的 record.stamp。复核时用 result["diff"]["stamp"] 另取新输入差分的指纹，单个指纹不能代表两组证据。

新探针从 probe_run 导入 probe、compare、inspect_record，按 SKILL.md 示例调用。probe 默认按替代选项较少的字段优先，每字段先独立翻转一次，随后交替调度联合变化和单轴，最多 spec.limit 条，含种子。只用一轴打包多个完整对象时需自行确保先列各类代表。compare 复用原计划与依据，再以独立 limit 探索增量输入。result["complete"] 表示计划执行情况，不代表没有回归。

两类记录保存原格式以便追溯。汇总一律使用 inspect_record(raw)["rows"] 的列表，或 review.py probe-view - 输入单份原记录。C 项看 expected、actual 或 error，D 项看 before、after、origin、path，skip 无观测。以下是历史接口兼容示例。

优先复用已有的业务探针，只把预期和实际入口拆开。以下例子在项目已授权的 Python 无头探针内运行。把技能 scripts 的绝对路径加入 sys.path，替换版本、规则、输入及被测函数。业务调用和写文件都必须在授权范围内。

```python
from counter_run import exercise, counter_check
import json, hashlib
from pathlib import Path

def expected(c):
    return 1 <= c["数量"] <= 4

def observe(c):
    return 实现.允许提交(c["数量"])

spec = {"seed":{"数量":2},"axes":[{"field":"数量","values":[0,4]}],"limit":32}
version = hashlib.sha256(Path(实现.__file__).read_bytes()).hexdigest()
entry = exercise(spec, version, "每单一至四件", expected, observe)
result = counter_check({"before":entry})
print(json.dumps(result, ensure_ascii=False))
```

1. 每个高风险决定至少一组。首例 C000 是真实、原本正确的正常对照，不能用已知失败代替。按[生成方法](counterexamples.md)把会跨过判断的变化和最像它的合法近邻同时放入，保留至少一个非种子输入。每组最多 512，截断要拆分或明确遗漏。低成本做法是用一个轴传整个调用参数字典的不同取值，涉及组合时分别用多轴。输入须属于受测契约。
2. 在实际调用内构造独立初态，调用指定版本的公开入口。需处理拒绝时只捕获约定异常，返回约定的结构。其他异常记 error。返回值应是可序列化的 JSON。观察状态和副作用时，期望与实测均返回带业务决定、状态和写入的字典。不得直接复制实际结果当预期。日期、字节等先按独立协议转换。
3. 授权目录内用 `Path("counter-before.json").write_text(json.dumps(entry,ensure_ascii=False),"utf8")` 保存单组原始记录。多组分别建子目录。仅临时对话可用内存。修后同一探针指向新版本，在新进程重新加载，保留首审材料，另存 counter-after.json。用 `counter_check({"before":首审记录,"after":修后记录})` 复核。另用未参与修复的输入反证，不能混入原组冒充复测。
4. 其他语言可用 `review.py counter -` 取得 cases，逐个调用目标并按编号记录 input、expected、actual、status（pass 或 fail），异常只填 input、error 和 status=error。由 `counter_run.receipt(spec, version, basis, rows)` 封装。CLI `review.py counter-check -` 读取包含 before、可选 after 的 JSON 对象，验记录，不执行外部代码。
5. complete 只说明这组计划全量实测且种子有效，clean 还要求本版没有失败。漏跑、失败、未授权或不适用要区分，不能因没跑齐而丢弃已证缺陷。stamp 只检测记录漂移，不能认证探针真的执行、期望正确或覆盖完整。抽取至少一条非种子样本在原入口复现，核对源码摘要和日志。不得记录秘密或真实个人资料。

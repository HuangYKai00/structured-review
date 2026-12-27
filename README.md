# 结构化审查 · structured-review V2.7.0

这是一个 Codex 用户级技能，用于检查需求、业务流程、原型、开发计划、实现、回归和最终验收。默认中文、只读、无头，范围由你确认的需求决定。本机 .agents 联接到本仓库的 structured-review 子目录，移动目录或断开 G 盘会让该入口失效。工作区和 .agents 为 V2.7.0。CC Switch 管理的 .codex 同名入口仍为 V1.1.0。调用前请核对实际来源，见[双入口验证记录](tests/v24eval/release.json)。

## 直接使用

在新对话中可输入以下任意一句。

- `$structured-review 只查文件导入流程，按现有需求审查第一轮，不改任何文件。`
- `$structured-review 深度检查当前原型的入口、失败恢复和重复操作。允许在本项目保存审查记录，功能标识 import-v1，不改产品文件。`
- `$structured-review 复查 import-v1，沿用原编号，检查补丁及受影响流程，允许更新该审查台账。`
- `$structured-review 对照验收条件给出结论，区分自动化和真实前台，缺证据就列待验证。`
- `$structured-review 从现有需求和代码建立预约状态模型，检查取消后是否仍会发提醒。生成重试和取消路径，列出假设、未覆盖项和最短反例，只读首审。`

自然语言也能触发，使用明确名称可减少相近技能的歧义。当前会话未刷新清单时可在新对话调用。只要用户没有允许保存记录，默认本次对话输出，不在其他项目散落文件。若需要跨对话复审，请在首审时允许项目内记录，或下次提供上一份报告。首审选择“只查第一轮”后将停止该周期，后续若明确要求新一轮完整审查，保留原裁决和编号。

## V2.7 如何选择路径与证据

- 已持同版表，观察量明确时优先手动目标和 `--brief`。只知道目标、担心漏掉守卫或写入时用 `--auto 信号.json`，可另给 `--observe` 指明限额内优先的变量。必须核实可靠性，明确交付且同时可直判时用 `explicit=true`。未要求模型且材料足以直判时直接审查。
- 受控中文原文需要随路径传递时，用 `paths 流程.txt --target B --sheet`。可加 `--section 重试` 指定长文中唯一顶层命名段。`--sheet` 已包含受控解析和短包，不再加 `--brief`。简表中分号分句，终点后的 x1y0 表示守卫，> 后是同步写入。初值 ? 为未知，数组中的多字符边号不可拼接。无法按原文还原时核对原文或转标准表。
- 新验收的静态通过或失败须写具体事实。实测再给方法、实际方式、环境和可核结果。E3 写来源、环境或版本、操作和结果。缺证据列待验证。变更等级或阻塞、复验关闭及重开须有新证据。旧台账按历史原判读取，不批量补字段。
- [四轮质量与成本](tests/v24eval/results.md)区分候选反例、独立答卷与人工签核。默认不提交记录、不启动前台、不采集其他项目。

## V2.3 起的证据复核与按需路径

当检查项与问题在不同轮次才关联时，继续按原编号查找失败证据和反例。重新验证通过需要当前材料。历史记录中的同一份日志不能证明新的复发。若新版本出现相同报错，请在证据中写清版本、时点和本次输入。新出现的失败可以同时用于当轮检查失败和重开，不能用来关闭问题。R/E1 只表示因果未证，关联必要项已失败仍判不通过。

普通单项有直接证据就直接审查。明确要求交付路径时保留路径。已有同版独立表优先直读，长文只解析明确授权的唯一命名围栏。假设已有项目文件 `说明.md` 中包含下列片段，`信号.json` 内容为 `{"reliable":true,"repeat":true}`，可在项目根目录运行下方只读命令。

```review:重试
初值x0。A·重试0→0，x置位。B·提交0→9。
```

```cmd
python -B -X utf8 "G:\AI\审查skill\structured-review\scripts\review.py" paths 说明.md --section 重试 --source-text --auto 信号.json --target B --observe x --brief
python -B -X utf8 "G:\AI\审查skill\structured-review\scripts\review.py" replay 说明.md A B --section 重试 --source-text
```

第一条返回原文行号和两条候选 B、AB，执行 B 前 x 分别为假和真。第二条按顺序核对边号、起点、守卫和写入，返回末步守卫通过后、写入前的变量。未知值用 null。回放不修改台账，结果 `executed=false`。候选被截断时列缺口。默认 12 步，获准扩展才加 `--max-steps 24`。自动模式无自定义时间预算时，遇步数截断可续搜。若同时触及条数上限，仅指定目标或已有候选未到出口时续搜。超时保留首批并标明原因。回放不代替核对末步写入和出口。

`route -` 维持基础信号。仅 `paths --auto` 接受额外的 repeat、existing 和 explicit。direct 直判，explicit 明确要路径时优先，可靠性未确认则回原文。文件和信号都必须在授权范围内。手工路径生成保持原有行为。

## V2.2 受控中文与增量回执

模型已明确时继续用原表。受控流程文件可直接从项目内读取，免去再次转写。例如文件 `流程.txt` 的全文为 `初值x?。A·柜台/确认0→9要求x=1，x清零。`。在被审查项目根目录运行，只读示例如下。使用其他安装位置时替换脚本绝对路径。

```cmd
python -B -X utf8 "G:\AI\审查skill\structured-review\scripts\review.py" paths 流程.txt --source-text --target A --observe x --brief
python -B -X utf8 "G:\AI\审查skill\structured-review\scripts\review.py" receipt import-v1 --since 1
python -B -X utf8 "G:\AI\审查skill\structured-review\scripts\review.py" issue import-v1 F-001
```

第一条只生成验证计划，执行 A 前 x 为真，初值待证。限定从 0 到 9、需求 R、显式初值和布尔守卫。自由叙述、数值、并发或额外失败语义须回原文核对，必要时转[显式表](structured-review/references/extract.md)。有同版原表才用 --brief。截断时不能判为安全。

后两条适用于已存在的台账。差异从第 2 轮开始，仍列当前未变化的阻塞和缺证据。获准写入时 preview 和 record 均可加 --receipt，默认输出不变，全量台账照常验链。若 verdict 为空，查看 unavailable、conflicts 及原始记录。仅查询简要范围与计数仍可用 summary。

[V2.3 评测与复算](tests/v23eval/results.md)分列固定题、自动建模对照和项目自测。项目跟踪只汇总指定记录，无授权不收集其他项目。独立开发版未统一发布。

## V2.1.3 选择建模范围与查找反例

先查原文能否直接判断。需要建模时，只提取与目标有关的入口、条件写入、失败和恢复出口。若不能排除其他模块或分支写入同一状态，须扩到相关分支。条件无法可靠还原时回原文并列出待验证项。已有模型可直接查路径，旧命令、预算和台账格式保持兼容。

批量处理可用 `python -B -X utf8 structured-review\scripts\review.py route -` 读取 JSON，如 `{"reliable":true,"recovery":true,"bounded":true}`。这些布尔信号由审查者依据原文提供，不从自然语言自动猜测。

| 按顺序判断 | 返回与处理 |
|---|---|
| direct 为真，已有充分依据 | direct，直接审查 |
| 未确认 reliable | source，回原文，不补造状态 |
| cross_module 或 multi_guard | deep，查跨模块或多守卫的相关分支 |
| recovery | bounded 为真时 local，只查可隔离的局部恢复。否则 deep |
| 其余可直接核对的简单流程 | direct |

在仓库根目录可用以下只读命令。第二条用标准输入接收[示例表](structured-review/references/extract.md)。

```cmd
python -B -X utf8 structured-review\scripts\review.py paths tests\v2eval\example.md --pairs --packed
python -B -X utf8 structured-review\scripts\review.py paths - --target E1 --observe 授权 --brief
```

- `--pairs` 看汇合后的相邻组合。优先新增边，同等收益时保留失败出口。conflicts 为守卫冲突，uncertain 为未决，uncovered 为发现但未列入路径的组合。每类最多列 32 对，omitted 标明省略数。发生截断时不能推断全部组合已穷尽。
- `--target` 只对指定边计覆盖，沿每种观察前态给一条最短可行链，止于目标动作。按变量分别传 `--observe`，witness.before 按路径和变量顺序给出守卫通过后、写入前的值。null 仍未知。未指定观察变量只取一条最短链，不保证找到违约状态。冲突要逆查全部前态。与相邻模式互斥。
- 默认 12 步、32 条、1000 毫秒。只有预算允许时才显式传 `--max-steps 24` 复查长链。截断不能证明安全或不可达，反例仍须按原始依据回放。
- 已持完整同版表可用 `--brief`，单字符编号的链逐字读，其他链用数组。持字典再加 `--known-model KEY` 核对版本，错配回退完整模型及缺口。缺少原表时用 `--packed` 自带字典。见[同题路径对比与盲测](tests/v213eval/results.md)。

## V2.1.2 自动建模的收益与成本

本版重构开发侧评测，保留原有路径算法与台账格式。60 道新题上，完整建模与仅用指南都找全了 30 个缺陷，完整建模的冷启动成本高 92.15%。另 12 道长链压力题中，建模组有两次依据更完整，两组发现的缺陷相同。审查时仍按需建模，遇到截断要回到原文核验。详见[五组比较、压力题和成本](tests/v212eval/results.md)。

## V2.1.1 复验证据与建模输入

旧台账按原裁决读取，仍用原编号追加。关单请提供本次独立验证结果。即使检查改号，改换环境后也不能照搬旧重验说明。关联失败必要项的普通缺陷同样阻塞。验证方式不符时先列待验证，确有直接静态反例且未受项目规则限制时才可按[字段说明](structured-review/references/record-schema.md)填写 counterexample。

Markdown 表格的入口、起点、动作、到达和显式编号不能空缺或填 `-`。不提供编号列时会自动编号。旧 JSON 不需转换。查看[对照结果和复算方法](tests/v211eval/results.md)。

## V2.1 审查证据与版本核对

核查运行记录时，先确认当前版本、入口、条件成立时的基线和变化先后。例如只知道提交前与结算后的库存，无法认定扣减发生在取消之后。把缺口写入待验证项。重启周期、改号和重分类都要保留未处置的必要项风险关联或明确阻塞。已存快照、编号和旧裁决继续沿用。

日常审查按对象加载。在跨模块变更、恢复分支、历史状态影响当前结果时，按需增加路径分析。单项静态偏差可以直接核对原文。查看[三轮旧题回归、四组对照和单任务成本](tests/v21eval/results.md)。

以下为仓库根目录下的开发命令。第一条只读核对本机双入口，第二条在临时副本内测试实际操作，第三条核对[人工复核表](tests/v21eval/final/labels/review.json)的完整性。

```cmd
python -B -X utf8 tools\release_v21.py
python -B -X utf8 tools\trace_v21.py
python -B -X utf8 tools\evidence_v21.py
```

## V2.0.3 按任务加载和复用模型

新建模型先看[提取示例](structured-review/references/extract.md)。已有模型直接读[路径指南](structured-review/references/modeling.md)。只复盘漏检与复发时读[查询指南](structured-review/references/persistence.md)。下列命令在仓库根目录运行，各自只读。

```cmd
python -B -X utf8 structured-review\scripts\review.py paths tests\v2eval\example.md --packed
python -B -X utf8 structured-review\scripts\review.py model tests\v2eval\example.md --packed
python -B -X utf8 structured-review\scripts\review.py paths tests\v2eval\example.md --packed --known-model KEY
```

- 首次取路径只需第一条。结果自带 dictionary，按 edges 行的编号解释 paths 中的动作，保留重复编号。行内省略 requirements 表示继承整图需求，显式空数组表示未映射。
- 只需模型时用第二条。模型字典可作为后续输入。已保留同一份字典时才用第三条，把 KEY 替换为第一条的 dictionary.key 或第二条的 key。匹配时只返回路径及校验信息，错配时返回含原模型的完整结果。字典残缺时回原材料重取。key 只用于核对版本。
- 不带参数的完整输出及原有 `paths --compact` 均保留。两种精简格式互斥。所有路径均为待验证计划，缺口、初值假设和截断原因须保留。见[成本与质量对照](tests/v203eval/results.md)。

## V2.0.2 定向生成验证路径

复查模块变更时用 `impact`。脚本先从受影响的转换反查所有可能前序，再保留目标之后可能通往终点的边，最后逐步核验布尔守卫和写入。独立旁路不会挤占目标的状态展开配额。模块依赖未知、变更模块未声明或有转换未关联模块时，回退到全图搜索，仍只报告明确关联的目标并列出缺口。需要全图覆盖时使用 `paths`。

未覆盖原因中，`guard` 表示搜索所得前态均被守卫拦截，`max_steps`、`max_paths`、`work_limit` 和 `time_ms` 表示各类限额。遇到限额时需要保留未测说明。见[同题回归和压力测试](tests/v202eval/results.md)。

## V2.0.1 安全记录与证据分级

新提交的 JSON 逐层拒绝重复字段。事件只接收[动作允许的字段](structured-review/references/record-events.md)。重开必须有实质新证据，改写旧证据的大小写或空格会被拦截。预演与写入共用可读性及历史一致性检查，拒绝有歧义的历史续写。保留旧裁决，缺少必要事件时在 patterns 和 retrospective 中提示缺口，无法核实的复发次数显示 null。

E2 适用于材料直接证明的违约。E3 需有本版实际执行记录，根因说明标明「所给记录」或「本轮实测」。新报或重分类的 E3 在 finding 中提供如下结构。origin 取 provided（所给记录）或 executed（本轮实际执行）。grade 命令的输入也适用，内嵌 severity_basis 可以沿用外层的 reproduction。仅有推演、旧版结果或别项实测时不能据此报 E3。脚本核对字段，真实性仍需查验原始证据。

```json
{
  "reproduction": {
    "origin": "provided",
    "environment": "本版测试环境",
    "steps": "导入损坏文件，等待错误页出现",
    "result": "仅有关闭按钮，原页无法重新提交"
  }
}
```

旧台账中的 E3 不追补字段、不自动降级。历史请求作为新输入提交时按新规则校验。见[证据说明](structured-review/references/evidence-policy.md)和[版本对照](tests/v201eval/results.md)。

## V2.0 建模与验证路径

技能从获准的需求和实现中分别提取约束，保留出处。脚本接收单张中文转换表、V2 JSON 或旧流程图，校验引用并生成静态验证计划。自由文本先由审查会话提取，不能直接将整篇文档交给脚本解析。并发、数值范围和未说明的规则要单独核对。没有实际运行证据时，不得把推演写成实测。

在本仓库根目录可以直接试用以下只读命令。其他项目请把脚本换成技能内的绝对路径，模型换成该项目内的相对路径，或用 `-` 从标准输入读取。三个命令均无需台账。

```cmd
python -B -X utf8 structured-review\scripts\review.py model tests\v2eval\example.md
python -B -X utf8 structured-review\scripts\review.py paths tests\v2eval\example.md --compact
python -B -X utf8 structured-review\scripts\review.py impact tests\v2eval\example.md 共享校验
```

[示例表](tests/v2eval/example.md)会生成三条路径。若改动共享校验，只需复查解析失败后重试和取消的两条路径，单独查看帮助的路径不在影响范围。保留进入相关分支、完成退出所需的其他步骤。跨命令按边号比对，V001 等编号只在本次生成中有效。

| 输入或输出 | 如何理解 |
|---|---|
| 模型 | JSON 声明整数 version=2、入口 start、状态数组 states、终点数组 terminals、需求编号数组 requirements 和转换数组 edges。initial 的值为布尔或 null。modules 为模块到直接依赖数组的映射，未知填 null。 |
| 转换 | 每条边含唯一 id、from、action、to，可附 guard、set、requirements、modules、failure、evidence。守卫是全部须满足的布尔条件，先判断再写入。失败边也改变状态。未知初值由路径约束推导，见 assumptions。 |
| 中文表 | 逐行声明入口、终点、需求。可选状态、初值、模块。表头至少含起点、动作、到达、需求。省略状态时按首次出现推导，省略编号列自动编号。对照 [建模指南](structured-review/references/modeling.md) 与 [JSON 样本](tests/v2eval/cases.json) 的 model 字段。 |
| 路径 | 完整输出含边字典、失败分支、需求和终点。已有模型时用 --compact。partial_end 表示尚未到达终点。mapping 分列缺少关联的边和需求，uncovered 给出未覆盖原因。旧流程图缺少终点或需求时保持未知。 |
| 上限 | --max-steps 默认 12，最高 128。--max-paths 默认 32，最高 512。--time-ms 默认 1000，最高 30000。搜索最多保留 16,384 个组合、展开 65,536 次。stopped 列出截断原因。达到时限时，覆盖范围随机器负载变化。 |

模型最多 4,096 个状态、8,192 条转换、256 个布尔变量、512 个模块。按已知状态和布尔赋值合并重复搜索，优先不同边，再补同一边的不同取值。相同状态与赋值下具有不同业务含义的历史，应另建状态或变量。覆盖全部边仍需核对时序、外部副作用与业务不变量。流程图展示连通关系，可行性另看 paths。

历史分析只读当前项目指定功能的连续台账，按事件列出建议检查点及证据。缺少依赖、证据或历史时列缺口。没有独立标注就不推算误报率和漏检率。完整[新旧版本对照](tests/v2eval/results.md)包含原始答卷及复算方法。

## V1.1 定级与复盘

先确认实际违反了哪条要求，再按已证影响定级，最后单独判断是否阻塞。必要项即使是 P3 也可能阻塞验收。

| 条件 | 处理 |
|---|---|
| 仅看到空白画布，要求为可以取回原稿，尚未查历史 | R/E1，核实持久化与恢复路径 |
| 要求失败时原页保留，原页已清空，可恢复或恢复性未知，未证核心阻断 | P2，若为必要项则阻塞 |
| 唯一核心任务无法完成，已排除等价路径 | P1，阻塞 |
| 已证数据毁损且不可恢复，或系统整体不可用 | P0，阻塞 |
| 仅有明确的轻微文案、样式偏差，未改变含义或操作 | P3，另判阻塞 |

项目可在根目录提供 [`.structured-review.json` 规则](structured-review/references/project-rules.md)。配置只收窄范围，不授权保存、前台、外发或重审。无配置仍用原流程。可用 [severity_basis](structured-review/references/record-schema.md) 核验新问题的定级依据。旧记录不会被重新定级。

查看[效果对照](tests/evaluation/results.md)和[离线报告示例](tests/evaluation/demo.html)。示例使用合成历史，支持按轮次、状态和等级筛选。导出前查看[复盘与流程说明](structured-review/references/retrospective.md)。

## 审查方法

按对象加载检查方法，常规任务无需读完全部清单。审查只使用已确认的约束。比如要求“保存失败可在原页重试”，先查失败分支能否进入、守卫是否成立、重试后如何退出。其他页面能保存无法证明原页可重试。若只承诺“可以重试”，则应核实是否已有同权限、同状态、同结果的入口。

- 流程与实现从正常样本出发，按需换成重复操作、取消、中断、重启、撤权和迟到回调，核对预期与读回结果。计划和原型只报告各自层面的证据。
- 复审沿修改点追踪共享依赖，重放原反例、合法输入和相邻失败路径。原编号保持，历史不全时新增项暂用 T-编号，正式 ID 由台账生成。临时编号不作为事件 ID。
- 正式缺陷分别写严重度、证据等级和是否阻塞。P2 也可能让必要项失败。缺少实机证据时列待验证，不能仅凭成功提示断定已经持久化。
- 深度模式共用一份基准，按需求入口、状态恢复、数据证据分工，无法并行时顺序核查。主审按证据归并，角色数量不提高证据等级。

## 台账快速查阅

分别确定对象（可多选）、阶段、深度、记录方式。比如“深度复查原型导入流程，只查旧问题，允许读取台账”选原型和流程、复审、深度、只读复用。只加载命中的清单和复审规则，不读写入字段或事件说明。没有台账时可独立验收，不能据此声称比对过历史。

在被审项目根目录按需单独执行下列只读命令。将 review.py 替换为本技能 scripts/review.py 的绝对路径，import-v1 换成已有 case。无需迁移 V1.0 至 V2.0.3 的历史。

| 示例 | 用途 |
|---|---|
| `python -B -X utf8 review.py rules round.json` | 对照项目规则，列出冲突，省略请求只读配置 |
| `python -B -X utf8 review.py grade facts.json` | 核验定级、阻塞及证据类别 |
| `python -B -X utf8 review.py retrospective import-v1` | 复盘历次裁决、来源、重分类与复发 |
| `python -B -X utf8 review.py patterns import-v1` | 按漏检、验证后复发事件分组，给出可追溯的检查建议 |
| `python -B -X utf8 review.py flow import-v1 model.json` | 生成 Mermaid，省略模型输出检查表 |
| `python -B -X utf8 review.py html import-v1 model.json` | 输出离线 HTML，模型可选，保存须授权 |
| `python -B -X utf8 review.py summary import-v1` | 先看裁决、停止原因、范围、统计和缺口编号 |
| `python -B -X utf8 review.py pending import-v1` | 查看失败、待测条件及阻塞和待核实问题 |
| `python -B -X utf8 review.py issues import-v1 --state open --level P1` | 组合筛选，可加 --check AC1、--source 回归 |
| `python -B -X utf8 review.py issue import-v1 F-001` | 读取单项证据、历史与裁决 |
| `python -B -X utf8 review.py report import-v1 --blocking` | 在 Markdown 逐项标出登记阻塞值，补列初次登记同轮的其他观察 |
| `python -B -X utf8 review.py changes import-v1` | 看最近一次记录涉及的文件和问题 |
| `python -B -X utf8 review.py scan import-v1` | 另查当前输入相对最近记录的变化 |

完整 JSON 用 show，完整 Markdown 用 report。新查询仍校验整条历史链，缩减的是返回文本。台账未记录的当前变化需用 scan 核对。需要全部问题和证据时直接用完整命令。

## 实现边界

V1.0 至 V2.1.2 台账按原文读取，保留原裁决。旧记录缺少统计时明确标注，缺少身份、停止状态或已知的风险关联时拒绝续写。先 preview，授权后再 record。脚本检查证据复用、修复尝试与风险关联，拒绝错误类型及越界的阶段操作。重审改号时，若未处置风险会失去最后一项必要关联，须保留原编号、补证关联新必要项或明确阻塞。有效配置排除目标台账时拒绝访问。配置损坏时保留 V1.1 的 show 原始记录恢复入口。无历史时可直接独立验收，已有周期仍遵守停止限制。报告分列要求与实际验证方式，缺失信息不会补作实测。

- 深度有快速、标准（默认）、深度三档。验收是独立阶段。深度模式只在宿主允许时最多分三个只读审查角色，降级为顺序检查时会说明。
- 只读不自动修复或调用写入型 Spec Kit 命令。已确认规则、范围、验收项及排除项可以依项目自定义，当前版本直接使用现有约定和项目资料。
- 临时文字审查无需安装额外软件。持久记录使用 Python 3.11+ 标准库。按 [记录指南](structured-review/references/persistence.md) 先扫描，再预演，最后授权记录。脚本不运行被审项目的代码，不访问外部服务。
- 每次完整快照在被审项目的 reviews/功能标识/R000001.json 等文件中，含范围、证据、覆盖和历史。report 输出 Markdown。内容可能含项目材料，按项目约定保管，避免加入密钥、个人数据和无关材料。
- 四元组精确匹配由脚本执行，语义、根因与可达性由模型核实。停止规则约束技能流程及台账写入，无法控制宿主进程。脚本只能校验声明的一致性，无法证明证据为真。

## 文件和验证

[技能入口](structured-review/SKILL.md) · [开发计划](开发计划.md) · [验证报告](验证报告.md) · [对照用例](structured-review/evals/evals.json)

在本仓库根目录执行 `python -B -X utf8 -m unittest discover -s tests -v`。测试在临时目录运行，不需要打开桌面、连接网络或模型账户。台账由 ledger 协调，validate 校验请求与身份，lifecycle 处理事件，verdict 负责裁决，snapshot 读取快照，queries 和 report 分别输出查询与完整报告。review.py 仍为统一命令入口。

只安装了技能包时，在包根目录执行 `python -B -I -S -X utf8 -m unittest discover -s tests`。这 5 项独立自检只依赖 Python 标准库，也会在仓库全量回归时自动运行。开发环境从仓库根目录用 `python -B -X utf8 tools/complexity.py` 查看按函数统计的复杂度，用 `python -B -X utf8 tools/path_benchmark.py` 输出路径对照结果。浏览器回归另执行 `node tests/browser_v11.cjs`，需要本地 Playwright 和 Edge 或 Chromium。

成本对比使用[复测工具](tools/context_cost.py)和 [V2.7 场景数据](tests/v24eval/v2.7.0/metrics.json)。在有 tiktoken 及本地 cl100k_base 词表的环境运行 `python -B -X utf8 tools/context_cost.py`。本机可直接用 `%LOCALAPPDATA%\CodexSkillTools\check\.venv\Scripts\python.exe -B -I -X utf8 tools\verify_v24.py` 一并检查旧命令、历史台账、新旧题质量和成本。单独复算受控流程路径与原始输出可用 `tools\audit_source22.py` 和 `tools\cli_cost22.py`。本轮新答卷、长文调用、旧版对照与评分复算用 `tools/check_release24.py`。V2.3 历史验证器需搭配原包。各版验证器会核对对应版本快照。分词依赖不影响技能运行。

## 参考

实现为本项目独立编写。设计参考 [Local Review Workbench](https://github.com/openai/community-plugins/blob/main/plugins/local-review-workbench/skills/review-local-changes/SKILL.md) 的证据核实、[review-fix-loop](https://github.com/william-drakemond/review-fix-loop) 的循环控制、[Spec Kit](https://github.com/github/spec-kit) 与 [Veriloop](https://github.com/dev-geon/veriloop) 的需求追踪、[GraphWalker](https://github.com/GraphWalker/graphwalker-rs) 的状态转换、[gstack](https://github.com/garrytan/gstack) 和 [PR Autopilot](https://github.com/burgaard/pr-autopilot) 的记录与裁决思路。这些项目无须安装。

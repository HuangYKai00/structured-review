# 结构化审查 · structured-review

**简体中文** · [English](README.en.md)

在 Codex 里审查需求、业务流程、原型与实现。每项发现都能追溯到需求和证据，报告标明哪些问题阻塞验收、哪些还待验证。默认中文、无头、只读。

<img src="assets/readme/hero.svg" width="100%" alt="候选路径 A 校验文件、C 解析失败、E 取消。回放显示取消前已核验为假。">

## 快速开始

在待审查项目根目录用 [skills CLI](https://github.com/vercel-labs/skills) 安装。安装器需要 Node.js 22.20 或更高版本，随包的路径分析与台账脚本需要 Python 3.11 或更高版本。

```bash
npx skills add HuangYKai00/structured-review --skill structured-review -a codex
```

在该项目的新 Codex 对话中指明审查对象、范围和交付内容。

> `$structured-review` 只做首审。按现有需求检查文件导入流程，优先核对解析失败后的重试和取消。列出证据、阻塞项和待验证项。

## 从规格到验收

| 阶段 | 你会拿到什么 |
| --- | --- |
| 首审 | 问题位置、触发路径、预期与实际结果，以及最短复验步骤。 |
| 复审 | 沿用问题编号，核对原反例、正常对照和受影响的相邻入口。 |
| 验收 | 按必要条件列通过、失败和待验证项，附上所要求和实际采用的验证方式。 |

例如，[样例规格](tests/fixtures/v2.1.1/project/spec.md)要求从原页提交并进入确认，但[样例原型](tests/fixtures/v2.1.1/project/prototype.html)的提交按钮处于禁用状态。报告会同时记录可定位的入口问题和仍待执行的前台检查。

**证据等级和阻塞状态单独记录。** `E2` 表示材料可直接证明问题。`E3` 需要同版同项的执行证据，并记录环境、操作和结果。证据不足的推断列为待核风险。参见 [证据规则](structured-review/references/evidence-policy.md) 与 [验收裁决](structured-review/references/acceptance.md)。

## 修复后，怎样确认旧问题没有回来？

> `$structured-review` 复核这批导入修复。沿用原缺陷编号，对照修前和修后的日志，检查超时重试、取消和刷新。把旧问题复发、本批引入的退化、原有失败和未执行项分开列出。只读，不改代码。

日常修复按影响范围检查。每批保留曾复发的用例，正式整体验收再核对全部有效历史测试。先从历史记录确定应跑清单，再对照本版日志。

| 修前 → 修后 | 如何处理 |
| --- | --- |
| 失败 → 通过 | 核对同一断言和关联路径，再确认能否关闭。 |
| 通过 → 失败 | 即使在计划外也列出退化，回放旧版，核对是否由本批引入。 |
| 失败 → 失败 | 追踪未解决项。同一问题修复两次仍失败时停修，分次补交的验证结果也计入。 |
| 缺测、跳过或结果不稳定 | 列出缺口。必要项缺证时不能判定验收通过。 |

<details>
<summary>在仓库根目录对比两版测试日志</summary>

将以下内容保存为 `history.json`。计划内的重试已修好，刷新未运行，计划外的取消操作出现退化。

```json
{
  "expected": ["retry", "reload"],
  "before": {"retry": "fail", "reload": "pass", "cancel": "pass"},
  "after": {"retry": "pass", "cancel": "fail"}
}
```

```bash
python -B -X utf8 structured-review/scripts/review.py history-check history.json
```

输出中 `executed` 为 1，`required` 为 2。`repaired` 包含 `retry`，`pending` 包含 `reload`，`regressed` 包含 `cancel`。命令只核对提供的记录，测试执行和因果判断仍需另行取证。

</details>

经授权保存台账后，可用 `regression` 绑定本版测试结果，用 `test_links` 关联缺陷编号。后续轮次继承清单，已关闭项的关联测试异常时会列入 `recheck`。详见[历史回归核对](structured-review/references/history-check.md)与[首审、修复和独立复核](structured-review/references/review-cycle.md)。

## 示例 · 导入失败后取消

[流程模型](tests/v2eval/example.md)为导入动作标明了权限、状态和写入。路径工具生成了 **A 校验文件 → C 解析失败 → E 取消**，回放显示取消前 `已核验=false`。输出中的 `executed=false` 表示这是模型里的验证路径。真实应用里能否取消、原稿是否保留，仍须按项目要求执行并取证。

<details>
<summary>从本仓库复现模型回放</summary>

```bash
python -B -X utf8 structured-review/scripts/review.py paths tests/v2eval/example.md --compact
python -B -X utf8 structured-review/scripts/review.py replay tests/v2eval/example.md A C E
```

第二条命令的输出如下。

```json
{
  "before": {
    "有权": true,
    "已核验": false
  },
  "executed": false
}
```

</details>

深审可以从需求、事件处理和结果三侧查同一规则的入口。明确要求验证修复是否稳定时，可在修前封存独立用例，候选冻结后揭晓并复审。参见 [同类路径核查](structured-review/references/sweep.md) 与 [深审和收敛复验](structured-review/references/convergence.md)。

## 离线报告

默认在对话中交付。经授权后可预演并保存项目台账，后续沿用问题编号复审，也可以导出 HTML，在离线页面按轮次、状态和等级筛选。

<img src="assets/readme/offline-report.png" width="100%" alt="离线审查报告的合成样例，显示第 2 轮结论、三项问题及验收条件。">

截图来自公开的合成样例。下载并打开 [示例 HTML](tests/evaluation/demo.html)，或查阅 [台账](structured-review/references/persistence.md) 和 [导出说明](structured-review/references/retrospective.md)。

## 版本规则

GitHub 主分支当前为开发版 `0.4.0-dev.5`，本轮为 **R47**。[连续复审测试](tests/test_cycle47.py)覆盖分批补证、复发、停修和重开。版本规则和 `1.0.0` 的确认流程见 [AGENTS.md](AGENTS.md)。

[技能入口](structured-review/SKILL.md) · [项目规则配置](structured-review/references/project-rules.md) · [开发计划](开发计划.md) · [历史评测](验证报告.md)

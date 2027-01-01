# Structured Review

[简体中文](README.md) · **English**

Review requirements, workflows, prototypes, and implementations in Codex. Trace each finding to its requirement and evidence, and see what blocks acceptance or still needs verification. By default, reviews are read-only and headless, and reports are in Chinese.

<img src="assets/readme/hero.en.svg" width="100%" alt="Candidate path A validates the file, C hits a parse error, and E cancels. Model replay shows the verification flag is false before cancellation.">

## Quick start

Install from the root of the project you want to review using the [skills CLI](https://github.com/vercel-labs/skills). The installer requires Node.js 22.20 or later. The bundled path and ledger scripts require Python 3.11 or later.

```bash
npx skills add HuangYKai00/structured-review --skill structured-review -a codex
```

Start a new Codex conversation in that project and specify the scope, review stage, and expected output.

> `$structured-review` Do the first review only. Check file import against the current requirements, focusing on retry and cancel after a parse error. List the evidence, blockers, and anything still to verify.

## From requirements to acceptance

| Stage | What you get |
| --- | --- |
| First review | Finding location, trigger path, expected and observed behavior, and a short verification procedure. |
| Regression review | The same issue IDs, with checks of the original failure, expected behavior, and affected entry points. |
| Acceptance | Passed, failed, and pending requirements, with the required evidence method and the method actually used. |

For example, the [sample requirement](tests/fixtures/v2.1.1/project/spec.md) says users must be able to submit and reach confirmation. The [sample prototype](tests/fixtures/v2.1.1/project/prototype.html) has a disabled Submit button. The report can record both the entry-point problem and the required live interaction check that is still pending.

**Evidence grade and blocking status are tracked separately.** `E2` marks a finding directly supported by the supplied material. `E3` requires execution evidence for the same issue on the reviewed version, with environment, steps, and result. Inferences with missing evidence remain risks to verify. See the [evidence policy](structured-review/references/evidence-policy.md) and [acceptance rules](structured-review/references/acceptance.md).

## Did an old bug come back?

> `$structured-review` Review the import fixes against the original issue IDs and both sets of logs. Check timeout retries, cancellation, and reloads. Separate reopened issues, regressions introduced by this patch, existing failures, and untested cases. Keep the review read-only.

For each batch, check affected paths and keep previously recurring failures in the core suite. For full acceptance, reconcile all applicable historical tests. Build the expected list from prior records before reading the current logs.

| Before → after | Review decision |
| --- | --- |
| Fail → pass | Verify the same assertion and related paths before closing the issue. |
| Pass → fail | Flag the regression even outside the plan. Replay the earlier version to investigate the cause. |
| Fail → fail | Keep the issue open. Stop after two failed repair attempts, including attempts verified later. |
| Missing, skipped, or unstable | Report the gap. Missing evidence for a required check prevents acceptance. |

<details>
<summary>Compare two test runs from the repository root</summary>

Save this example as `history.json`. Retry now passes, reload did not run, and cancellation regressed outside the planned checks.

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

The result shows `executed` = 1 and `required` = 2. It lists `retry` under `repaired`, `reload` under `pending`, and `cancel` under `regressed`. The command compares supplied records. Run the tests separately and verify what caused each change.

</details>

Once you authorize ledger writes, use `regression` to bind results to a revision and `test_links` to map tests to issue IDs. Later rounds inherit the list. Closed issues with failed or missing checks appear under `recheck`. See [historical regression checks](structured-review/references/history-check.md) and [the review cycle](structured-review/references/review-cycle.md).

## Example · Cancel after a parse error

The [sample model](tests/v2eval/example.md) describes permissions, states, and writes during file import. The path tool produced **A Validate file → C Parse fails → E Cancel**, and replay shows that the verification flag is false before cancellation. The output says `executed=false` because this is a path through the model. Verify cancellation and any required file preservation in the application itself.

<details>
<summary>Reproduce the model replay from this repository</summary>

```bash
python -B -X utf8 structured-review/scripts/review.py paths tests/v2eval/example.md --compact
python -B -X utf8 structured-review/scripts/review.py replay tests/v2eval/example.md A C E
```

The second command returns the following output. `有权` means permission is granted and `已核验` is the verification flag.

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

A deep review traces the same rule across requirements, handlers, and outcomes. When explicitly checking whether repairs hold, independent cases can be sealed before changes, then revealed and run against a frozen candidate. See [related-path coverage](structured-review/references/sweep.md) and the [deep-review protocol](structured-review/references/convergence.md).

## Offline report

Reviews are delivered in the conversation by default. With approval, preview and save a project ledger, reuse issue IDs in follow-up reviews, and export an HTML report with filters for round, status, and severity.

<img src="assets/readme/offline-report.png" width="100%" alt="Chinese-language offline report for a synthetic file-import example, showing the second review round, three issues, and acceptance checks.">

The screenshot uses public synthetic data and shows the report's native Chinese interface. Download and open the [example HTML](tests/evaluation/demo.html), or see the [ledger guide](structured-review/references/persistence.md) and [export guide](structured-review/references/retrospective.md).

## Version policy

The default branch contains development version `0.4.0-dev.5`, iteration **R47**. The [multi-round tests](tests/test_cycle47.py) cover delayed verification, recurrence, stopping repairs, and reopening reviews. See [AGENTS.md](AGENTS.md) for versioning and the approval required before `1.0.0`.

[Skill instructions](structured-review/SKILL.md) · [Project rules](structured-review/references/project-rules.md) · [Development plan](开发计划.md) · [Historical evaluations](验证报告.md)

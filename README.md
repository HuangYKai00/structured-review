# 结构化审查 · structured-review

在 Codex 里审查软件需求、业务流程和交付证据。对照你确认的要求检查原型、开发计划或实现，写清哪些问题阻塞验收、还缺哪些证据。**默认用中文做只读审查，前台验证须另行授权。**

当前 GitHub 分支提供开发版 `0.4.0-dev.5`。详见[验证报告](验证报告.md)和[开发计划](开发计划.md)。

<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="structured-review 的导入流程样例。候选路径 A 校验文件、C 解析失败、E 取消。回放得到取消前已核验为假，应用流程仍待实测。">
</p>

## 一个审查实例

要核查「文件解析失败后能否取消」，可以先从[仓库的导入流程样例](tests/v2eval/example.md)生成验证路径。其中一条是 **A 校验文件 → C 解析失败 → E 取消**。回放会核对沿途的条件与状态变化，并返回取消前的 `已核验=false`。

这条路径给出了下一步要验证的操作。**实际验收还要在应用里执行取消，并核对结果。** 如果需求要求保留原稿，还要确认原稿能否取回。脚本结果里的 `executed=false` 表示应用流程尚未实测。

<details>
<summary>在本地复现路径与回放</summary>

进入本仓库根目录，用 Python 3.11+ 运行下面两条命令。

```bash
python -B -X utf8 structured-review/scripts/review.py paths tests/v2eval/example.md --compact
python -B -X utf8 structured-review/scripts/review.py replay tests/v2eval/example.md A C E
```

</details>

## 快速开始

使用 `skills` CLI 安装到要审查的项目。安装器需要 Node.js 22.20+，路径分析和台账脚本需要 Python 3.11+。

```bash
npx skills add HuangYKai00/structured-review --skill structured-review -a codex
```

在该项目的新对话里，给出范围、阶段和希望核对的结果。例如可以这样发起首审。

> `$structured-review` 只审查文件导入流程。按现有需求做第一轮检查，优先核对解析失败后的重试与取消。列出证据、阻塞项和待验证项，不改文件。

普通审查可以直接核对需求和实现。需要追踪重试、恢复或跨模块状态时，再用模型查路径。要跨对话复审，可以在首审时授权把结果写入当前项目，或在下次提供上一份报告。

## 三个审查阶段

| 阶段 | 适合什么时候用 | 你会看到什么 |
| --- | --- | --- |
| 首审 | 需求、流程、原型、开发计划或实现初次检查 | 问题位置、触发条件、影响与复验建议 |
| 复审与回归 | 修复后检查旧问题及受影响流程 | 沿用原编号，核对新证据，并列出仍未覆盖的场景 |
| 验收 | 对照已确认的验收条件作结论 | 已验证、待验证和阻塞项，注明实际验证方式 |

报告分别标注**严重度、证据等级和是否阻塞**。材料能直接证明的违约记为 `E2`，本版本同一问题有实际执行证据时才记为 `E3`。默认在对话里交付，写入项目台账前先预演并取得授权。

## 深入使用

- [技能入口](structured-review/SKILL.md) · [路径建模与回放](structured-review/references/modeling.md) · [从原文提取流程](structured-review/references/extract.md)
- [证据与定级规则](structured-review/references/evidence-policy.md) · [验收裁决](structured-review/references/acceptance.md) · [记录与复审指南](structured-review/references/persistence.md)
- [离线 HTML 报告样例](tests/evaluation/demo.html)使用合成数据，下载后可本地打开。

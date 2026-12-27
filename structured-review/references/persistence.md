# 查询

项目根 Python 3.11+，脚本绝对路径加引号。按项目、功能、分支分 CASE。沿用外账编号。无法运行手查注明未保存。

`python -B -X utf8 review.py summary CASE` 查范围和裁决。退出 2 查因。无历史可首审或独立验收，获准建账才 scan。其他错误即停。

- receipt CASE 查本轮，--since 1 比首轮后差异。null 或冲突核全量，history_only 表示仅旧轮缺项。pending 查缺口。issues 可组合 --state open --level P1 --source 漏检 --check AC1。issue CASE F-001 展开。
- changes 比前轮，scan 比现状，show 全量，report 加 --blocking 列阻塞。均带 CASE。
- retrospective 验链复盘，patterns 仅建议检查点。gaps 非空时 missed 只计已证。未知 null，驳回不等于误报，无独立标注不算比率。旧裁决不证当前通过。

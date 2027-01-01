# 获准保存

先核规则、CASE、停止条件。JSON 各层禁重名。

1. `scan CASE spec.md src` 仅选输入与依赖（含未跟踪），避开凭据、环境、产物、.git、reviews 和链接。
2. 续查可继承路径。范围外建 round.json 或用 - 传 UTF-8，照抄 revision、paths、token。
3. `preview CASE round.json` 核 verdict、stop，无误获准才换 record。均可用 --receipt 缩短输出。验链后追加 reviews/CASE/R000001.json 。遇锁查并发或中断，禁绕过。

## phase 顺序

- initial 可报 P、R、S、N，独有 first_only=true 即停。明确重审另用 initial 加 restart_authorization。
- supplement 限补证，regression 限改动与依赖，均须有历史。首审外禁扩围、增转或重开 S、N。
- 同一周期已接入 regression 明细且未停修时，获准补修或分次验证可在 regression 后续记 regression，沿用原范围、编号和计数。本次仍传明细并用 continuation 说明原因。改版需 fixed，同版只补 failed、verified 或 reopen 证据，不重复记修复。普通重复提交仍拒绝。
- acceptance 即停。新增或重分类限 P、R 且关联必要项。独立验收 revision=0，回 standalone_acceptance=true。

周期内冻结范围路径。依据或预期变化写 basis_change 并重核，可用 impact_scope 列影响。

## checks 全量

可运行项目有历史必查用例时，另按[历史回归核对](history-check.md)传 regression 及可选 test_links。已经接入的用例跨轮继承，缺日志按待验证处理。

保留编号、必要性及 method（默认 static 或 runtime、foreground）。授权改号仍关联未决风险。必要项禁 excluded。observed 仅静态可省，实测验收成败均填 environment 及结果。pass、fail 须同方式有据，否则 pending 列缺口。仅项目未规定方式且静态证伪可跨方式 fail，填 observed=static 和 counterexample。

旧证判过填 rechecked 新结果或理由，禁自引照抄。仅相邻同项同证已过且快照、依据、范围、预期、必要性、方式、环境未变可省。关闭、重开另给本次独立证据，追溯迟关联和改号前检查。改写须人工核对。

## findings 增量

指纹四元组 requirement、node、trigger、cause 不变。E3 用 reproduction.origin，evidence 前缀供人核对。source 取首轮、漏检、回归、复发、需求变化、扩围、待定、建议。P 填齐模板。R、S、N 可省 location、expected、actual、impact、fix、verify、blocking。

check_ids 仅列关联项，去重。违反必要项的缺陷须阻塞。R 限 E1，涉及必要项须关联，不推断因果。必要项失败独立判不通过。未决 R 阻塞或关联必要项则至少待验证。阻塞缺陷转 R 须保留阻塞或必要项关联。

## 定级

建议附 severity_basis，可用 grade facts.json 单验。

```json
{"impact":"loss","recovery":"impossible","grade":"E2","required_failed":true,"evidence":"唯一原件被覆盖，无备份或其他恢复路径"}
```

impact 取 outage 整体不可用、loss 不可恢复（须 recovery=impossible）、core 核心阻断（须 alternative=none）、minor 轻微、local 局部。E2/E3 仅关联必要项失败才 required_failed=true。脚本核级别与阻塞，事实另核。R 用 unknown、E1、required_failed=false，缺证可另填 blocking=true。

仅 E3 必带下项，内嵌依据可沿用外层。provided 所给、executed 本轮，环境可填版本。旧账不补。

```json
{"reproduction":{"origin":"provided","environment":"本版测试环境","steps":"断网恢复后重试","result":"同一单据出现两次"}}
```

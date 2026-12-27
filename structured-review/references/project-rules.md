# 项目规则

项目根目录用 `python -B -X utf8 review.py rules`（换脚本绝对路径）。只读本级 .structured-review.json，缺省沿用约定。配置不授权写入、前台、重审或扩围。

```json
{
  "version":1,
  "exclude":["build","data/private"],
  "max_depth":"standard",
  "phases":["initial","supplement","regression","acceptance"],
  "required_checks":[{"id":"AC1","expected":"解析失败可在当前页重试","method":"static"}]
}
```

仅 version 必填。阶段只能收窄。深度上限依次 quick、standard、deep，请求 depth 默认 standard。排除路径按整段匹配，忽略大小写，禁通配、上级或绝对路径。避开排除项及其祖先、子项，限已授权路径。

`rules round.json` 比对请求。冲突则暂停相关操作并说明双方依据，不擅改约定。必要项 required=true，沿用编号、预期及 method（static、runtime、foreground）。pass 和 fail 都须满足方式，否则填 pending。规则变更后续写前重核，保留原裁决、范围和停止限制。仍须 preview 和用户授权。

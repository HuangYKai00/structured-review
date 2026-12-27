# 事件

events 按序，超过停止点整批拒绝。仅填对应字段。

```json
[
  {"id":"F-001","action":"fixed","evidence":"补丁新增重试入口"},
  {"id":"F-001","action":"verified","evidence":"按原条件回放，原页重试成功"}
]
```

- fixed 待验，verified 关闭，failed 重开。attempt 按该项 fixed 从 1 计，明填须匹配，旧账可缺，补证不中断。关闭须独立复验，禁复用旧观察、重分类、实测、关联检查或历史事件证据。改写另核。两次失败即停。
- defer、accept、reject 加 decision 裁决依据。阻塞项禁延期或接受。
- reopen 加 reason 和新证据。改空白、大小写不算新证。旧日志“保存失败”改写“未能保存”须人工识别。本版实测再失败可同时支持 fail 和 reopen，禁用于 verified。关闭后因另一修复复发才填 caused_by 指向对方。
- reclassify 加 reason 和完整 finding，限同一开放项，四元组不变。未处置风险保留必要项关联，改号更新关联或保留阻塞。

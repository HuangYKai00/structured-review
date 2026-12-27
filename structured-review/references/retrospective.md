# 流程图与离线报告

两命令均需已有台账。无台账直接在对话交付 Mermaid 或 Markdown，不自行建账。项目根目录用 `python -B -X utf8 review.py` 加下列参数，换成脚本绝对路径。仅获准后导出到指定新文件，避开快照输入目录。

- `flow CASE model.json` 输出 Mermaid，标出不可达、失败和缺证据。省略模型则列最新检查表。
- `html CASE model.json` 输出离线 UTF-8 HTML，按轮次、状态、等级筛选。模型可选。

模型用项目内 JSON，支持旧格式。连通不证明实测成功，勿推断未记录的边。

```json
{"start":"已选","states":["已选","失败","完成"],"edges":[
  {"from":"已选","to":"失败","action":"解析异常","failure":true,"evidence":"静态分支 L2"},
  {"from":"失败","to":"已选","action":"重选"}
]}
```

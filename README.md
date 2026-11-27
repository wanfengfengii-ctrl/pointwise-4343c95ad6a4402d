# 青禾公益讲座问答服务

服务台录入纸质提问，主持编联答单并派给答者。发布台逐问核实发答资格，主持据实发核清待办。场后工作人员读取实发目录和未答名单，观众凭原问号读到实际公开的原稿。

## 运行

使用 Python 3.11 标准库，在项目目录运行。

```sh
python3 -B check_project.py
python3 -B demo.py
```

统一回归入口由运行平台提供，等价的原套件入口是 `python3 -B -m unittest discover -s tests -t .`。演示以 `sample.json` 为输入，在临时目录启动两个 HTTP 服务和两份数据库，并打印由实际接口返回的结果。

持久运行时，在两个终端分别启动。

```sh
python3 -B -m publication.service --db publication.sqlite3 --port 8121
python3 -B -m desk.service --db desk.sqlite3 --port 8120 --publication-port 8121
```

两端只监听 `127.0.0.1`。端点用于可信的本机业务调用，答者字段标识业务席位。SQLite 文件各自由一端持有，重开时复用原数据。发布台的 `/internal/` 路径用于两端交接。

## 接口

所有请求使用 `POST`，请求与响应为 UTF-8 JSON 对象。下表列出请求字段，方括号表示可选字段。正文要求有非空白字符，保存时保留原文。场号和各业务编号按字符串精确比较。字符串数组保持请求次序。

|端与路径|请求字段|结果|
|---|---|---|
|主持 `/session`|`session_id`, `name`, `enablement` 对象|开通场次，或领取同参原场|
|主持 `/question`|`session_id`, `receipt_id`, `text`|`question_id`、场内受理 `sequence` 及原单号|
|主持 `/questions`|`session_id`, [`question_id`]|场内受理清单，或一条原问|
|主持 `/bundle`|`session_id`, `topic`（含 `topic_id`, `title`）, `question_ids`|生成联答单，返回有序预览|
|主持 `/preview`|`bundle_id`|同一联答单的议题和成员预览|
|主持 `/assign`|`bundle_id`, `operation_id`, `responder`|初派结果和有序原问号，失答时为 `pending`|
|主持 `/reassign`|`session_id`, `question_id`, `operation_id`, `new_responder`|`reassigned`、`answered` 或 `pending`|
|发布 `/publish`|`bundle_id`, `responder`, `submission_id`, `drafts`（有序对象数组，每项含 `question_id`, `text`）|固定逐问 `outcomes`。`published` 项含原答事实，`unpublished` 项含未发原因|
|主持 `/worklist`|`session_id`, [`responder` 或 `operation_id`]|核对实发后返回派答待办。按操作号只查回原操作，未知操作返回 404|
|主持 `/close`|`session_id`|保存并返回 `entries` 与 `unanswered`，待查时报 `pending_operations`|
|主持 `/lookup`|`session_id`, [`question_id`]|最近一次成功整理的全场目录，或该原问的实际答复|

例如，在启用 QH01 后录入纸单 r01。

```sh
curl -sS -H 'Content-Type: application/json' -d '{"session_id":"QH01","receipt_id":"r01","text":"如何报名下期讲座？"}' http://127.0.0.1:8120/question
```

受理号、派答操作号和提交号分别在场内绑定。派答和改派共用操作号空间。参数比较忽略对象键顺序，保留数组顺序和正文。同号同参重投可接办尚待查的操作，或复领已经固定的结果。按操作号查单可向发布台读取已有确认，查单本身不会发起尚未提交的派答变更。一个原问可出现在多个编排预览中；首次派答只给它建立一个工作单归属。此后变更答者走改派入口。同一原问仍有待查改派时，另一改派号返回 `reassignment_pending`，同单其他原问可继续。

逐问结果依次判定 `outside_bundle`、`already_published`、`ineligible`。同一稿内的重复原问和空稿都是请求结构错误。合法稿件的任意可发子集在发布台一次提交，按稿件顺序分配场内实发序号。实发先于改派时，改派返回原首发；改派先成立时，旧席不能首次发出被改派的原问。主持台可独立查回已发事实，`publication_checked` 表示这次场内待办读取是否获得了发布台视图。操作仍待查时，已核实的实发事实也可先销项，场后整理仍等待该操作核回。

HTTP 400 表示结构或成员校验失败，404 表示引用或索引未找到，409 表示参数冲突或业务依赖待核，503 表示本次场后整理无法取得发布视图。错误对象的 `error` 为稳定识别码。索引是成功整理时的快照，可再次整理刷新；其未答名单包括从未编组或派答的已受理原问。查已知未答原问返回 `answer_not_found`，可在全场未答名单确认其原号。

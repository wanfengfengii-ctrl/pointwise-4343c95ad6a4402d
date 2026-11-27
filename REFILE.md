# 青禾讲座原答归位

主持发现已公开的报名答落在讲义原问下。提交归位后，观众从报名原问查回这份答复，讲义原问重新欠答，原发布回执仍可按原提交号领取。

## 发布台请求

沿用 README.md 的 JSON HTTP 约定。两端各自保管自己的 SQLite 库。归位和补答由发布台按实办先后裁决。

|路径|请求字段|办成结果|
|---|---|---|
|`POST /refile`|`session_id`, `refile_id`, `source_sequence`, `target_question_id`, `supplement_responder`|`status: "refiled"`，附请求字段和 `source_question_id`|
|`POST /supplement`|`session_id`, `refile_id`, `responder`, `submission_id`, `text`|`status: "published"`，附 `session_id`、`refile_id`、`submission_id` 和 `answer`|

`source_sequence` 是场内正整数实发序，定位已公开的原答。原发问 A 和目标问 B 须同场、不同且均已派答，可以分属不同联答单。每场至多一次成功归位。若 B 已经实发，返回 `status: "rejected"`、`reason: "target_answered"`，本笔保持 A、B 的原答归属且不给补答资格。已有成功归位后再次申请，以 `already_refiled` 拒绝。归位成功时，B 采用 A 的原答，A 的原首执、正文、原发问和序号仍可核对。归位本身不占新实发序。

归位办成后，A 和 B 的原派答均结清。旧 `/publish` 仍逐问返回 `outcomes`，本次送来的 A、B 不得首次实发，同稿的其他问照办。主持 `/reassign` 对已经结清的旧派答返回终局 `status: "retired"`，附 `session_id`、`question_id`、`bundle_id`、`operation_id`。该结果核回后不留待查。联络未确认时可沿用 `pending`，原号核回后显示实际裁决。在归位前已经办成的旧首执和派答操作结果仍按原参原样复领，迟到确认只核清该笔旧操作，不能改回归位后的待办。

补答凭成功归位的原号办理，仅指定答者可为 A 首次实发。`answer` 沿用普通实发 `answer` 的字段，`question_id` 与 `bundle_id` 取 A 及 A 的原派单，`responder` 和正文取实办补答，序号取下一场内实发序。其他答者或补答已经实发时，分别以 `ineligible` 和 `already_published` 拒绝，不占实发序。引用不到成功归位时返回 404。两种新请求的业务拒绝结果含 `status: "rejected"`、`reason`、`session_id` 和 `refile_id`，补答还含 `submission_id`。

归位号在场内绑定，补答沿用场内提交号空间。首次作出的业务裁决持久保存，同号同参领取首次结果，异参返回 409。结构错误返回 400，缺原答或缺已派目标返回 404。这两类校验错误不绑定请求号。提交后失答和任一端重开按同样规则处理。

## 主持台待办与目录

`/worklist` 核实归位后，B 为 `answered`，其答复来自原挂 A 的实发。A 在补答前向指定答者显示为 `awaiting_answer`，`answer` 为 `null`，并带上 `refile_id`。补答实发后 A 为 `answered`。按答者过滤使用核实后的答者，条目的 `bundle_id` 仍为本问的原派单号。答复对象内的 `bundle_id` 和 `responder` 表示实际发答出处。读不到发布视图时，`publication_checked` 为 `false`，保留最近已核实的待办。按操作号查单继续遵守 README.md 的原约定，归位前既有操作的待查与复领规则继续适用。

`/close` 仍可刷新快照，按实发序排列。成功归位场的每条 `entries` 用 `question_id` 表示当前原问，`original_question_id` 表示实际发出时所挂的原问。其余普通字段沿用该次实发的原值，移过去的原答和补答加 `refile_id`。`/lookup` 按最近一次成功整理的当前原问查答。整理后，补答前的 A 列入 `unanswered`，查 A 返回 `answer_not_found`。归位未成立的场次沿用普通响应。既有快照可按原样读取，等待或刷新失败时仍可读取上一次整理件。

## 样例和运行

`python3 -B refile_scenario.py` 在两端录入、派答、实发并核销事故中的 A，输出请求、原首执、待办及目录。A、B、C 对应 QH-REFILE/Q001、QH-REFILE/Q002、QH-REFILE/Q003，A 与 C 同单，B 在另一单。`prepare` 可用于继续以下请求。

```json
{"session_id":"QH-REFILE","refile_id":"r1","source_sequence":1,"target_question_id":"QH-REFILE/Q002","supplement_responder":"乙"}
```

```json
{"session_id":"QH-REFILE","refile_id":"r1","responder":"乙","submission_id":"p3","text":"讲义在出口领取。"}
```

归位先办时可丢弃归位回包，再送 A、C 同稿 p2，仅 C 实发为第 2 条。此时旧 B 稿不能首发，A、B 的新旧单改派请求应按实际裁决核清。整理后查 B 得到原挂 A 的第 1 条，查 A 缺答。可在归位前提交一笔对已发 A 的改派并丢弃回包，等归位已核实再按操作号查回原 `answered`。此后即使这次场内待办读取失答，A 仍归补答人待答。

乙交 p3 实发为第 3 条。丢弃补答回包、用原库重开两端并重投 r1 和 p3，应取回首次结果。整理次序为 B、C、A，原发问依次为 A、C、A。p1 原参仍回 A 的第 1 条，r1 改报目标或 p3 改报正文返回 409。另一场演练先实发 B 为第 2 条，再请求归位。此次归位退回，A、B 仍各有原答，A 无补答资格。

`.pointwise-runtime.json` 的 `verify` 运行原回归并核验上述归位、补答和两种先后，业务断言失败时以非零退出。`demo` 展示实际归位后按 B 查答、按 A 查补答以及复领 p1 的结果。沿用已有命令驱动的运行方式，可用 `tests/transport.py` 的 Relay 安排失答及迟送。

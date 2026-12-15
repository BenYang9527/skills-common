---
name: td-tech-doc
description: 编写、改写或审查技术文档，包括技术概念说明、变更方案、调研、测试报告、选型和操作手册。
metadata:
  author: yangzhao
  version: 4.3.1
---

# 技术文档写作

按当前需求、代码和契约核对事实，保留评审所需的证据、边界和取舍。新增、修改或删除须核对变更前后；缺少现状证据时标待确认。将用户确认的术语、事实、范围和样式同步到全文。局部编辑先读原文，技术术语和标识用加粗。

## 写作步骤

1. **选同类成稿。** 迭代方案优先对照用户认可的同类稿。没有外部稿也要读对应内置范例：[服务端](references/examples/service-change-design.md)、[合约](references/examples/domain-change-design.md)、[服务与合约一起改](references/examples/combined-change-design.md)。沿用标题层级、表头和列序，挑同一种变更的一行、一个定义和一张图看写法。业务规则和链接取自当前材料。保留已确认目录，无关节删去，配置单列，库表与业务结构分开。
2. **审目录。** 新写、重写或大改时，预览只给一两句推荐理由和一棵完整目录树。树中只放正文标题。用户要比较才给多版。有修改就重展整棵树，确认后写正文。
3. **写接口和表格。** 接口用真实 RPC 名、URL 或合约方法名。合约定义用代码块，改动写入变更表。无变化写 `-`；并列信息换行，每点一句。备注写传参约束、例外和迁移动作。按[变更设计](references/change-design.md#同一操作在不同层怎么写)核对同一操作的各层改动。
4. **画库表图。** 有库表变更就按 Schema 或迁移稿，用 GPT Image 参照用户认可的同类图或[内置样图](assets/examples/inspection-schema.png)出图。先列清新字段与哪些旧表、旧字段一起看才有意义，画出必要关联。组合范例的 ER 图只示意取舍。核对字段、实际 SQL 类型、中文名、基数和绿色高亮后嵌入正文。**SQL 类型只放图里，变更表只写变化和业务规则。**
5. **画核心流程。** 迭代型变更设计中，按参考成稿的参与者分组、配色和版面画主要交互的时序图。用户未指定格式时初版用 Mermaid；不同审批路径分别画图，必要时一句话说明边界。**每张时序图的请求、返回、异步事件和回调都标序号。** Mermaid 在首条消息前写 `autonumber`。Draw.io 或不显示自动编号的平台直接在消息文字前编号，并行分支可用 **5A、5B、5B-1**。同一张图只用一种编号方式。具体图和术语以真实需求、代码及契约为准。
6. **精简正文。** 成稿后，在本次编辑范围内逐段做[删除检验](references/information-design.md#段落删除检验)，保留读者理解、核查和执行所需的信息，再交审阅。

## 按任务读取

- 写正文前必读[《信息设计》](references/information-design.md)。
- [变更设计](references/change-design.md)：写变更方案时，先整理变更及真源。
- [调研与验证](references/verification-research.md)：根因、兼容性、性能、可行性调研及测试报告。缺关键证据时先验证，再写设计。
- [结构检查](scripts/check_document.py)：本地 Markdown 交付前检查表格、图片、围栏与指定主要流程；Mermaid 解析按工具可用情况执行。含 Mermaid 时序图时加 `--require-numbered-sequences`，用 mmdc 检查渲染后的消息编号。交付前按实际展示大小核对序号清晰、顺序正确、无重复或遗漏，尤其检查返回箭头。图片和 Draw.io 直接看成图。事实和图意仍须审阅。
- [审阅清单](references/review-checklist.md)：交付前核对事实、结构和引用。非平凡文档按 [Review Gate](references/review-gate.md) 使用全新隔离上下文的独立 agent 审阅。

公共范例用虚构业务和数据。真实材料只作私有参考。

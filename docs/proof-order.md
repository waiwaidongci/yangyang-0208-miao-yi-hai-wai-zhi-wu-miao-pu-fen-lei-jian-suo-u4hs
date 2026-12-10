# 英文供货目录 · 校样采购识别单

采购员从译名来源查询英文供货目录，为下一批苗开一张校样用的采购识别单，印两张样签。
本模块在既有 `translation_proofs` / `lexicon`（现行词表）与 `nursery_taxa`（苗圃种号台账）
之上，新增目录出处聚合、两印位选名和不可变识别单快照。

## 固定剧情数据

`fixtures/english-supply-catalog.json` 由 `domain.catalog_order.install_catalog` 幂等装入
`catalog_listings`，共 256 条 `approved` 获准出处：

| 英文名 | 种号 | 学名 | 出处条数 | 代表出处 |
| --- | --- | --- | --- | --- |
| `fullmoon maple` | `AC-002` | Acer japonicum | 254 | `ESC-0001`，English Supply Catalogue 2026, p.012, entry FM-001 |
| `garden maple` | `AC-002` | Acer japonicum | 1 | `ESC-0255`，p.011, entry GM-01 |
| `bigleaf hydrangea` | `HY-005` | Hydrangea macrophylla | 1 | `ESC-0256`，p.042, entry BH-01 |

三个名字都能在已签发的现行英文词表版次（seed 构建的 edition 1）中按归一化形式查到。

## 计数口径（与苗圃按种号点货一致）

- 来源查询按 `(normalized, taxon)` 聚合目录出处，返回**报出的不同英文名数** `reported_name_count = 3`。
- 在售种数 `covered_species_count` 只统计当前 `nursery_taxa.state='active'` 的**不同种号**：
  槭树两个名字、254 条同名目录都归并到 `AC-002`，绣球为 `HY-005`，所以开单时是 **2 种**。
- 运行时再追加同名目录或同物异名条目，种数仍按种号去重（见
  `tests/test_catalog_orders.py::test_extra_same_name_copies_still_count_as_two_species`）。
- 目录原始出处不删除；停供只改变种号状态，因此复查时 `names` 仍是 3 组，
  但 `covered_species_count` 与 `on_sale_names` 只剩绣球。

## 开单与两个印位

命令 `create-proof-order`（角色 operator；别名 `open-proof-order`、`open-proof-sheet`、
`create-proof-sheet`、`open-catalog-proof-sheet`）：

- `order_no`（或 `order` / `sheet`）是业务单号，必填且为文本。
- `names` 给出**恰好两个**不同的英文名字，顺序即印厂两个位置（slot 1、2）。
  名字按英文归一化（NFKC、casefold、去重音、标点转空格）匹配目录分组；
  数量不对报 `label_count`（400），重名报 `duplicate_label_name`（400），
  目录中无获准出处报 `unknown_catalog_name`（404）。
- 省略 `names` 时按 `selection` 自动选名：
  - `one_per_species`（默认）：每个在售种取出处条数最多的名字，凑满两个印位；
    本数据得到 `fullmoon maple`（254）与 `bigleaf hydrangea`（1）。
  - `synonym_pair`：选择拥有多个获准名字的种，按出处条数取其异名对；
    本数据得到 `fullmoon maple` 与 `garden maple`。
- 开单时所选名字的种号必须在售，否则报 `taxon_not_on_sale`（409）。
- 每张标签冻结：印位、规范英文名、归一化值、种号、代表出处 `listing_id` 与
  目录出处文本、该名字的出处条数；同一种号的其他名字作为 `side_by_side`
  （并排核对的同物异名，带各自出处）返回，供收货员识别“garden maple / fullmoon maple”
  是同一种槭树。

本剧情的主回放 `python3 -m app scenario` 选择槭树异名对
`["garden maple","fullmoon maple"]` 作为两张样签——两个印位并排就是同物异名核对；
另开 `PROOF-EN-2026-SHELF` 演示 `["fullmoon maple","bigleaf hydrangea"]` 的货架覆盖口径，
验证停供后绣球签仍可照印。

## 单号重试与不可变快照

- `proof_orders` 以 `order_no` 为主键；`create-proof-order` 对已存在单号执行
  **get-or-create**，直接返回原单视图并置 `replayed=true`，不插入新单、新行。
  命令层不做请求体摘要比对：同一业务单号的重试永远取回开单时快照，
  即使重试体只带 `order_no`。HTTP 的 `Idempotency-Key` 由 dispatch 统一处理，
  本服务所有领域命令均以业务单号为准。
- `proof_order_groups` 冻结开单时的全部名字分组（含 `state_at_open`），
  `proof_order_labels` 冻结两个印位。后续 `revise-taxon` 停供或词表变化都不改写这些行。
- `inspect-proof-order`（别名 `get-proof-order`、`proof-order`，所有角色可读）与
  `render-proof-labels`（别名 `print-proof-labels`）在快照之上做**实时状态投影**：
  - 种号 `active` → `status=printable`，`status_zh=可照印`，`printable=true`；
  - `hold` → `status=stopped`，`status_code=taxon_hold`，`status_zh=停用`；
  - `retired` → `status=stopped`，`status_code=taxon_retired`，`status_zh=停用`。
- 晚到的槭树停供（`revise-taxon AC-002 expected=1 state=hold`）后：
  槭树异名对原单两个 slot 均为“停用”（`stopped_slots=[1,2]`），
  开单时种数 2、两个英文名与各自出处仍原样可读；
  货架口径单的绣球 slot 2 仍为“可照印”（`printable_slots=[2]`）。

## 64 KiB 内存边界

“从采购员发起来源查询到拿到这张识别单，这一单额外占用的内存最高 64 KiB”由设计保证并测试：

- 256 条出处只在播种时以生成器批量写入；查询路径只执行聚合 SQL、
  每分组一条 `ORDER BY seq LIMIT 1` 的代表出处查询，以及词表归一化集合查询，
  Python 侧只构造 3 个名字分组、2 个种汇总、3  条冻结分组和 2 条标签。
- `tests/test_catalog_orders.py::test_query_to_sheet_keeps_order_memory_within_64_kib`
  在 `tracemalloc` 下经 `dispatch.invoke` 连续执行查询与开单，断言峰值 ≤ 65536 字节
  （本机实测约 33–36 KiB）。`python3 -m app scenario` 也会输出
  `memory_peak_bytes` 与 `memory_within_64kib` 校验项。

## 相关命令与表

| 命令 | 角色 | 说明 |
| --- | --- | --- |
| `catalog-source-query` | 全部 | 英文目录名字分组、种号归并与在售状态 |
| `create-proof-order` | operator/admin | 按单号开单；同号重试返回原单 |
| `inspect-proof-order` | 全部 | 冻结快照 + 实时停用/可印投影 + `print_layout` |
| `render-proof-labels` | 全部 | 两张样签的可核对文本块 |
| `revise-taxon` | admin | 晚到停供记录（`hold`/`retired`） |

表：`catalog_listings`（migration `050_catalog_orders.sql`）、
`proof_orders`、`proof_order_groups`、`proof_order_labels`。

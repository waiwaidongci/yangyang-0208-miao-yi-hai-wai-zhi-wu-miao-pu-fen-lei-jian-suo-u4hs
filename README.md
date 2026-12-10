# 苗译 · 海外植物苗圃分类检索

青湾苗圃的 12 人采购组通过西语供应商、日语苗圃和中文标签处理同一批苗木。旧译名难以撤销，俗名对应多种植物，批次清单还可能误用上一季栽培标签。该服务承接带出处的名称记录，以可销售分类为中心建立跨语言检索，并向采购组交付可逐项复核的识别单。

## 启动与演示

Python 3.11.2，无需安装应用依赖。仓库根目录下运行以下命令，`demo` 在临时 SQLite 数据库中播种并完成完整流程。

```bash
python3 -m app demo
python3 -m app seed
python3 -m app commands --role operator
python3 -m unittest -v
```

使用 `python3 -m app --database ./data/workspace.sqlite3 call <命令> --body '{}' --role operator` 操作本地库。可运行 identify-plant，输入 {"query":"Árce japonés","locale":"es","target":"ja"}。

```bash
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:19727/health
docker compose exec -T api python3 -m app demo
docker compose down
```

## 英文供货目录校样识别单

采购员在译名来源里查英文供货目录，为下一批苗印两张样签。种子目录 `fixtures/english-supply-catalog.json` 共 **256 条获准出处**：254 条写 `fullmoon maple`，`garden maple` 与 `bigleaf hydrangea` 各 1 条；两个槭树名字在本目录都指向种号 `AC-002`（Acer japonicum），绣球为 `HY-005`（Hydrangea macrophylla）。三个名字均已收入现行英文词表。来源查询报出 3 个英文名，但按苗圃种号去重的在售苗只有 **2 种**——同一种苗多登名字或多收同名目录都不增加种数。

一键回放完整剧情（临时库，输出逐步结果、故事校验与内存峰值）：

```bash
python3 -m app scenario
```

分步操作（先 `python3 -m app seed` 安装数据）：

```bash
DB=./data/proof.sqlite3
python3 -m app --database "$DB" seed
# 来源查询：256 条出处、3 个名字、2 个在售种
python3 -m app --database "$DB" call catalog-source-query \
  --body '{"at":1800000000}' --role viewer
# 开校样采购识别单：两个印位选槭树的两个同物异名，每个名字带种号与目录出处
python3 -m app --database "$DB" call create-proof-order \
  --body '{"order_no":"PO-EN-001","names":["garden maple","fullmoon maple"],"at":1800000001}' \
  --role operator
# 按原单号重试：返回原单（replayed=true），不重复开单，开单时钟与快照不变
python3 -m app --database "$DB" call create-proof-order \
  --body '{"order_no":"PO-EN-001","at":1800000002}' --role operator
# 槭树晚到的停供记录（admin 把 AC-002 置为 hold）；再查英文目录，在售只剩绣球
python3 -m app --database "$DB" call revise-taxon \
  --body '{"code":"AC-002","expected":1,"state":"hold","at":1800000010}' --role admin
python3 -m app --database "$DB" call catalog-source-query --body '{"at":1800000011}' --role viewer
# 原单仍可查到开单时的种数、两个英文名和各自出处；槭树样签一律标“停用”
python3 -m app --database "$DB" call inspect-proof-order \
  --body '{"order_no":"PO-EN-001","at":1800000012}' --role viewer
python3 -m app --database "$DB" call render-proof-labels \
  --body '{"order_no":"PO-EN-001"}' --role viewer
```

两个印位也可以选 `["fullmoon maple","bigleaf hydrangea"]`（两个货架各一张：槭树签在 `side_by_side` 中并排带出另一个获准名 `garden maple` 及其出处，绣球签独立）；停供后槭树签标停用，已选用的绣球签仍为“可照印”。省略 `names` 时可用 `selection:"one_per_species"`（每种取出处条数最多的名字）或 `"synonym_pair"`（同一多种名字的种取异名对）。

**计数与内存边界**：目录聚合全部在 SQL 内完成（`GROUP BY normalized, taxon` 后只取 3 个名字分组与 2 个种汇总，代表出处用 `ORDER BY seq LIMIT 1`），查询到拿单不把 256 条出处读进 Python。`tests/test_catalog_orders.py` 用 `tracemalloc` 断言这一单从来源查询到拿到识别单的峰值额外内存不超过 64 KiB（经 dispatch 的实测峰值约 36 KiB）。原单把开单时的种数、三个名字分组、两个印位的名字/种号/出处冻结在 `proof_orders`、`proof_order_groups`、`proof_order_labels`；之后的停供只在视图上投影 `stopped`（停用）/`printable`（可照印），不改写快照，所以按原单号重试永远拿回开单时的事实。

命令别名：`query-catalog-sources`、`catalog-name-query`、`source-catalog-query` 等价 `catalog-source-query`；`open-proof-order`、`open-proof-sheet`、`create-proof-sheet`、`open-catalog-proof-sheet` 等价 `create-proof-order`；`get-proof-order`、`proof-order` 等价 `inspect-proof-order`；`print-proof-labels` 等价 `render-proof-labels`。业务规则详见 [docs/proof-order.md](docs/proof-order.md)。

HTTP 先通过 `POST /session` 获取 JWT，再将它放在 `Authorization: Bearer <token>` 请求头。`GET /commands` 列出当前角色可执行的操作，`POST /commands/<命令>` 接收 JSON 并返回结构化结果。外部请求走 gateway，Python API 处理业务，worker 处理后台检查，storage 创建一致性快照，audit 顺序校验操作记录。数据库使用 SQLite WAL，Compose 数据卷在普通重启后保留。

| 角色 | 本地示例密码 | 职责 |
| --- | --- | --- |
| viewer | viewer-demo | 读取业务结果 |
| operator | operator-demo | 登记来源数据并处理业务 |
| admin | admin-demo | 签发生效与处置异常 |

设置 `SERVICE_SECRET` 与 `SERVICE_PASSWORD_*` 可替换示例凭证。`SERVICE_PORT` 指定 Compose 发布端口。详见 [HTTP 接口](docs/http.md) 和 [值班手册](docs/shift-guide.md)。

## 目录结构

```
app.py              命令行及后台服务入口
domain/             领域业务、SQLite 表定义及演示数据
  commands.py       HTTP 和 CLI 共用的操作路由及角色限制
  fields.py         服务输入范围、字段和时点校验
  schema.sql        初始业务表和约束
  migrations/       追加业务模块的版本化数据库结构
  seed.py           幂等初始化与完整演示流程
  taxa.py            苗木分类与学名台账
  proofs.py          多语名字证据与裁决
  lexicon.py         多语词表编译与签发
  lookup.py          跨语植物查询
  manifests.py       采购识别单与版本复查
  catalog_order.py   英文目录来源查询与校样识别单（256 出处、两印位、冻结重试）
runtime/            JWT、JSON HTTP 与网关、WAL 存储、后台与审计
docs/               HTTP 接口、运行与恢复手册、具体业务规则及班次操作
fixtures/           可直接阅读及由初始化加载的业务样例（含 english-supply-catalog.json）
tests/              真实 SQLite 隔离测试，按领域模块组织（含 test_catalog_orders.py）
Dockerfile          固定 Python 3.11.2 基础镜像
docker-compose.yml  API、转发、处理、快照与审计五个服务
pyproject.toml      项目元数据和测试发现规则
requirements.txt    应用依赖声明
```

许可证见 [LICENSE](LICENSE)。

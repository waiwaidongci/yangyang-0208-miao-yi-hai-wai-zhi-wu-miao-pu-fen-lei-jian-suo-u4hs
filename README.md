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
runtime/            JWT、JSON HTTP 与网关、WAL 存储、后台与审计
docs/               HTTP 接口、运行与恢复手册、具体业务规则及班次操作
fixtures/           可直接阅读及由初始化加载的业务样例
tests/              真实 SQLite 隔离测试，按领域模块组织
Dockerfile          固定 Python 3.11.2 基础镜像
docker-compose.yml  API、转发、处理、快照与审计五个服务
pyproject.toml      项目元数据和测试发现规则
requirements.txt    应用依赖声明
```

许可证见 [LICENSE](LICENSE)。

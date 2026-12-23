# 独立物料系统设计

[接口](api.md) · [OpenAPI](openapi.json) · [DEMO 模板](../materials/DEMO.csv)

## 目标和边界

系统维护物料目录、库位导航信息和当前库存。一个物料可存放在多个库位，一个库位最多关联一种物料。未分配库位的物料和未放置物料的库位都能独立存在。系统不连接订单、仿真或机器人服务，也不记录取料历史和库存流水。

```mermaid
flowchart LR
  UI[物料管理与库位管理] --> API[HTTP JSON API]
  Client[外部调用方] --> API
  File[CSV 文件] --> Preview[解析与预览]
  Preview -->|二次确认| API
  API --> Service[业务校验]
  Service --> DB[(SQLite)]
```

页面分为物料管理和库位管理。物料页按编码、名称搜索并展示备注、库位数和总库存。库位页按地图筛选，展示关联、数量、导航位姿和高度。删除操作在页面二次确认。外部调用方直接调用删除接口即生效。

## 数据模型

```mermaid
erDiagram
  materials |o--o{ locations : "存放"
  materials {
    TEXT material_code PK
    TEXT name
    TEXT remark
  }
  locations {
    TEXT location_code PK
    TEXT map_name
    TEXT material_code FK
    INTEGER quantity
    REAL x
    REAL y
    REAL yaw
    REAL height
  }
```

### materials

| 字段 | 类型 | 约束及业务含义 |
|---|---|---|
| material_code | TEXT | 主键，手动输入，创建后不可改 |
| name | TEXT | 非空名称，允许不同编码同名 |
| remark | TEXT | 多行备注，默认空字符串，同一物料跨库位共享 |

### locations

| 字段 | 类型 | 约束及业务含义 |
|---|---|---|
| location_code | TEXT | 主键，跨地图唯一，手动输入，创建后不可改 |
| map_name | TEXT | 必填地图名，例如 DEMO |
| material_code | TEXT | 可空外键，引用 materials.material_code |
| quantity | INTEGER | 当前件数，默认 0，非负，未关联时只能为 0 |
| x、y | REAL | 地图坐标系中的机器人底盘导航目标，单位 m |
| yaw | REAL | 底盘到达目标时的朝向，单位度，沿用地图的角度约定 |
| height | REAL | 库位高度，单位 mm，独立可空，非负 |

导航三项必须同时有值或同时为 NULL。NULL 表示未标定，零是有效值。高度不参与导航三元组。编码区分大小写，去掉首尾空白。按地图和关联物料建索引。总库存从库位实时汇总，未分配时为 0。

## 库存与一致性

每次写操作使用 SQLite 的 BEGIN IMMEDIATE 事务并启用外键。数量范围为 0 至 9223372036854775807。服务端同时校验类型和范围。

- 更换物料时必须同时传入新数量，解除关联自动清零。除非显式更新，坐标和高度保持不变。关联物料的库位允许零库存。
- 设置库存为绝对值。增减在写事务内校验余额并更新，超额扣减或溢出返回 409。增减请求不去重，超时后先核对余额，避免盲目重发。
- 删除物料时同一事务内解除关联并将相关库位清零，保留库位和标定信息。删除库位直接移除其余额，保留物料。
- 不支持回溯变动或撤销全量重置。并发写按提交顺序生效，预览期间发生的修改也会被后续重置覆盖。

## CSV 全量重置

UTF-8（允许 BOM），逗号分隔，固定表头。每行描述一个库位及可选物料。仅建物料时，地图、库位、位姿、高度及数量均留空。空库位的物料字段留空，数量填 0 或留空。关联物料时须填编码、名称和数量。同一物料多行的名称和备注须一致。逗号、双引号或多行文本使用标准 CSV 引号规则。

```mermaid
sequenceDiagram
  participant U as 用户
  participant W as 页面
  participant S as 服务
  participant D as SQLite
  U->>W: 选择文件
  W->>S: 提交 CSV 文本预览
  S-->>W: 行号及错误，或数量汇总和文件摘要
  U->>W: 确认全部替换
  W->>S: 原文、摘要和确认标记
  S->>S: 核对摘要并重新校验
  S->>D: 在一个事务内删除旧行并写入新数据
  S-->>W: 返回实际汇总
```

空文件、只有表头、重复库位、冲突物料、非法数值和不完整位姿均拒绝。文件仅在内存中解析，摘要用于核对预览和提交内容。校验失败或写入失败保留旧数据。无增量导入和上传文件存档。

## 运行与初始化

默认仅监听 127.0.0.1:7512，无鉴权，限可信环境。数据库位于数据目录的 stock.sqlite3。首次创建使用仓库内的 DEMO 模板初始化 11 个空库位。后续启动沿用数据库，不会补回已删除的行。旧样例库只在显式迁移时替换。测试使用独立临时目录。

# 物料系统 HTTP 接口

[系统设计](design.md) · [OpenAPI 3.1](openapi.json) · [CSV 模板](../materials/DEMO.csv)

默认基址 `http://127.0.0.1:7512`。无需鉴权，限可信环境。正文为 UTF-8 JSON 对象，最大 8 MiB（含 JSON 转义）。成功返回 200。路径中的编码按单个 URL 段转义。编码必填、手动输入、区分大小写、创建后不可修改。列表无分页，空结果为 `[]`。

## 1. 按物料编码查询库存、备注和库位

`GET /materials/{code}` 按物料编码精确查询。编码始终按字符串处理，例如 `0001-A` 须保留前导零。即使两种物料名称相同，也可用编码区分。

```sh
curl -sS http://127.0.0.1:7512/materials/DEMO-001
```

以 DEMO 的示例线材为例，HTTP 200 返回以下对象。

```json
{
  "material_code": "DEMO-001",
  "name": "示例线材",
  "remark": "防潮",
  "total_quantity": 10,
  "location_count": 1,
  "locations": [
    {
      "location_code": "库位1",
      "map_name": "DEMO",
      "material_code": "DEMO-001",
      "quantity": 10,
      "x": 1.0,
      "y": 2.0,
      "yaw": 90.0,
      "height": 700.0
    }
  ]
}
```

| 想知道什么 | 读取字段 |
|---|---|
| 物料名称和备注 | `name`、`remark`。备注可为空字符串 |
| 所有库位合计还有多少 | `total_quantity` |
| 分布在哪些库位 | `location_count` 是关联库位数，`locations` 列出每个库位 |
| 本次操作哪个库位、该库位有多少 | `locations[].location_code` 和 `locations[].quantity` |

编码不存在时返回 HTTP 404。物料已建档但尚未分配库位时返回 HTTP 200，`locations` 为空数组，总库存为 0。此时需先关联库位。

## 2. 每次增加或扣减 1 件

`POST /locations/{code}/adjust` 路径中填上一步返回的**库位号**。有多个库位时，选择实际存入或取出的那个库位。扣减前检查该库位至少有 1 件，系统不会从其他库位补扣。

| 业务操作 | 请求体 | 假设操作前有 10 件 |
|---|---|---|
| 存入 1 件 | `{"delta":1}` | 11 件 |
| 取出 1 件 | `{"delta":-1}` | 9 件 |

每次操作只发送一次请求。备注中的 `防潮` 不参与数量换算。以下两条命令会实际修改库存，请按需选择一条执行。`%E5%BA%93%E4%BD%8D1` 是“库位1”的 URL 编码。

**存入 1 件**

```sh
curl -sS -X POST 'http://127.0.0.1:7512/locations/%E5%BA%93%E4%BD%8D1/adjust' \
  -H 'Content-Type: application/json' -d '{"delta":1}'
```

**取出 1 件**

```sh
curl -sS -X POST 'http://127.0.0.1:7512/locations/%E5%BA%93%E4%BD%8D1/adjust' \
  -H 'Content-Type: application/json' -d '{"delta":-1}'
```

成功返回 HTTP 200 和更新后的单个库位。例如从 10 件取出 1 件，响应如下。

```json
{"location_code":"库位1","map_name":"DEMO","material_code":"DEMO-001","quantity":9,"x":1.0,"y":2.0,"yaw":90.0,"height":700.0}
```

`quantity` 是该库位操作后的余额。要查物料最新总库存，再次调用 `GET /materials/DEMO-001`，读取 `total_quantity`。

**避免重复扣减**。收到 HTTP 409 和 `{"error":"库存不足"}` 时库存未变化。请求超时则结果未知，先核对库位库存和实际取放情况，切勿自动重发。

## 其他接口与参数参考

### 物料

| 方法和路径 | 请求 | 响应 |
|---|---|---|
| GET /materials | 可选 q，编码或名称忽略大小写子串匹配 | 按编码升序的物料数组，含 location_count 和 total_quantity |
| POST /materials | 必填 material_code、name，可选 remark | 新物料 |
| GET /materials/{code} | 物料编码 | 物料、库位数、总库存和 locations 列表 |
| PATCH /materials/{code} | name、remark 按需提交 | 更新后的物料 |
| DELETE /materials/{code} | 无正文 | deleted 为已删除编码。解除所有关联并清零，保留库位 |

新增请求与响应示例。备注可多行，省略时默认为空字符串。

```json
{"material_code":"M01","name":"线缆袋","remark":"轻拿轻放\n防潮"}
```

### 库位

| 方法和路径 | 请求 | 响应 |
|---|---|---|
| GET /locations | 可选 map_name、material_code 精确匹配，q 对库位号忽略大小写子串匹配，条件取交集 | 库位数组 |
| POST /locations | 必填 location_code、map_name，其他见下表 | 新库位 |
| GET /locations/{code} | 库位号 | 单个库位 |
| PATCH /locations/{code} | 只传变化的可编辑字段 | 更新后的库位 |
| DELETE /locations/{code} | 无正文 | deleted 为已删除编码。移除该库位及其库存，保留物料 |

| 字段 | 规则 |
|---|---|
| location_code | 全部地图中唯一，只在创建时提供 |
| map_name | 非空文本 |
| material_code | 物料编码或 null，关联目标必须存在 |
| quantity | 非负整数，创建默认 0。改绑须传新数量，解除关联自动清零 |
| x、y、yaw | 有限数值，依次为底盘地图 X、Y（米）和朝向（度）。保存后三项全有值或全为 null |
| height | 独立可选，非负高度（毫米）或 null |

示例为模板库位的完整返回值。

```json
{"location_code":"库位1","map_name":"DEMO","material_code":null,"quantity":0,"x":1.0,"y":2.0,"yaw":90.0,"height":700.0}
```

物料已创建后，用 `PATCH /locations/库位1` 绑定 10 件。未提交的导航和高度保持原值。

```json
{"material_code":"M01","quantity":10}
```

### 库存增减的参数和错误处理

`POST /locations/{code}/adjust` 在同一个写事务内读取当前余额、校验并更新库存。路径参数 `code` 为库位号。同一物料分布在多个库位时，只更新指定库位。可先用 `GET /locations?material_code=DEMO-001` 查询候选库位。

请求头使用 `Content-Type: application/json`。正文只接受必填字段 `delta`，类型为非零 JSON 整数，绝对值最大为 9223372036854775807。

| HTTP | 失败原因 | 示例或处理方式 |
|---|---|---|
| 400 | 缺少 delta、值为 0、非整数、超出范围或包含额外字段 | 仅提交一个非零整数增量 |
| 404 | 库位不存在 | 核对库位号及 URL 编码 |
| 409 | 扣减量大于可用库存 | `{"error":"库存不足"}` |
| 409 | 向未关联物料的库位增加库存 | `{"error":"请先关联物料"}` |
| 409 | 增加后超过整数上限 | `{"error":"库存超出上限"}` |

上述错误均不改变库存。扣减量等于当前库存时允许扣至 0，物料关联保留。

**重试注意事项**：增减请求不去重，每次成功都会改变库存。超时不代表写入失败，先查询库位并核对业务操作。存在并发更新时，仅凭最新余额无法判断某次请求是否成功，请勿自动重发。

### 设置绝对库存

`PUT /locations/{code}/quantity` 用于盘点后直接指定余额。例如 `{"quantity":8}` 会将库存设为 8 件。成功返回 HTTP 200 和完整库位。数量为 0 至 9223372036854775807 的整数，未关联物料时只允许 0。浏览器数量输入限 JavaScript 安全整数。

## CSV 全量重置

`GET /template.csv` 下载带 BOM 的 UTF-8 模板。固定表头，以下示例同时包含已关联库位、空库位和未分配物料。

```csv
地图名,库位号,X,Y,朝向,高度,物料编码,物料名称,数量,备注
DEMO,库位1,1.0,2.0,90.0,700,M01,线缆袋,10,轻拿轻放
DEMO,库位2,2.0,2.0,90.0,700,,,0,
,,,,,,M02,纸盒,,防潮
```

每个库位只能出现一次。重复物料编码须使用相同名称和备注。空库位的数量留空或填 0。独立物料行只填写物料编码、名称和可选备注。位姿三项可同时留空，库位高度可独立留空。非法数据返回行号，整批拒绝。

1. `POST /reset/preview` 提交 `{"csv":"完整 CSV 文本"}`。返回 materials（物料数）、locations（库位数）、quantity（总件数）和 digest（原始文本的 SHA-256 十六进制摘要）。预览不写库。
2. `POST /reset` 提交相同 csv、预览返回的 digest 和布尔值 confirm=true。重新校验后在同一事务内替换所有数据，返回相同结构。摘要不匹配或未确认返回 409。上传文件不落盘。

以下调用示例只预览模板，不会写入数据库。

```sh
python3 -c 'import json,sys;print(json.dumps({"csv":sys.stdin.read()}))' < materials/DEMO.csv |
  curl -sS -H 'Content-Type: application/json' --data-binary @- http://127.0.0.1:7512/reset/preview
```

**确认重置会删除所有未出现在文件中的物料和库位，包括其他地图。** 不要在预览和提交之间修改库存。

## 错误

业务错误返回 JSON 对象，例如 `{"error":"库存不足"}`。400 表示输入格式或字段错误，404 表示资源或接口不存在，409 表示编码冲突、库存冲突或重置确认错误，413 表示请求体过大，500 表示内部错误。未实现的 HTTP 方法可能返回 501。

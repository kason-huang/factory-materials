# 物料系统 HTTP 接口

[系统设计](design.md) · [OpenAPI 3.1](openapi.json) · [关键接口调用示例](#关键接口调用示例)

## 全部接口

默认基址为 `http://127.0.0.1:7512`。以下 15 个接口按用途分组。路径中的 `{code}` 在物料接口中表示物料编码，在库位和库存接口中表示库位号。

### 物料管理

| 用途 | 方法和路径 | 输入 | 输出 |
|---|---|---|---|
| 列出或搜索物料 | `GET /materials` | 可选查询参数 `q`，按编码或名称做不区分大小写的子串匹配 | 按编码升序的物料数组，每项含库位数 `location_count` 和库存总量 `total_quantity` |
| 新增物料 | `POST /materials` | 正文必填 `material_code`、`name`，可选 `remark` | 新物料的编码、名称和备注 |
| 按编码查物料、库存及库位 | `GET /materials/{code}` | 路径传物料编码 | 物料基本信息、`location_count`、`total_quantity` 和库位明细数组 `locations` |
| 修改名称或备注 | `PATCH /materials/{code}` | 路径传物料编码，正文按需传 `name`、`remark` | 更新后的编码、名称和备注 |
| 删除物料，保留库位并清零关联库存 | `DELETE /materials/{code}` | 路径传物料编码，无正文 | `deleted` 返回已删除的物料编码 |

### 库位管理

| 用途 | 方法和路径 | 输入 | 输出 |
|---|---|---|---|
| 查找库位或定位物料 | `GET /locations` | 可选查询参数 `map_name`、`material_code` 精确匹配，`q` 按库位号做不区分大小写的子串匹配，条件取交集 | 符合条件的库位数组 |
| 新增库位 | `POST /locations` | 正文必填 `location_code`、`map_name`，可选关联物料、数量、位姿和高度 | 新建的完整库位对象 |
| 查询单个库位 | `GET /locations/{code}` | 路径传库位号 | 完整库位对象，含关联物料、库存和导航信息 |
| 编辑库位或更换关联物料 | `PATCH /locations/{code}` | 路径传库位号，正文只传变更字段。改绑时同时传 `material_code` 和 `quantity` | 更新后的完整库位对象 |
| 删除库位及其库存，保留物料 | `DELETE /locations/{code}` | 路径传库位号，无正文 | `deleted` 返回已删除的库位号 |

### 库存管理

| 用途 | 方法和路径 | 输入 | 输出 |
|---|---|---|---|
| 盘点后设置库存余额 | `PUT /locations/{code}/quantity` | 路径传库位号，正文必填非负整数 `quantity` | 完整库位对象，`quantity` 为设定值 |
| 按实际存取数量增减库存 | `POST /locations/{code}/adjust` | 路径传库位号，正文必填非零整数 `delta`，正数增加、负数扣减 | 完整库位对象，`quantity` 为操作后的库位余额 |

### CSV 全量重置

| 用途 | 方法和路径 | 输入 | 输出 |
|---|---|---|---|
| 下载空库位模板 | `GET /template.csv` | 无参数，无正文 | 带 BOM 的 UTF-8 CSV 文件 |
| 校验文件并预览重置结果，不写库 | `POST /reset/preview` | 正文 `csv` 为完整 CSV 文本 | 物料数 `materials`、库位数 `locations`、总库存 `quantity` 和文本摘要 `digest` |
| 确认替换所有地图下的物料、库位和库存 | `POST /reset` | 正文传原始 `csv`、预览返回的 `digest` 和布尔值 `confirm=true` | 重置成功后的物料数、库位数、总库存和摘要，字段与预览一致 |

## 参数与错误处理

### 通用约定

服务无鉴权，仅限可信环境。正文使用 `Content-Type: application/json`，编码为 UTF-8，最大 8 MiB（含 JSON 转义）。成功返回 HTTP 200，除模板下载外均返回 JSON。列表无分页，空结果为 `[]`。

编码按字符串传递，区分大小写，创建后不可修改。路径参数按单个 URL 段转义。物料名称必填，备注支持多行，省略时默认为空字符串。

### 库位对象字段

| 字段 | 规则 |
|---|---|
| location_code | 全部地图中唯一，只在创建时提供 |
| map_name | 非空文本 |
| material_code | 物料编码或 null，关联目标必须存在 |
| quantity | 非负整数，创建默认 0。改绑须传新数量，解除关联自动清零 |
| x、y、yaw | 有限数值，依次为底盘地图 X、Y（米）和朝向（度）。保存后三项全有值或全为 null |
| height | 独立可选，非负高度（毫米）或 null |

### 数量限制与并发

`quantity` 的范围为 0 至 9223372036854775807，`delta` 的绝对值不得超过该上限。浏览器数量输入限 JavaScript 安全整数。未关联物料的库位只能保持零库存。设置绝对值会覆盖原余额。增减操作在同一写事务内读取余额、校验并更新指定库位。

### 错误响应

业务错误返回 JSON 对象，例如 `{"error":"库存不足"}`。400 表示输入格式或字段错误，404 表示资源或接口不存在，409 表示编码冲突、库存冲突或重置确认错误，413 表示请求体过大，500 表示内部错误。未实现的 HTTP 方法可能返回 501。

以下为增减库存时常见的错误。

| HTTP | 失败原因 | 示例或处理方式 |
|---|---|---|
| 400 | 缺少 delta、值为 0、非整数、超出范围或包含额外字段 | 仅提交一个非零整数增量 |
| 404 | 库位不存在 | 核对库位号及 URL 编码 |
| 409 | 扣减量大于可用库存 | `{"error":"库存不足"}` |
| 409 | 向未关联物料的库位增加库存 | `{"error":"请先关联物料"}` |
| 409 | 增加后超过整数上限 | `{"error":"库存超出上限"}` |

上述错误均不改变库存。扣减量等于当前库存时允许扣至 0，物料关联保留。

**重试注意事项**：增减请求不去重，每次成功都会改变库存。超时不代表写入失败，先查询库位并核对业务操作。存在并发更新时，仅凭最新余额无法判断某次请求是否成功，请勿自动重发。

## 关键接口调用示例

### 1. 按物料编码查询库存、备注和库位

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

### 2. 每次增加或扣减 1 件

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

### 3. 使用 CSV 文件全量重置数据库

**重置会用 CSV 内容替换所有地图的物料、库位及库存。** 文件中未列出的数据将被删除。预览不会修改数据库，确认后才会写入。服务不保存上传文件，请自行保留原 CSV。

#### 选择文件

| 文件 | 重置后的结果 |
|---|---|
| [DEMO 空库位模板](../materials/DEMO.csv) | 保留模板中的 11 个库位，清空物料和库存 |

**通过页面操作**。打开[物料系统](http://127.0.0.1:7512/)，点击「数据重置」，选择 CSV 文件，点击「校验并预览」。核对物料种类、库位数和库存总量后，点击「确认清空并替换」。如只想检查文件，点击「取消」。

#### CSV 文件格式

`GET /template.csv` 下载带 BOM 的 UTF-8 模板。固定表头，以下示例同时包含已关联库位、空库位和未分配物料。

```csv
地图名,库位号,X,Y,朝向,高度,物料编码,物料名称,数量,备注
DEMO,库位1,1.0,2.0,90.0,700,M01,线缆袋,10,轻拿轻放
DEMO,库位2,2.0,2.0,90.0,700,,,0,
,,,,,,M02,纸盒,,防潮
```

每个库位只能出现一次。重复物料编码须使用相同名称和备注。空库位的数量留空或填 0。独立物料行只填写物料编码、名称和可选备注。位姿三项可同时留空，库位高度可独立留空。非法数据返回行号，整批拒绝。

#### 通过 API 重置

客户端读取文件后，将完整文本放入 JSON 的 `csv` 字段，以 `Content-Type: application/json` 发送。服务端无法通过客户端的本地文件路径读取内容。

1. `POST /reset/preview` 提交 `{"csv":"完整 CSV 文本"}`。返回 materials（物料数）、locations（库位数）、quantity（总件数）和 digest（原始文本的 SHA-256 十六进制摘要）。预览不写库。
2. `POST /reset` 提交相同 csv、预览返回的 digest 和布尔值 confirm=true。重新校验后在同一事务内替换所有数据，返回相同结构。摘要不匹配或未确认返回 409。上传文件不落盘。

#### 从文件执行预览和重置

在项目根目录运行以下命令。替换最后一行的文件路径即可使用其他 CSV。示例只读取一次文件，确保两次提交的文本完全相同。只有输入大写 `RESET` 才会执行重置，直接回车则取消。

```sh
python3 -c '
import json, sys
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

base = "http://127.0.0.1:7512"
csv_text = Path(sys.argv[1]).read_text(encoding="utf-8-sig")

def post(path, **params):
    body = json.dumps({"csv": csv_text, **params}, ensure_ascii=False).encode()
    request = Request(base + path, body, {"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        sys.exit(f"HTTP {exc.code} {exc.read().decode()}")

preview = post("/reset/preview")
print("预览", preview)
if input("将覆盖所有地图的数据。输入 RESET 确认，回车取消：") == "RESET":
    result = post("/reset", digest=preview["digest"], confirm=True)
    print("重置成功", result)
else:
    print("已取消，数据库未改动")
' materials/DEMO.csv
```

CSV 校验失败返回 HTTP 400，请按错误提示修正后重新预览。写入失败时事务回滚。预览不会锁定数据库，期间发生的库存变动也会被重置覆盖。若提交后网络超时，先通过 `GET /materials` 和 `GET /locations` 核对结果再决定是否重试。

### 4. 新增物料并关联已有库位

调用 `POST /materials` 创建物料。以下 JSON 同时展示请求和成功响应。

```json
{"material_code":"M01","name":"线缆袋","remark":"轻拿轻放\n防潮"}
```

假设库位1尚未关联物料，调用 `GET /locations/库位1` 返回以下对象。

```json
{"location_code":"库位1","map_name":"DEMO","material_code":null,"quantity":0,"x":1.0,"y":2.0,"yaw":90.0,"height":700.0}
```

物料已创建后，用 `PATCH /locations/库位1` 绑定 10 件。未提交的导航和高度保持原值。

```json
{"material_code":"M01","quantity":10}
```

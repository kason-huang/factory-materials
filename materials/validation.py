import csv
import hashlib
import io
import sys
import re
from pathlib import Path

MAX = 2**63 - 1
TEMPLATE = Path(__file__).with_name("DEMO.csv")
HEADER = "地图名,库位号,X,Y,朝向,高度,物料编码,物料名称,数量,备注".split(",")
POSE = ("x", "y", "yaw")


class Error(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def fields(data, allowed):
    unknown = set(data) - set(allowed)
    if unknown:
        raise Error("不支持的字段：" + ", ".join(sorted(unknown)))


def text(value, key):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise Error(f"{key} 必须为非空文本")
    return value.strip()


def material(data):
    remark = data.get("remark", "")
    if not isinstance(remark, str):
        raise Error("备注必须为文本")
    return dict(material_code=text(data.get("material_code"), "物料编码"),
                name=text(data.get("name"), "物料名称"), remark=remark)


def count(value):
    if type(value) is not int or not 0 <= value <= MAX:
        raise Error("数量须为非负的 64 位整数")
    return value


def location(data):
    code = data.get("material_code")
    row = dict(location_code=text(data.get("location_code"), "库位号"),
               map_name=text(data.get("map_name"), "地图名"),
               material_code=None if code is None else text(code, "物料编码"),
               quantity=count(data.get("quantity", 0)))
    if row["quantity"] and code is None:
        raise Error("未关联物料的库位数量必须为零")
    for key in (*POSE, "height"):
        val = data.get(key)
        if val is not None:
            if type(val) not in (int, float) or not -sys.float_info.max <= val <= sys.float_info.max:
                raise Error(f"{key} 必须是有限数值")
            if key == "height" and val < 0:
                raise Error("高度不能为负数")
        row[key] = val
    if sum(row[k] is not None for k in POSE) not in (0, 3):
        raise Error("X、Y、朝向须同时填写或同时留空")
    return row


def parse_csv(raw):
    if not isinstance(raw, str):
        raise Error("请提供 CSV 文本")
    reader = csv.reader(io.StringIO(raw.removeprefix("\ufeff"), newline=""), strict=True)
    items, bins = {}, {}
    line = 1
    try:
        if next(reader, None) != HEADER:
            raise Error("表头须为 " + ",".join(HEADER))
        while True:
            line = reader.line_num + 1
            cells = next(reader, None)
            if cells is None:
                break
            if not cells:
                continue
            if len(cells) != len(HEADER):
                raise Error("每行应有 10 列")
            area, loc, x, y, yaw, height, code, name, qty, note = cells
            area, loc, code, qty = (v.strip() for v in (area, loc, code, qty))
            if code:
                item = material(dict(material_code=code, name=name, remark=note))
                if items.setdefault(code, item) != item:
                    raise Error(f"物料 {code} 名称或备注不一致")
            elif name or note:
                raise Error("缺少物料编码")
            if not loc:
                if not code or any((area, x, y, yaw, height, qty)):
                    raise Error("缺少库位号，单独建物料时须留空所有库位字段")
                continue
            if loc in bins:
                raise Error(f"库位 {loc} 重复")
            if not qty and not code:
                qty = "0"
            if not re.fullmatch(r"[0-9]+", qty):
                raise Error("库存数量须为非负整数")
            coords = {}
            for key, value in zip((*POSE, "height"), (x, y, yaw, height)):
                try:
                    coords[key] = float(value) if value.strip() else None
                except ValueError:
                    raise Error(f"{key} 不是有效数值") from None
            bins[loc] = location(dict(location_code=loc, map_name=area,
                                      material_code=code or None, quantity=int(qty), **coords))
    except (Error, ValueError, csv.Error) as exc:
        raise Error(f"第 {line} 行：{exc}") from exc
    if not items and not bins:
        raise Error("文件没有数据行")
    summary = dict(materials=len(items), locations=len(bins),
                   quantity=sum(b["quantity"] for b in bins.values()),
                   digest=hashlib.sha256(raw.encode()).hexdigest())
    return list(items.values()), list(bins.values()), summary

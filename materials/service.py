from .storage import database, replace
from .validation import Error, MAX, POSE, count, fields, location, material, parse_csv

LOCATION_FIELDS = ("map_name", "material_code", "quantity", *POSE, "height")


def find(db, resource, code):
    key = "material_code" if resource == "materials" else "location_code"
    row = db.execute(f"SELECT * FROM {resource} WHERE {key}=?", (code,)).fetchone()
    if row is None:
        raise Error("找不到物料" if resource == "materials" else "找不到库位", 404)
    return dict(row)


def list_rows(db, resource, query):
    needle = query.get("q", "").casefold()
    if resource == "materials":
        totals = {}
        for code, qty in db.execute("SELECT material_code,quantity FROM locations WHERE material_code IS NOT NULL"):
            n, total = totals.get(code, (0, 0))
            totals[code] = n + 1, total + qty
        result = []
        for row in db.execute("SELECT * FROM materials ORDER BY material_code"):
            code = row["material_code"]
            if needle in code.casefold() or needle in row["name"].casefold():
                n, total = totals.get(code, (0, 0))
                result.append(dict(row, location_count=n, total_quantity=total))
        return result
    return [dict(r) for r in db.execute("SELECT * FROM locations ORDER BY rowid")
            if all(not query.get(k) or query[k] == r[k] for k in ("map_name", "material_code"))
            and needle in r["location_code"].casefold()]


def write_material(db, code, data):
    if code is None:
        fields(data, ("material_code", "name", "remark"))
        row = material(data)
        db.execute("INSERT INTO materials VALUES (:material_code,:name,:remark)", row)
    else:
        fields(data, ("name", "remark"))
        row = material(find(db, "materials", code) | data)
        db.execute("UPDATE materials SET name=:name,remark=:remark WHERE material_code=:material_code", row)
    return row


def write_location(db, code, data):
    if code is None:
        fields(data, ("location_code", *LOCATION_FIELDS))
        row = location(data)
    else:
        fields(data, LOCATION_FIELDS)
        old = find(db, "locations", code)
        if "material_code" in data and old["material_code"] != data["material_code"]:
            if data["material_code"] is None:
                data = {"quantity": 0, **data}
            elif "quantity" not in data:
                raise Error("更换物料时请填写新数量")
        row = location(old | data)
    if row["material_code"] is not None:
        find(db, "materials", row["material_code"])
    if code is None:
        db.execute("""INSERT INTO locations VALUES
            (:location_code,:map_name,:material_code,:quantity,:x,:y,:yaw,:height)""", row)
    else:
        db.execute("""UPDATE locations SET map_name=:map_name,material_code=:material_code,
            quantity=:quantity,x=:x,y=:y,yaw=:yaw,height=:height WHERE location_code=:location_code""", row)
    return row


def set_quantity(db, code, data, adjust):
    old = find(db, "locations", code)
    if adjust:
        fields(data, ("delta",))
        delta = data.get("delta")
        if type(delta) is not int or not 0 < abs(delta) <= MAX:
            raise Error("delta 必须是非零整数且绝对值不能超过 64 位有符号整数上限")
        qty = old["quantity"] + delta
        if not 0 <= qty <= MAX:
            raise Error("库存不足" if qty < 0 else "库存超出上限", 409)
    else:
        fields(data, ("quantity",))
        qty = count(data.get("quantity"))
    if old["material_code"] is None and qty:
        raise Error("请先关联物料", 409)
    db.execute("UPDATE locations SET quantity=? WHERE location_code=?", (qty, code))
    return old | {"quantity": qty}


class Materials:
    def __init__(self, path):
        self.path = path

    def dispatch(self, method, path, query, body):
        if method == "POST" and path in (("reset", "preview"), ("reset",)):
            items, bins, summary = parse_csv(body.get("csv"))
            if path == ("reset",):
                if body.get("confirm") is not True or body.get("digest") != summary["digest"]:
                    raise Error("请重新预览并确认相同的文件", 409)
                with database(self.path, True) as db:
                    replace(db, items, bins)
            return summary
        if not path or path[0] not in ("locations", "materials"):
            raise Error("接口不存在", 404)
        resource = path[0]
        with database(self.path, method != "GET") as db:
            if len(path) == 1 and method == "GET":
                return list_rows(db, resource, query)
            if len(path) == 2 and method == "GET":
                row = find(db, resource, path[1])
                if resource == "materials":
                    bins = list_rows(db, "locations", {"material_code": path[1]})
                    row.update(locations=bins, location_count=len(bins),
                               total_quantity=sum(b["quantity"] for b in bins))
                return row
            if (len(path), method) in ((1, "POST"), (2, "PATCH")):
                writer = write_material if resource == "materials" else write_location
                return writer(db, path[1] if len(path) == 2 else None, body)
            if len(path) == 2 and method == "DELETE":
                code = path[1]
                find(db, resource, code)
                if resource == "materials":
                    db.execute("UPDATE locations SET material_code=NULL,quantity=0 WHERE material_code=?", (code,))
                    db.execute("DELETE FROM materials WHERE material_code=?", (code,))
                else:
                    db.execute("DELETE FROM locations WHERE location_code=?", (code,))
                return {"deleted": code}
            if resource == "locations" and len(path) == 3 and (method, path[2]) in (
                    ("PUT", "quantity"), ("POST", "adjust")):
                return set_quantity(db, path[1], body, path[2] == "adjust")
            raise Error("接口不存在", 404)

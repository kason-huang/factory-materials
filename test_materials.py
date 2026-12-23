import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from materials.http import serve
from materials.service import Materials
from materials.storage import initialize, database
from materials.validation import Error, HEADER, MAX, parse_csv


class Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "stock.sqlite3"
        initialize(self.path)
        self.service = Materials(self.path)
        self.csv = ",".join(HEADER) + """
B,L1,0,-1,90,700,A,纸盒,2,"第一行
第二行"
B,L2,,,,,A,纸盒,3,"第一行
第二行"
C,L3,,,,100,,,0,
,,,,,,B,未分配,,备注
"""

    def api(self, method, path, **body):
        return self.service.dispatch(method, tuple(path.split('/')), {}, body)

    def seed(self):
        self.api("POST", "materials", material_code="A", name="线")
        self.api("PATCH", "locations/库位1", material_code="A", quantity=3)

    def test_template(self):
        rows = self.api("GET", "locations")
        self.assertEqual([r["location_code"] for r in rows], ["库位" + str(i) for i in range(1, 12)])
        self.assertTrue(all(r["map_name"] == "DEMO" and not r["quantity"] and
                            r["material_code"] is None for r in rows))
        self.assertEqual([r["height"] for r in rows], [700]*11)
        self.assertEqual((rows[-1]["x"], rows[-1]["y"], rows[-1]["yaw"]), (11.0, 2.0, 90.0))
        self.api("DELETE", "locations/库位1")
        initialize(self.path)
        self.assertEqual(len(self.api("GET", "locations")), 10)

    def test_relations(self):
        self.seed()
        self.api("POST", "locations", location_code="L", map_name="C", material_code="A", quantity=1)
        self.api("PATCH", "materials/A", remark="一\n二")
        item = self.api("GET", "materials/A")
        self.assertEqual((item["remark"], item["total_quantity"], len(item["locations"])), ("一\n二", 4, 2))
        self.api("DELETE", "materials/A")
        self.assertTrue(all(not r["quantity"] and r["material_code"] is None for r in self.api("GET", "locations")))
        self.assertEqual(self.api("GET", "locations/库位1")["x"], 1.0)

    def test_change_material(self):
        self.seed()
        self.api("POST", "materials", material_code="B", name="纸盒")
        with self.assertRaises(Error):
            self.api("PATCH", "locations/库位1", material_code="B")
        row = self.api("PATCH", "locations/库位1", material_code="B", quantity=7)
        self.assertEqual((row["quantity"], row["yaw"]), (7, 90.0))
        self.assertEqual(self.api("PATCH", "locations/库位1", material_code=None)["quantity"], 0)

    def test_validation(self):
        for data in [dict(x=1), dict(yaw=0, y=2), dict(height=-1), dict(quantity=2),
                     dict(quantity=True), dict(map_name=" "), dict(material_code="missing"),
                     dict(height=float("inf"))]:
            with self.subTest(data=data), self.assertRaises(Error):
                self.api("POST", "locations", **(dict(map_name="B", location_code="L") | data))
        with self.assertRaises(Error):
            self.api("PATCH", "locations/库位1", location_code="other")
        self.api("PATCH", "locations/库位1", x=None, y=None, yaw=None, height=0)

    def test_atomic_adjust(self):
        self.seed()
        def take(_):
            try:
                self.api("POST", "locations/库位1/adjust", delta=-1)
                return 1
            except Error as exc:
                self.assertEqual(exc.status, 409)
                return 0
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(take, range(10))), 3)
        self.api("PUT", "locations/库位1/quantity", quantity=MAX)
        with self.assertRaises(Error):
            self.api("POST", "locations/库位1/adjust", delta=1)

    def test_preview_and_reset(self):
        summary = self.api("POST", "reset/preview", csv=self.csv)
        self.assertEqual((summary["locations"], summary["materials"], summary["quantity"]), (3, 2, 5))
        for confirm, raw in [(False, self.csv), (True, self.csv + "\n")]:
            with self.assertRaises(Error):
                self.api("POST", "reset", csv=raw, digest=summary["digest"], confirm=confirm)
        self.assertEqual(len(self.api("GET", "locations")), 11)
        self.api("POST", "reset", csv=self.csv, digest=summary["digest"], confirm=True)
        self.assertEqual(self.api("GET", "materials/A")["remark"], "第一行\n第二行")
        self.assertEqual(self.api("GET", "materials/B")["total_quantity"], 0)
        self.assertEqual(len(self.service.dispatch("GET", ("locations",), {"map_name": "B"}, {})), 2)
        self.assertEqual(len(list(self.path.parent.iterdir())), 1)

    def test_invalid_csv(self):
        for raw in ["", self.csv.splitlines()[0], self.csv.replace("L2", "L1"),
                    self.csv.replace("纸盒", "不同", 1), self.csv.replace("0,-1,90", "0,,90"),
                    self.csv.replace("700", "nan"), self.csv.replace(",3,", ",-3,")]:
            with self.assertRaisesRegex(Error, "行"):
                parse_csv(raw)

    def test_rollback(self):
        self.seed()
        with database(self.path, True) as db:
            db.execute("""CREATE TRIGGER prevent_insert BEFORE INSERT ON locations
                BEGIN SELECT RAISE(ABORT, 'test'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.api("POST", "reset", csv=self.csv, digest=parse_csv(self.csv)[2]["digest"], confirm=True)
        self.assertEqual(self.api("GET", "materials/A")["total_quantity"], 3)
        self.assertEqual(len(self.api("GET", "locations")), 11)

    def test_http(self):
        with serve(self.service.dispatch, 0) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}"
            try:
                for route in ("/stock", "/picks", "/initialization", "/orders"):
                    with self.assertRaises(HTTPError) as exc:
                        urlopen(url + route)
                    self.assertEqual(exc.exception.code, 404)
                request = Request(url + "/materials", json.dumps(dict(name="线", material_code="X")).encode(),
                                  headers={"Content-Type": "application/json"})
                with urlopen(request) as response:
                    self.assertEqual(json.load(response)["name"], "线")
                with self.assertRaises(HTTPError) as exc:
                    urlopen(request)
                self.assertEqual(exc.exception.code, 409)
            finally:
                server.shutdown()

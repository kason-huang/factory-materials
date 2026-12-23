import argparse
from pathlib import Path

from .http import serve
from .service import Materials
from .storage import initialize
from .validation import TEMPLATE


def main():
    parser = argparse.ArgumentParser(description="物料与库位管理")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7512)
    parser.add_argument("--data", type=Path, default=Path("var"))
    args = parser.parse_args()
    args.data.mkdir(parents=True, exist_ok=True)
    db = args.data / "stock.sqlite3"
    initialize(db)
    service = Materials(db)
    here = Path(__file__).parent
    assets = {(): ("text/html; charset=utf-8", "index.html"),
              ("app.js",): ("text/javascript; charset=utf-8", "app.js"),
              ("style.css",): ("text/css; charset=utf-8", "style.css")}

    def dispatch(method, path, query, body):
        if method == "GET" and path in assets:
            mime, name = assets[path]
            return mime, (here / name).read_bytes()
        if method == "GET" and path == ("template.csv",):
            return "text/csv; charset=utf-8", b"\xef\xbb\xbf" + TEMPLATE.read_bytes()
        return service.dispatch(method, path, query, body)

    with serve(dispatch, args.port, args.host) as server:
        print(f"Materials http://{args.host}:{server.server_port}  {db.resolve()}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

"""python3 -m tools.experiment_viewer build|serve."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .build import ROOT, build_report, update_catalog


class ReportHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        root = Path(self.directory).resolve()
        path = (root / unquote(urlsplit(self.path).path).lstrip("/")).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            self.send_error(403, "Outside report directory")
            return None
        if path.is_dir() and not (path / "index.html").is_file():
            self.send_error(404)
            return None
        if path.is_dir():
            try:
                (path / "index.html").resolve().relative_to(root)
            except ValueError:
                self.send_error(403)
                return None
        return super().send_head()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description="本地实验目录与逐步 HTML 回放，不运行 Habitat 或调用模型")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="将一个或多个跑次冻结为 HTML 报告")
    build.add_argument("--run", type=Path)
    build.add_argument("--topic", default="new_baseline")
    build.add_argument("--output", type=Path, default=ROOT / "reports")
    build.add_argument("--plugin", default=None)
    build.add_argument("--description", default=None, help="本轮改动说明；仅加入新报告快照，不改原始跑次")
    serve = sub.add_parser("serve", help="只提供生成后的报告目录")
    serve.add_argument("--directory", type=Path, default=ROOT / "reports")
    serve.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.command == "build":
        runs = [args.run] if args.run else sorted((ROOT / "topics" / args.topic / "results").glob("*/meta.json"))
        for run in runs:
            if run.name == "meta.json":
                run = run.parent
            print(build_report(run, args.output, plugin=args.plugin, description=args.description) / "index.html", flush=True)
        print("目录:", update_catalog(args.output), flush=True)
    else:
        if not (args.directory / "index.html").exists():
            parser.error("未找到报告目录，请先运行 build")
        server = ThreadingHTTPServer(("127.0.0.1", args.port),
            partial(ReportHandler, directory=str(args.directory.resolve())))
        print(f"Local: http://localhost:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()


if __name__ == "__main__":
    main()

import ast
from pathlib import Path


def test_configured_parallelism_is_not_limited_by_host_without_429():
    src = Path(__file__).resolve().parents[1] / "app" / "app.py"
    tree = ast.parse(src.read_text())
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "next_download_job")
    ns = {}
    exec(compile(ast.Module(body=[func], type_ignores=[]), str(src), "exec"), ns)
    pick = ns["next_download_job"]
    pending = {1: (11, "", "archive.org"), 2: (12, "", "archive.org"), 3: (13, "", "example.org")}
    assert pick(pending, {"archive.org"}, {}, 100) == 1
    assert pick(pending, {"archive.org"}, {"archive.org": 200}, 100) == 3
    assert pick(pending, set(), {"archive.org": 200}, 200) == 1

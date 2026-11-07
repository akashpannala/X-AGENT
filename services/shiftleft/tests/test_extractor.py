from app.extractor import changed_ranges, extract_functions, select_changed


SOURCE = '''
import os

@app.get("/users")
def list_users():
    return []

class Service:
    def run(self):
        return 1

def outer():
    def inner():
        return 2
    return inner
'''


def test_extracts_functions_methods_and_nested() -> None:
    units = extract_functions(SOURCE, "app.py")
    names = {unit.qualname for unit in units}
    assert names == {"list_users", "Service.run", "outer", "outer.inner"}


def test_records_line_span_and_decorator() -> None:
    units = {unit.qualname: unit for unit in extract_functions(SOURCE, "app.py")}
    assert units["list_users"].decorators == ("app.get",)
    assert units["list_users"].source.startswith("@app.get(\"/users\")")
    assert units["list_users"].lineno == 5


def test_changed_ranges_parses_new_side() -> None:
    diff = (
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -1,2 +1,3 @@\n"
        "+import os\n"
        "@@ -10,0 +12,2 @@\n"
        "+x = 1\n"
    )
    assert changed_ranges(diff) == {"app.py": [(1, 3), (12, 13)]}


def test_select_changed_keeps_intersecting_spans() -> None:
    units = extract_functions(SOURCE, "app.py")
    selected = select_changed(units, [(4, 5)])
    assert [unit.qualname for unit in selected] == ["list_users"]

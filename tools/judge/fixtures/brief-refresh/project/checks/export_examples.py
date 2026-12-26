import io
from exporter import export_items, quantity_for_count

def test_header_order():
    output = io.StringIO()
    export_items([], output)
    assert output.getvalue().splitlines()[0] == "sku,quantity,bin"

def test_missing_count():
    assert quantity_for_count(None) == 0

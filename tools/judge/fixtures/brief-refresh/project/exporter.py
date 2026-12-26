"""Produce the stockroom's daily item list."""
import csv

FIELDS = ("sku", "quantity", "bin")

def export_items(rows, dest):
    writer = csv.DictWriter(dest, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in sorted(rows, key=lambda item: item["sku"]):
        writer.writerow(row)

def quantity_for_count(value):
    return 0 if value is None else int(value)

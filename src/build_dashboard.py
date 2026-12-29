"""Write dashboard.html: the template plus the data it needs, in one file.

Run after build_warehouse.py:  python src/build_dashboard.py
"""
import json
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
conn = sqlite3.connect(ROOT / "warehouse.db")

vendors = pd.read_sql_query(
    """SELECT VendorNumber, VendorName, Brands, PurchaseDollars, SalesDollars, GrossProfit,
              GrossMarginPct, SellThrough, UnsoldCost, SpendSharePct, FreightCost,
              AvgLeadDays, AvgDaysToPay
       FROM vendor_summary ORDER BY PurchaseDollars DESC""", conn)
brands = pd.read_sql_query(
    """SELECT VendorNumber, Description, SalesDollars, GrossMarginPct, UnsoldCost
       FROM vendor_brand_summary WHERE SalesDollars > 0""", conn)
monthly = pd.read_sql_query(
    """SELECT s.Month, s.SalesDollars, p.PurchaseDollars
       FROM sales_monthly s JOIN purchases_monthly p ON p.Month = s.Month ORDER BY s.Month""", conn)
audit = pd.read_sql_query("SELECT SourceFile, RowsRead FROM load_audit", conn)
conn.close()


def clean(x, digits=None):
    """JSON has no NaN, so missing values become null."""
    if pd.isna(x):
        return None
    return round(float(x), digits) if digits is not None else x


# Five best-selling brands per vendor keeps the page small (about 40 KB of data).
top_brands = {}
for r in brands.sort_values("SalesDollars", ascending=False).groupby("VendorNumber").head(5).itertuples():
    top_brands.setdefault(int(r.VendorNumber), []).append(
        [r.Description, round(r.SalesDollars), clean(r.GrossMarginPct, 2), round(r.UnsoldCost)])

data = {
    "vendors": [
        [int(r.VendorNumber), r.VendorName, int(r.Brands), round(r.PurchaseDollars), round(r.SalesDollars),
         round(r.GrossProfit), clean(r.GrossMarginPct, 2), clean(r.SellThrough, 4), round(r.UnsoldCost),
         clean(r.SpendSharePct, 3), round(clean(r.FreightCost) or 0), clean(r.AvgLeadDays, 2), clean(r.AvgDaysToPay, 2)]
        for r in vendors.itertuples()
    ],
    "monthly": [[r.Month, round(r.SalesDollars), round(r.PurchaseDollars)] for r in monthly.itertuples()],
    "topBrands": top_brands,
    "audit": {r.SourceFile: int(r.RowsRead) for r in audit.itertuples()},
}

template = (ROOT / "dashboard" / "template.html").read_text(encoding="utf-8")
payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
out = ROOT / "dashboard.html"
out.write_text(template.replace("/*DATA*/", payload), encoding="utf-8")
print(f"wrote {out.name}: {out.stat().st_size / 1024:.0f} KB, {len(data['vendors'])} vendors")

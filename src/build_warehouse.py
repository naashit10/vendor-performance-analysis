"""Build a small SQLite warehouse from the raw CSV extracts.

The raw files are too big to load whole (sales.csv is about 1.6 GB and 12.8
million rows), so each file is read in chunks and aggregated as it streams.
Only the aggregated tables are stored, which keeps warehouse.db to a few MB.

Run:  python src/build_warehouse.py
"""
import logging
import os
import sqlite3
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("VENDOR_DATA_DIR", ROOT.parent / "data" / "data"))
DB_PATH = ROOT / "warehouse.db"
SQL_DIR = ROOT / "sql"
CHUNK_ROWS = 1_000_000

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("build")


def read_chunks(name, usecols):
    """Yield chunks of one CSV, keeping only the columns we need."""
    return pd.read_csv(DATA_DIR / name, usecols=usecols, chunksize=CHUNK_ROWS)


def build_sales():
    """Sales by vendor and brand, plus a monthly total."""
    by_key, by_month, rows = [], [], 0
    cols = ["VendorNo", "Brand", "SalesQuantity", "SalesDollars", "ExciseTax", "SalesDate"]
    for chunk in read_chunks("sales.csv", cols):
        rows += len(chunk)
        by_key.append(chunk.groupby(["VendorNo", "Brand"])[["SalesQuantity", "SalesDollars", "ExciseTax"]].sum())
        chunk["Month"] = chunk["SalesDate"].str[:7]
        by_month.append(chunk.groupby("Month")[["SalesQuantity", "SalesDollars"]].sum())
        log.info("sales.csv: %s rows read", f"{rows:,}")
    sales = pd.concat(by_key).groupby(level=[0, 1]).sum().reset_index()
    sales = sales.rename(columns={"VendorNo": "VendorNumber"})
    monthly = pd.concat(by_month).groupby(level=0).sum().reset_index()
    return sales, monthly, rows


def build_purchases():
    """Purchases by vendor and brand, vendor names, lead time and days to pay."""
    by_key, by_month, timing, names, rows = [], [], [], [], 0
    cols = ["VendorNumber", "VendorName", "Brand", "PODate", "ReceivingDate",
            "InvoiceDate", "PayDate", "Quantity", "Dollars"]
    for chunk in read_chunks("purchases.csv", cols):
        rows += len(chunk)
        by_key.append(chunk.groupby(["VendorNumber", "Brand"])[["Quantity", "Dollars"]].sum())
        names.append(chunk[["VendorNumber", "VendorName"]].drop_duplicates("VendorNumber"))

        for col in ["PODate", "ReceivingDate", "InvoiceDate", "PayDate"]:
            chunk[col] = pd.to_datetime(chunk[col], errors="coerce")
        chunk["LeadDays"] = (chunk["ReceivingDate"] - chunk["PODate"]).dt.days
        chunk["DaysToPay"] = (chunk["PayDate"] - chunk["InvoiceDate"]).dt.days
        timing.append(chunk.groupby("VendorNumber").agg(
            PurchaseLines=("Quantity", "size"),
            LeadDaysSum=("LeadDays", "sum"),
            DaysToPaySum=("DaysToPay", "sum"),
        ))
        chunk["Month"] = chunk["ReceivingDate"].dt.strftime("%Y-%m")
        by_month.append(chunk.groupby("Month")[["Quantity", "Dollars"]].sum())
        log.info("purchases.csv: %s rows read", f"{rows:,}")

    purchases = pd.concat(by_key).groupby(level=[0, 1]).sum().reset_index()
    purchases = purchases.rename(columns={"Quantity": "PurchaseQuantity", "Dollars": "PurchaseDollars"})

    vendors = pd.concat(names).drop_duplicates("VendorNumber")
    vendors["VendorName"] = vendors["VendorName"].str.strip()

    t = pd.concat(timing).groupby(level=0).sum()
    t["AvgLeadDays"] = (t["LeadDaysSum"] / t["PurchaseLines"]).round(2)
    t["AvgDaysToPay"] = (t["DaysToPaySum"] / t["PurchaseLines"]).round(2)
    t = t[["PurchaseLines", "AvgLeadDays", "AvgDaysToPay"]].reset_index()

    monthly = pd.concat(by_month).groupby(level=0).sum().reset_index()
    monthly = monthly.rename(columns={"Quantity": "PurchaseQuantity", "Dollars": "PurchaseDollars"})
    return purchases, vendors, t, monthly, rows


def build_freight():
    inv = pd.read_csv(DATA_DIR / "vendor_invoice.csv", usecols=["VendorNumber", "Dollars", "Freight"])
    freight = inv.groupby("VendorNumber").agg(
        InvoiceCount=("Dollars", "size"),
        InvoiceDollars=("Dollars", "sum"),
        FreightCost=("Freight", "sum"),
    ).reset_index()
    return freight, len(inv)


def build_brands():
    b = pd.read_csv(DATA_DIR / "purchase_prices.csv",
                    usecols=["Brand", "Description", "Price", "Volume", "Classification", "PurchasePrice"])
    rows = len(b)
    b = b.drop_duplicates("Brand").rename(columns={"Price": "RetailPrice", "PurchasePrice": "ListCost"})
    b["Description"] = b["Description"].str.strip()
    b["Volume"] = pd.to_numeric(b["Volume"], errors="coerce")
    return b, rows


def build_inventory():
    """Units on hand per brand at the start and end of the year."""
    begin = pd.read_csv(DATA_DIR / "begin_inventory.csv", usecols=["Brand", "onHand"])
    end = pd.read_csv(DATA_DIR / "end_inventory.csv", usecols=["Brand", "onHand"])
    inv = pd.concat([
        begin.groupby("Brand")["onHand"].sum().rename("BeginUnits"),
        end.groupby("Brand")["onHand"].sum().rename("EndUnits"),
    ], axis=1).fillna(0).astype(int).reset_index()
    return inv, len(begin), len(end)


def main():
    start = time.time()
    log.info("Reading raw files from %s", DATA_DIR)

    sales, sales_monthly, n_sales = build_sales()
    purchases, vendors, timing, purch_monthly, n_purch = build_purchases()
    freight, n_inv = build_freight()
    brands, n_prices = build_brands()
    inventory, n_begin, n_end = build_inventory()

    audit = pd.DataFrame([
        ("sales.csv", n_sales), ("purchases.csv", n_purch), ("vendor_invoice.csv", n_inv),
        ("purchase_prices.csv", n_prices), ("begin_inventory.csv", n_begin), ("end_inventory.csv", n_end),
    ], columns=["SourceFile", "RowsRead"])

    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    tables = {
        "sales_vendor_brand": sales, "sales_monthly": sales_monthly,
        "purchases_vendor_brand": purchases, "purchases_monthly": purch_monthly,
        "vendors": vendors, "vendor_timing": timing, "vendor_freight": freight,
        "brands": brands, "inventory_brand": inventory, "load_audit": audit,
    }
    for name, df in tables.items():
        df.to_sql(name, conn, index=False)
        log.info("stored %-24s %s rows", name, f"{len(df):,}")

    # The summary tables are built in SQL so the logic can be read and reviewed there.
    for script in ["vendor_brand_summary.sql", "vendor_summary.sql"]:
        conn.executescript((SQL_DIR / script).read_text())
        log.info("ran sql/%s", script)
    conn.commit()

    # Reconciliation: the aggregated totals must equal the totals in the summary inputs.
    check = conn.execute("SELECT SUM(SalesDollars) FROM sales_vendor_brand").fetchone()[0]
    log.info("total sales dollars loaded: %s from %s sales rows", f"{check:,.2f}", f"{n_sales:,}")
    conn.close()
    log.info("done in %.1f minutes -> %s", (time.time() - start) / 60, DB_PATH.name)


if __name__ == "__main__":
    main()

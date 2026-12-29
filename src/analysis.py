"""Analyse the vendor warehouse and write charts, CSV exports and a findings file.

Run after build_warehouse.py:  python src/analysis.py
"""
import json
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
FIG = OUT / "figures"
FIG.mkdir(parents=True, exist_ok=True)

BLUE, GREY, RED = "#2563eb", "#9ca3af", "#dc2626"
plt.rcParams.update({
    "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "figure.dpi": 130, "savefig.bbox": "tight",
})


def millions(x, _=None):
    return f"${x / 1e6:,.0f}M"


def short(name, n=26):
    return name if len(name) <= n else name[: n - 1] + "…"


def save(fig, name):
    fig.savefig(FIG / name)
    plt.close(fig)


conn = sqlite3.connect(ROOT / "warehouse.db")
vendors = pd.read_sql_query("SELECT * FROM vendor_summary", conn)
brands = pd.read_sql_query("SELECT * FROM vendor_brand_summary", conn)
sales_m = pd.read_sql_query("SELECT * FROM sales_monthly ORDER BY Month", conn)
purch_m = pd.read_sql_query("SELECT * FROM purchases_monthly ORDER BY Month", conn)
audit = pd.read_sql_query("SELECT * FROM load_audit", conn)
conn.close()

findings = {}

# ---- 1. Overall picture -------------------------------------------------
total_purchases = vendors["PurchaseDollars"].sum()
total_sales = vendors["SalesDollars"].sum()
total_profit = vendors["GrossProfit"].sum()
findings["overview"] = {
    "vendors": int(len(vendors)),
    "vendor_brand_rows": int(len(brands)),
    "sales_rows_read": int(audit.loc[audit.SourceFile == "sales.csv", "RowsRead"].iloc[0]),
    "purchase_rows_read": int(audit.loc[audit.SourceFile == "purchases.csv", "RowsRead"].iloc[0]),
    "purchase_dollars": round(total_purchases, 2),
    "sales_dollars": round(total_sales, 2),
    "gross_profit": round(total_profit, 2),
    "gross_margin_pct": round(100 * total_profit / total_sales, 2),
}

# ---- 2. How concentrated is spend? --------------------------------------
v = vendors.sort_values("PurchaseDollars", ascending=False).reset_index(drop=True)
v["CumSharePct"] = v["PurchaseDollars"].cumsum() / total_purchases * 100
top10 = v.head(10)
findings["concentration"] = {
    "top10_spend_share_pct": round(top10["PurchaseDollars"].sum() / total_purchases * 100, 1),
    "vendors_for_80pct_spend": int((v["CumSharePct"] < 80).sum() + 1),
    "largest_vendor": top10.loc[0, "VendorName"],
    "largest_vendor_share_pct": round(top10.loc[0, "SpendSharePct"], 1),
}

fig, ax = plt.subplots(figsize=(9, 4.6))
ax.bar(range(10), top10["PurchaseDollars"].to_numpy(), color=BLUE)
ax.set_xticks(range(10))
ax.set_xticklabels([short(n, 18) for n in top10["VendorName"]], rotation=40, ha="right")
ax.yaxis.set_major_formatter(FuncFormatter(millions))
ax.set_title("Ten vendors take %.0f%% of purchase spend" % findings["concentration"]["top10_spend_share_pct"])
# Label each bar with its share of total spend (one axis, no second scale).
for i, (dollars, share) in enumerate(zip(top10["PurchaseDollars"], top10["SpendSharePct"])):
    ax.text(i, dollars, f"{share:.1f}%", ha="center", va="bottom", fontsize=9)
ax.set_ylabel("Purchase spend (label = share of total)")
save(fig, "01_spend_concentration.png")

# ---- 3. Which big vendors earn the best margin? -------------------------
big = vendors.sort_values("SalesDollars", ascending=False).head(15).sort_values("GrossMarginPct")
fig, ax = plt.subplots(figsize=(8, 5.2))
colors = [BLUE if m >= findings["overview"]["gross_margin_pct"] else GREY for m in big["GrossMarginPct"]]
ax.barh([short(n) for n in big["VendorName"]], big["GrossMarginPct"].to_numpy(), color=colors)
ax.axvline(findings["overview"]["gross_margin_pct"], color=RED, ls="--", lw=1)
ax.set_xlabel("Gross margin on units sold (%)")
ax.set_title("Margin of the 15 largest vendors (dashed line = overall margin)")
save(fig, "02_margin_by_vendor.png")
findings["margin"] = {
    "best_large_vendor": big.iloc[-1]["VendorName"],
    "best_large_vendor_margin_pct": float(big.iloc[-1]["GrossMarginPct"]),
    "weakest_large_vendor": big.iloc[0]["VendorName"],
    "weakest_large_vendor_margin_pct": float(big.iloc[0]["GrossMarginPct"]),
}

# ---- 4. Brands worth promoting: high margin, low sales ------------------
sold = brands[brands["SalesDollars"] > 0].copy()
low_sales = sold["SalesDollars"].quantile(0.25)
high_margin = sold["GrossMarginPct"].quantile(0.75)
promo = sold[(sold["SalesDollars"] <= low_sales) & (sold["GrossMarginPct"] >= high_margin)]
loss = sold[sold["GrossMarginPct"] < 0]
findings["brands"] = {
    "brands_with_sales": int(len(sold)),
    "low_sales_threshold": round(low_sales, 2),
    "high_margin_threshold_pct": round(high_margin, 2),
    "promotion_candidates": int(len(promo)),
    "sold_below_cost": int(len(loss)),
    "sold_below_cost_sales_dollars": round(loss["SalesDollars"].sum(), 2),
    "never_sold": int((brands["SalesQuantity"] == 0).sum()),
}

fig, ax = plt.subplots(figsize=(8.5, 5))
ax.scatter(sold["SalesDollars"].to_numpy(), sold["GrossMarginPct"].to_numpy(), s=6, color=GREY, alpha=0.35, label="All brands")
ax.scatter(promo["SalesDollars"].to_numpy(), promo["GrossMarginPct"].to_numpy(), s=8, color=BLUE, label="High margin, low sales")
ax.set_xscale("log")
ax.set_ylim(-25, 100)
ax.axhline(high_margin, color=BLUE, ls=":", lw=1)
ax.axvline(low_sales, color=BLUE, ls=":", lw=1)
ax.set_xlabel("Sales dollars (log scale)")
ax.set_ylabel("Gross margin (%)")
ax.set_title("%d brands earn a high margin but barely sell" % len(promo))
ax.legend(frameon=False, loc="lower right")
save(fig, "03_brand_margin_vs_sales.png")

# ---- 5. Where is money tied up in unsold stock? -------------------------
stuck = vendors.sort_values("UnsoldCost", ascending=False).head(10).sort_values("UnsoldCost")
findings["unsold"] = {
    "total_unsold_cost": round(vendors["UnsoldCost"].sum(), 2),
    "share_of_purchases_pct": round(100 * vendors["UnsoldCost"].sum() / total_purchases, 2),
    "largest_vendor": stuck.iloc[-1]["VendorName"],
    "largest_vendor_unsold_cost": float(stuck.iloc[-1]["UnsoldCost"]),
    "top10_share_pct": round(100 * stuck["UnsoldCost"].sum() / vendors["UnsoldCost"].sum(), 1),
}
fig, ax = plt.subplots(figsize=(8, 4.6))
ax.barh([short(n) for n in stuck["VendorName"]], stuck["UnsoldCost"].to_numpy(), color=BLUE)
ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"${x / 1e6:.1f}M"))
ax.set_title("Cost of stock bought in the year but not sold, top 10 vendors")
save(fig, "04_unsold_stock.png")

# ---- 6. Seasonality: do purchases follow sales? -------------------------
m = sales_m.merge(purch_m, on="Month")
fig, ax = plt.subplots(figsize=(9, 4.2))
ax.plot(m["Month"].str[5:].tolist(), m["SalesDollars"].to_numpy(), color=BLUE, marker="o", ms=4, label="Sales")
ax.plot(m["Month"].str[5:].tolist(), m["PurchaseDollars"].to_numpy(), color=GREY, marker="o", ms=4, label="Purchases (by receiving date)")
ax.yaxis.set_major_formatter(FuncFormatter(millions))
ax.set_xlabel("Month of 2024")
ax.set_title("Sales peak in July and December, and purchases track them")
ax.legend(frameon=False)
save(fig, "05_monthly_sales_vs_purchases.png")
peak = m.sort_values("SalesDollars", ascending=False)
findings["seasonality"] = {
    "peak_months": peak["Month"].head(2).tolist(),
    "peak_month_sales": [round(x, 2) for x in peak["SalesDollars"].head(2)],
    "lowest_month": peak.iloc[-1]["Month"],
    "lowest_month_sales": round(peak.iloc[-1]["SalesDollars"], 2),
    "sales_purchase_correlation": round(m["SalesDollars"].corr(m["PurchaseDollars"]), 3),
}

# ---- 7. Freight, lead time and payment timing ---------------------------
w = vendors["PurchaseLines"]
findings["timing"] = {
    "avg_lead_days_weighted": round((vendors["AvgLeadDays"] * w).sum() / w.sum(), 2),
    "avg_days_to_pay_weighted": round((vendors["AvgDaysToPay"] * w).sum() / w.sum(), 2),
    "lead_days_range": [float(vendors["AvgLeadDays"].min()), float(vendors["AvgLeadDays"].max())],
    "days_to_pay_range": [float(vendors["AvgDaysToPay"].min()), float(vendors["AvgDaysToPay"].max())],
    "freight_pct_range": [float(vendors["FreightPctOfInvoice"].min()), float(vendors["FreightPctOfInvoice"].max())],
    "total_freight": round(vendors["FreightCost"].sum(), 2),
}

# ---- Exports ------------------------------------------------------------
vendors.to_csv(OUT / "vendor_summary.csv", index=False)
brands.to_csv(OUT / "vendor_brand_summary.csv", index=False)
promo.sort_values("GrossMarginPct", ascending=False).to_csv(OUT / "promotion_candidates.csv", index=False)
(OUT / "findings.json").write_text(json.dumps(findings, indent=2))
print(json.dumps(findings, indent=2))

# Vendor Performance Analysis

A Python and SQL analysis of one year of purchasing and sales data for a liquor retailer: which vendors the business depends on, which ones earn the best margin, and where money is tied up in stock that didn't sell.

The raw sales file is 1.6 GB and 12.8 million rows, so the pipeline reads every file in chunks, aggregates as it goes, and stores only the aggregated tables in a 3 MB SQLite database. The full build runs in under a minute on a laptop.

**[Open the live dashboard](https://naashit10.github.io/vendor-performance-analysis/dashboard.html)**

## Dashboard

`dashboard.html` is a single self-contained page: open it in any browser, no server or install needed. It shows the headline figures, the largest vendors on four measures, monthly sales against purchases, margin against vendor size, and a sortable, searchable table of all 126 vendors. Selecting a vendor shows its terms, stock and best-selling brands. It is rebuilt from the warehouse with `python src/build_dashboard.py`.

## Results

All figures are for calendar year 2024.

| Measure | Value |
|---|---|
| Vendors | 126 |
| Vendor and brand combinations | 10,692 |
| Sales rows processed | 12,825,363 |
| Purchase rows processed | 2,372,474 |
| Purchases | $321.9M |
| Sales | $451.6M |
| Gross profit on units sold | $138.5M (30.7% margin) |

### 1. Spend is concentrated in a few vendors

The ten largest vendors account for 65.3% of purchase spend, and 17 of the 126 vendors account for 80%. Diageo North America alone is 15.8%.

![Spend concentration](outputs/figures/01_spend_concentration.png)

### 2. Margin varies by more than 11 points among the largest vendors

Among the 15 largest vendors by sales, margin runs from 26.8% (Jim Beam Brands) to 38.3% (Wine Group). The wine-heavy vendors sit above the overall 30.7% and the big spirits vendors sit below it.

![Margin by vendor](outputs/figures/02_margin_by_vendor.png)

### 3. 492 brands earn a high margin but barely sell

These brands are in the bottom quarter for sales (under $810 for the year) and the top quarter for margin (above 35.5%). They are candidates for promotion or better shelf placement. The list is in `outputs/promotion_candidates.csv`.

At the other end, 104 brands sold below their average purchase cost ($1.6M of sales), and 178 brands were purchased but never sold.

![Brand margin against sales](outputs/figures/03_brand_margin_vs_sales.png)

### 4. $15.6M of the year's purchases was left unsold

That is 4.8% of purchase spend. Ten vendors hold 64.9% of it, led by Martignetti Companies at $1.9M.

![Unsold stock](outputs/figures/04_unsold_stock.png)

### 5. Sales peak in July and December

December ($52.3M) and July ($49.7M) are the strongest months and February ($28.9M) the weakest. Monthly purchases follow sales closely (correlation 0.92).

![Monthly sales and purchases](outputs/figures/05_monthly_sales_vs_purchases.png)

### 6. Freight and payment timing don't separate vendors

Freight is between 0.46% and 0.54% of invoice value for every vendor, goods arrive 7.6 days after the purchase order on average, and invoices are paid about 36 days after the invoice date. None of these varies enough between vendors to be a negotiating point, so the levers are margin and stock, not logistics.

## How it works

```
raw CSV files (6 files, about 2 GB)
        |
        |  src/build_warehouse.py   read in 1M-row chunks, aggregate while streaming
        v
warehouse.db (SQLite, 3 MB)         10 aggregated tables + a load audit
        |
        |  sql/vendor_brand_summary.sql, sql/vendor_summary.sql
        v
vendor_brand_summary, vendor_summary
        |
        |  src/analysis.py
        v
outputs/  charts, CSV exports, findings.json
```

- **`src/build_warehouse.py`** reads sales, purchases, invoices, price list and inventory. Sales and purchases are grouped by vendor and brand inside each chunk and the chunk results are combined at the end, so memory use stays flat whatever the file size.
- **`sql/vendor_brand_summary.sql`** joins purchases, sales, vendors and the price list into one row per vendor and brand.
- **`sql/vendor_summary.sql`** rolls that up to one row per vendor and adds spend share (window function), freight and timing.
- **`src/analysis.py`** produces the charts and numbers above.

### Two decisions worth explaining

**Gross profit is measured on units sold.** Profit is sales minus the cost of the units actually sold (sales quantity × average unit cost), not sales minus everything purchased. Subtracting all purchases would make a vendor look unprofitable just because it was restocked late in the year. Stock that was bought and not sold is reported separately as `UnsoldCost`.

**The load is checked.** The build records how many rows it read from each file in a `load_audit` table and logs the total sales dollars loaded. An earlier version of this project wrote each chunk of the sales file with `if_exists='replace'`, which silently kept only the last 2.8 million of 12.8 million rows and made most vendors look loss-making. Comparing row counts against the source file is what exposed it.

## Run it

```bash
pip install -r requirements.txt
python src/build_warehouse.py
python src/analysis.py
python src/build_dashboard.py
```

The raw files are expected in `../data/data`. To use another location, set the `VENDOR_DATA_DIR` environment variable.

## Data

The data is a publicly available practice dataset of a liquor retailer's inventory, purchases and sales. The raw files are too large for this repository and are not included. `outputs/vendor_summary.csv` and `outputs/vendor_brand_summary.csv` are small enough to load straight into Power BI or Excel.

## Limits

- Sell-through can exceed 1 because stock held at the start of the year is sold during it. `UnsoldCost` is floored at zero for that reason.
- $0.44M of sales (758 vendor and brand pairs) has no matching purchase in the year, because it was sold from opening stock. It is excluded from the summary tables.
- Unit cost is a yearly average per vendor and brand, so price changes within the year are smoothed out.

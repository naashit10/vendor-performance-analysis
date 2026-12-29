-- One row per vendor: spend, sales, margin, stock left over, freight and timing.

DROP TABLE IF EXISTS vendor_summary;

CREATE TABLE vendor_summary AS
WITH rolled AS (
    SELECT
        VendorNumber,
        VendorName,
        COUNT(*)              AS Brands,
        SUM(PurchaseQuantity) AS PurchaseQuantity,
        SUM(PurchaseDollars)  AS PurchaseDollars,
        SUM(SalesQuantity)    AS SalesQuantity,
        SUM(SalesDollars)     AS SalesDollars,
        SUM(GrossProfit)      AS GrossProfit,
        SUM(UnsoldCost)       AS UnsoldCost
    FROM vendor_brand_summary
    GROUP BY VendorNumber, VendorName
)
SELECT
    r.VendorNumber,
    r.VendorName,
    r.Brands,
    r.PurchaseQuantity,
    ROUND(r.PurchaseDollars, 2) AS PurchaseDollars,
    r.SalesQuantity,
    ROUND(r.SalesDollars, 2)    AS SalesDollars,
    ROUND(r.GrossProfit, 2)     AS GrossProfit,
    CASE WHEN r.SalesDollars > 0
         THEN ROUND(100.0 * r.GrossProfit / r.SalesDollars, 2) END AS GrossMarginPct,
    ROUND(r.SalesQuantity * 1.0 / r.PurchaseQuantity, 4)           AS SellThrough,
    ROUND(r.UnsoldCost, 2)      AS UnsoldCost,
    ROUND(100.0 * r.PurchaseDollars / SUM(r.PurchaseDollars) OVER (), 3) AS SpendSharePct,
    ROUND(f.FreightCost, 2)     AS FreightCost,
    CASE WHEN f.InvoiceDollars > 0
         THEN ROUND(100.0 * f.FreightCost / f.InvoiceDollars, 3) END AS FreightPctOfInvoice,
    t.PurchaseLines,
    t.AvgLeadDays,
    t.AvgDaysToPay
FROM rolled r
LEFT JOIN vendor_freight f ON f.VendorNumber = r.VendorNumber
LEFT JOIN vendor_timing  t ON t.VendorNumber = r.VendorNumber
ORDER BY r.PurchaseDollars DESC;

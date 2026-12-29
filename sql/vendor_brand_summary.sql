-- One row per vendor and brand: what was bought, what was sold, and what it earned.
--
-- Gross profit is measured on the units actually sold (sales minus the cost of
-- those units), not as sales minus all purchases. A vendor that was restocked
-- late in the year would otherwise look unprofitable just for holding stock.

DROP TABLE IF EXISTS vendor_brand_summary;

CREATE TABLE vendor_brand_summary AS
WITH cost AS (
    SELECT
        VendorNumber,
        Brand,
        PurchaseQuantity,
        PurchaseDollars,
        PurchaseDollars * 1.0 / PurchaseQuantity AS AvgUnitCost
    FROM purchases_vendor_brand
    WHERE PurchaseQuantity > 0
      AND PurchaseDollars > 0
),
sold AS (
    SELECT
        c.VendorNumber,
        c.Brand,
        c.PurchaseQuantity,
        c.PurchaseDollars,
        c.AvgUnitCost,
        COALESCE(s.SalesQuantity, 0) AS SalesQuantity,
        COALESCE(s.SalesDollars, 0)  AS SalesDollars,
        COALESCE(s.ExciseTax, 0)     AS ExciseTax
    FROM cost c
    LEFT JOIN sales_vendor_brand s
           ON s.VendorNumber = c.VendorNumber
          AND s.Brand = c.Brand
)
SELECT
    sold.VendorNumber,
    v.VendorName,
    sold.Brand,
    b.Description,
    b.Classification,
    b.Volume,
    b.RetailPrice,
    sold.PurchaseQuantity,
    ROUND(sold.PurchaseDollars, 2)                               AS PurchaseDollars,
    ROUND(sold.AvgUnitCost, 4)                                   AS AvgUnitCost,
    sold.SalesQuantity,
    ROUND(sold.SalesDollars, 2)                                  AS SalesDollars,
    ROUND(sold.ExciseTax, 2)                                     AS ExciseTax,
    ROUND(sold.SalesDollars - sold.SalesQuantity * sold.AvgUnitCost, 2) AS GrossProfit,
    CASE WHEN sold.SalesDollars > 0 THEN
        ROUND(100.0 * (sold.SalesDollars - sold.SalesQuantity * sold.AvgUnitCost) / sold.SalesDollars, 2)
    END                                                          AS GrossMarginPct,
    ROUND(sold.SalesQuantity * 1.0 / sold.PurchaseQuantity, 4)   AS SellThrough,
    ROUND(MAX(sold.PurchaseQuantity - sold.SalesQuantity, 0) * sold.AvgUnitCost, 2) AS UnsoldCost
FROM sold
JOIN vendors v      ON v.VendorNumber = sold.VendorNumber
LEFT JOIN brands b  ON b.Brand = sold.Brand;

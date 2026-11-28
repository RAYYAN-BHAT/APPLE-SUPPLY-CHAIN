CREATE OR REPLACE VIEW v_box_inventory AS
SELECT
    ab.box_batch_id,
    f.farmer_id,
    f.farmer_name,
    o.orchard_id,
    o.orchard_name,
    ab.variety_name,
    ab.grade,
    ab.packed_date,
    ab.box_count AS total_boxes,
    COALESCE(SUM(d.boxes_sent), 0)::INT AS boxes_dispatched,
    ab.box_count - COALESCE(SUM(d.boxes_sent), 0)::INT AS remaining_boxes
FROM apple_boxes ab
JOIN orchard o ON o.orchard_id = ab.orchard_id
JOIN farmer f ON f.farmer_id = o.farmer_id
LEFT JOIN dispatches d ON d.box_batch_id = ab.box_batch_id
GROUP BY
    ab.box_batch_id, f.farmer_id, f.farmer_name, o.orchard_id, o.orchard_name,
    ab.variety_name, ab.grade, ab.packed_date, ab.box_count;

CREATE OR REPLACE VIEW v_pending_dues AS
SELECT
    d.dispatch_id,
    f.farmer_id,
    f.farmer_name,
    o.orchard_id,
    o.orchard_name,
    d.buyer_or_mandi,
    d.dispatch_date,
    (d.boxes_sent * d.rate_per_box) - d.transport_cost - d.mandi_commission - d.misc_deductions AS net_receivable,
    COALESCE(SUM(p.amount_paid), 0) AS total_paid,
    ((d.boxes_sent * d.rate_per_box) - d.transport_cost - d.mandi_commission - d.misc_deductions)
        - COALESCE(SUM(p.amount_paid), 0) AS pending_amount
FROM dispatches d
JOIN apple_boxes ab ON d.box_batch_id = ab.box_batch_id
JOIN orchard o      ON ab.orchard_id = o.orchard_id
JOIN farmer f       ON o.farmer_id = f.farmer_id
LEFT JOIN payments_received p ON d.dispatch_id = p.dispatch_id
GROUP BY d.dispatch_id, f.farmer_id, f.farmer_name, o.orchard_id, o.orchard_name
HAVING ((d.boxes_sent * d.rate_per_box) - d.transport_cost - d.mandi_commission - d.misc_deductions)
    - COALESCE(SUM(p.amount_paid), 0) > 0;

CREATE OR REPLACE VIEW v_dispatch_balances AS
WITH payment_totals AS (
    SELECT dispatch_id, SUM(amount_paid) AS total_paid
    FROM payments_received
    GROUP BY dispatch_id
),
dispatch_values AS (
    SELECT
        d.dispatch_id,
        f.farmer_id,
        f.farmer_name,
        o.orchard_id,
        o.orchard_name,
        d.buyer_or_mandi,
        d.dispatch_date,
        (d.boxes_sent * d.rate_per_box)
            - d.transport_cost - d.mandi_commission - d.misc_deductions AS net_receivable,
        COALESCE(p.total_paid, 0) AS total_paid
    FROM dispatches d
    JOIN apple_boxes ab ON ab.box_batch_id = d.box_batch_id
    JOIN orchard o ON o.orchard_id = ab.orchard_id
    JOIN farmer f ON f.farmer_id = o.farmer_id
    LEFT JOIN payment_totals p ON p.dispatch_id = d.dispatch_id
)
SELECT
    dispatch_id,
    farmer_id,
    farmer_name,
    orchard_id,
    orchard_name,
    buyer_or_mandi,
    dispatch_date,
    net_receivable,
    total_paid,
    net_receivable - total_paid AS balance,
    CASE
        WHEN total_paid > net_receivable THEN 'Overpaid'
        WHEN total_paid = net_receivable THEN 'Paid'
        ELSE 'Pending'
    END AS payment_status
FROM dispatch_values;

CREATE OR REPLACE VIEW v_annual_profit AS
WITH yearly_revenue AS (
    SELECT
        ab.orchard_id,
        EXTRACT(YEAR FROM d.dispatch_date)::INT AS year,
        SUM((d.boxes_sent * d.rate_per_box) - d.transport_cost - d.mandi_commission - d.misc_deductions) AS net_revenue
    FROM dispatches d
    JOIN apple_boxes ab ON d.box_batch_id = ab.box_batch_id
    GROUP BY ab.orchard_id, EXTRACT(YEAR FROM d.dispatch_date)
),
yearly_expenses AS (
    SELECT
        orchard_id,
        EXTRACT(YEAR FROM expense_date)::INT AS year,
        SUM(amount) AS total_expenses
    FROM expenses
    GROUP BY orchard_id, EXTRACT(YEAR FROM expense_date)
)
SELECT
    f.farmer_id,
    f.farmer_name,
    o.orchard_id,
    o.orchard_name,
    COALESCE(r.year, e.year) AS year,
    COALESCE(r.net_revenue, 0) AS net_revenue,
    COALESCE(e.total_expenses, 0) AS total_expenses,
    COALESCE(r.net_revenue, 0) - COALESCE(e.total_expenses, 0) AS net_profit
FROM yearly_revenue r
FULL OUTER JOIN yearly_expenses e
    ON r.orchard_id = e.orchard_id AND r.year = e.year
JOIN orchard o ON o.orchard_id = COALESCE(r.orchard_id, e.orchard_id)
JOIN farmer f  ON f.farmer_id = o.farmer_id
ORDER BY year DESC, net_profit DESC;

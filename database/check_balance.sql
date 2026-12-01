-- ============================================================================
-- Audit Konsistensi Saldo vs Ledger Transaksi
-- Membandingkan kolom cards.balance dengan:
--   SUM(topup berstatus success) - SUM(parking_fee berstatus success)
--
-- Interpretasi hasil:
--   0 baris  -> semua saldo kartu sinkron 100% dengan ledger transactions.
--   >=1 baris -> ditemukan ketidaksinkronan (indikasi manipulasi langsung / bug).
-- ============================================================================

USE emoney;

SELECT
    audit.card_id,
    audit.uid,
    audit.owner_name,
    audit.status,
    audit.recorded_balance,
    audit.total_topup,
    audit.total_parking_fee,
    audit.calculated_balance,
    (audit.recorded_balance - audit.calculated_balance) AS discrepancy
FROM (
    SELECT
        c.id AS card_id,
        c.uid,
        c.owner_name,
        c.status,
        c.balance AS recorded_balance,
        COALESCE(SUM(CASE WHEN t.type = 'topup' AND t.status = 'success' THEN t.amount ELSE 0 END), 0) AS total_topup,
        COALESCE(SUM(CASE WHEN t.type = 'parking_fee' AND t.status = 'success' THEN t.amount ELSE 0 END), 0) AS total_parking_fee,
        (
            COALESCE(SUM(CASE WHEN t.type = 'topup' AND t.status = 'success' THEN t.amount ELSE 0 END), 0)
            - COALESCE(SUM(CASE WHEN t.type = 'parking_fee' AND t.status = 'success' THEN t.amount ELSE 0 END), 0)
        ) AS calculated_balance
    FROM cards c
    LEFT JOIN transactions t ON t.card_id = c.id
    GROUP BY c.id, c.uid, c.owner_name, c.status, c.balance
) AS audit
WHERE audit.recorded_balance <> audit.calculated_balance
ORDER BY audit.card_id ASC;

-- ============================================================================
-- Data Awal Kartu Uji e-Money RFID/NFC
-- Jalankan: mysql -u root -p emoney < database/seed.sql
-- Zona Waktu: Asia/Jakarta (+07:00)
-- ============================================================================

SET NAMES utf8mb4;
SET time_zone = '+07:00';

USE emoney;

START TRANSACTION;

-- 3 kartu uji dengan UID heksadesimal huruf besar, variasi saldo & status:
-- 1) A1B2C3D4 : kartu aktif, saldo cukup (Rp25.000)
-- 2) E5F60718 : kartu aktif, saldo kurang untuk tarif minimum Rp2.000 (untuk uji T7)
-- 3) 99AABBCC : kartu terblokir, memiliki saldo Rp10.000 (untuk uji blokir / 409)
INSERT IGNORE INTO cards (uid, owner_name, balance, status) VALUES
    ('A1B2C3D4', 'Budi Santoso', 25000, 'active'),
    ('E5F60718', 'Siti Rahmawati', 1000, 'active'),
    ('99AABBCC', 'Andi Wijaya', 10000, 'blocked');

-- Catat transaksi awal ke ledger agar audit check_balance.sql langsung sinkron (0 baris).
INSERT IGNORE INTO transactions (
    card_id, type, amount, balance_before, balance_after, ref_id, performed_by, status
)
SELECT
    c.id, 'topup', 25000, 0, 25000, 'SEED-TOPUP-A1B2C3D4', NULL, 'success'
FROM cards c
WHERE c.uid = 'A1B2C3D4';

INSERT IGNORE INTO transactions (
    card_id, type, amount, balance_before, balance_after, ref_id, performed_by, status
)
SELECT
    c.id, 'topup', 1000, 0, 1000, 'SEED-TOPUP-E5F60718', NULL, 'success'
FROM cards c
WHERE c.uid = 'E5F60718';

INSERT IGNORE INTO transactions (
    card_id, type, amount, balance_before, balance_after, ref_id, performed_by, status
)
SELECT
    c.id, 'topup', 10000, 0, 10000, 'SEED-TOPUP-99AABBCC', NULL, 'success'
FROM cards c
WHERE c.uid = '99AABBCC';

COMMIT;

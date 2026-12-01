-- ============================================================================
-- Pembuatan User Aplikasi Terbatas (Least Privilege)
-- Jalankan sebagai root/DBA: mysql -u root -p < database/db_user.sql
-- CATATAN: Ganti password placeholder sebelum digunakan di produksi/demo.
-- ============================================================================

CREATE USER IF NOT EXISTS 'app_user'@'localhost'
    IDENTIFIED BY 'GantiPasswordKuat_AppUser!2026';

-- Hak akses minimal per tabel pada database emoney:
-- Tidak ada hak DROP, ALTER, TRUNCATE, CREATE, atau DELETE di tabel mana pun.
-- Tabel transactions dan security_logs bersifat append-only (hanya SELECT & INSERT).

GRANT SELECT, INSERT, UPDATE ON emoney.admins TO 'app_user'@'localhost';
GRANT SELECT, INSERT, UPDATE ON emoney.cards TO 'app_user'@'localhost';
GRANT SELECT, INSERT, UPDATE ON emoney.parking_sessions TO 'app_user'@'localhost';
GRANT SELECT, INSERT ON emoney.transactions TO 'app_user'@'localhost';
GRANT SELECT, INSERT ON emoney.security_logs TO 'app_user'@'localhost';

FLUSH PRIVILEGES;

-- ============================================================================
-- Skema Database e-Money RFID/NFC Gerbang Parkir Kampus
-- Target DBMS : MySQL 8.0+ / MariaDB 10.4+
-- Engine      : InnoDB (mendukung transaksi ACID, row-level locking, FK)
-- Zona Waktu  : Asia/Jakarta (+07:00 / WIB)
-- ============================================================================

SET NAMES utf8mb4;
SET time_zone = '+07:00';

CREATE DATABASE IF NOT EXISTS emoney
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE emoney;

-- ----------------------------------------------------------------------------
-- 1. Tabel admins: menyimpan akun admin dan operator untuk akses web admin
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS admins (
    id INT NOT NULL AUTO_INCREMENT,
    username VARCHAR(50) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin', 'operator') NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_admins_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- 2. Tabel cards: menyimpan kartu RFID/NFC terdaftar dan saldo terkini
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cards (
    id INT NOT NULL AUTO_INCREMENT,
    uid VARCHAR(20) NOT NULL,
    owner_name VARCHAR(100) NOT NULL,
    balance INT NOT NULL DEFAULT 0,
    status ENUM('active', 'blocked') NOT NULL DEFAULT 'active',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_cards_uid (uid),
    CONSTRAINT chk_cards_balance_non_negative CHECK (balance >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- 3. Tabel transactions: ledger append-only seluruh mutasi saldo
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transactions (
    id INT NOT NULL AUTO_INCREMENT,
    card_id INT NOT NULL,
    type ENUM('topup', 'parking_fee') NOT NULL,
    amount INT NOT NULL,
    balance_before INT NOT NULL,
    balance_after INT NOT NULL,
    ref_id VARCHAR(64) NOT NULL,
    performed_by INT NULL,
    status ENUM('success', 'failed') NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_transactions_ref_id (ref_id),
    KEY idx_transactions_card_created (card_id, created_at),
    KEY idx_transactions_type_status (type, status),
    KEY idx_transactions_created_at (created_at),
    CONSTRAINT chk_transactions_amount_positive CHECK (amount > 0),
    CONSTRAINT chk_transactions_balances_non_negative CHECK (balance_before >= 0 AND balance_after >= 0),
    CONSTRAINT fk_transactions_card
        FOREIGN KEY (card_id) REFERENCES cards (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_transactions_admin
        FOREIGN KEY (performed_by) REFERENCES admins (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- 4. Tabel parking_sessions: mencatat waktu masuk, keluar, dan tarif parkir
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parking_sessions (
    id INT NOT NULL AUTO_INCREMENT,
    card_id INT NOT NULL,
    entry_time DATETIME NOT NULL,
    exit_time DATETIME NULL,
    fee INT NOT NULL DEFAULT 0,
    status ENUM('open', 'closed') NOT NULL DEFAULT 'open',
    PRIMARY KEY (id),
    KEY idx_parking_sessions_card_status (card_id, status),
    KEY idx_parking_sessions_entry_time (entry_time),
    CONSTRAINT chk_parking_sessions_fee_non_negative CHECK (fee >= 0),
    CONSTRAINT fk_parking_sessions_card
        FOREIGN KEY (card_id) REFERENCES cards (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- 5. Tabel security_logs: audit log percobaan akses tidak sah & anomali
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS security_logs (
    id INT NOT NULL AUTO_INCREMENT,
    event VARCHAR(50) NOT NULL,
    detail TEXT NULL,
    ip_address VARCHAR(45) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_security_logs_event_created (event, created_at),
    KEY idx_security_logs_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

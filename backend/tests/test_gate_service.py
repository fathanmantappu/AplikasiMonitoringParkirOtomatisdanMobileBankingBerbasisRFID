"""Uji logika gerbang (Backend B) TANPA MySQL.

Database diganti FakeDB di memori yang meniru rollback transaksi, sehingga
alur masuk/keluar, saldo kurang, duplikat, dan rollback SIMULATE_FAIL bisa diuji
di laptop mana pun. Uji terhadap MySQL sungguhan tetap wajib (lihat README).

Jalankan dari folder backend/:  pytest -v   (atau: python -m unittest -v)
"""

from __future__ import annotations

import copy
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import pymysql

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app, db  # noqa: E402
from app.config import Config  # noqa: E402
from app.services import card_service, gate_service, log_service  # noqa: E402

UID_A = "A1B2C3D4"   # saldo cukup
UID_B = "B2C3D4E5"   # saldo kosong
UID_C = "C3D4E5F6"   # diblokir
UID_X = "FFFFFFFF"   # tidak terdaftar
T0 = datetime(2026, 11, 30, 8, 0, 0)


def _norm(sql: str) -> str:
    return " ".join(sql.split()).lower()


class FakeCursor:
    def __init__(self, fake: "FakeDB") -> None:
        self.fake = fake
        self._row = None
        self.rowcount = 0

    def fetchone(self):
        return self._row

    def execute(self, sql, params=()):
        s = _norm(sql)
        f = self.fake
        self._row, self.rowcount = None, 0

        if s.startswith("select balance, status from cards where id"):
            c = f.card_by_id(params[0])
            self._row = {"balance": c["balance"], "status": c["status"]} if c else None
        elif s.startswith("select id from parking_sessions where card_id") and "'open'" in s:
            for x in f.sessions:
                if x["card_id"] == params[0] and x["status"] == "open":
                    self._row = {"id": x["id"]}
                    break
        elif s.startswith("select id, entry_time from parking_sessions"):
            op = [x for x in f.sessions if x["card_id"] == params[0] and x["status"] == "open"]
            op.sort(key=lambda x: x["entry_time"], reverse=True)
            self._row = {"id": op[0]["id"], "entry_time": op[0]["entry_time"]} if op else None
        elif s.startswith("select exit_time from parking_sessions"):
            cl = [x for x in f.sessions if x["card_id"] == params[0] and x["status"] == "closed"]
            cl.sort(key=lambda x: x["exit_time"], reverse=True)
            self._row = {"exit_time": cl[0]["exit_time"]} if cl else None
        elif s.startswith("insert into parking_sessions"):
            f._sid += 1
            f.sessions.append({"id": f._sid, "card_id": params[0], "entry_time": params[1],
                               "exit_time": None, "fee": None, "status": "open"})
            self.rowcount = 1
        elif s.startswith("update cards set balance"):
            f.card_by_id(params[1])["balance"] = params[0]
            self.rowcount = 1
        elif s.startswith("insert into transactions"):
            card_id, amount, before, after, ref_id, created = params
            if any(t["ref_id"] == ref_id for t in f.transactions):
                raise pymysql.err.IntegrityError(1062, "Duplicate entry (ref_id)")
            f._tid += 1
            f.transactions.append({"id": f._tid, "card_id": card_id, "type": "parking_fee",
                                   "amount": amount, "balance_before": before,
                                   "balance_after": after, "ref_id": ref_id, "created_at": created})
            self.rowcount = 1
        elif s.startswith("update parking_sessions set exit_time"):
            exit_time, fee, sid = params
            for x in f.sessions:
                if x["id"] == sid and x["status"] == "open":
                    x.update(exit_time=exit_time, fee=fee, status="closed")
                    self.rowcount = 1
        else:
            raise AssertionError(f"SQL tidak dikenal oleh FakeDB: {s}")


class FakeDB:
    def __init__(self) -> None:
        self.cards = [
            {"id": 1, "uid": UID_A, "owner_name": "A", "balance": 20000, "status": "active"},
            {"id": 2, "uid": UID_B, "owner_name": "B", "balance": 0, "status": "active"},
            {"id": 3, "uid": UID_C, "owner_name": "C", "balance": 10000, "status": "blocked"},
        ]
        self.sessions, self.transactions = [], []
        self._sid = self._tid = 0

    def card_by_id(self, card_id):
        return next((c for c in self.cards if c["id"] == card_id), None)

    def balance(self, uid):
        return next(c["balance"] for c in self.cards if c["uid"] == uid)

    # ---- pengganti app.db.fetch_one / app.db.transaction ----
    def fetch_one(self, sql, params=None, conn=None):
        assert "from cards where uid" in _norm(sql), f"fetch_one tak dikenal: {sql}"
        c = next((c for c in self.cards if c["uid"] == params[0]), None)
        return dict(c, created_at=None) if c else None

    @contextmanager
    def transaction(self, conn=None):
        snap = copy.deepcopy((self.cards, self.sessions, self.transactions, self._sid, self._tid))
        try:
            yield object(), FakeCursor(self)
        except Exception:
            self.cards, self.sessions, self.transactions, self._sid, self._tid = snap  # ROLLBACK
            raise


class GateServiceBase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeDB()
        self.events: list[tuple[str, str]] = []
        self.clock = T0
        card_service.clear_last_scan()
        patches = [
            mock.patch.object(db, "fetch_one", self.fake.fetch_one),
            mock.patch.object(db, "transaction", self.fake.transaction),
            mock.patch.object(
                log_service, "catat_log",
                lambda event, detail="", ip_address=None, conn=None: self.events.append((event, detail)),
            ),
            mock.patch.object(gate_service, "_sekarang", lambda: self.clock),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def event_names(self):
        return [e for e, _ in self.events]


class TestMasuk(GateServiceBase):
    def test_kartu_sah_masuk_allow_dan_sesi_dibuat(self):
        h = gate_service.proses_masuk(UID_A)
        self.assertEqual((h["status"], h["reason"]), ("allow", "OK"))
        self.assertEqual(len(self.fake.sessions), 1)
        self.assertEqual(self.fake.sessions[0]["status"], "open")

    def test_masuk_dua_kali_ditolak_sudah_masuk(self):
        gate_service.proses_masuk(UID_A)
        h = gate_service.proses_masuk(UID_A)
        self.assertEqual((h["status"], h["reason"]), ("deny", "SUDAH_MASUK"))
        self.assertEqual(len(self.fake.sessions), 1)

    def test_kartu_tidak_dikenal(self):
        h = gate_service.proses_masuk(UID_X)
        self.assertEqual((h["status"], h["reason"]), ("deny", "KARTU_TIDAK_DIKENAL"))
        self.assertIn("UNKNOWN_CARD", self.event_names())
        self.assertEqual(card_service.get_last_scan()["uid"], UID_X)
        self.assertEqual(self.fake.sessions, [])

    def test_kartu_diblokir(self):
        h = gate_service.proses_masuk(UID_C)
        self.assertEqual((h["status"], h["reason"]), ("deny", "KARTU_DIBLOKIR"))
        self.assertIn("BLOCKED_CARD", self.event_names())

    def test_saldo_minimal_masuk_bila_diaktifkan(self):
        with mock.patch.object(Config, "ENTRY_MIN_BALANCE", 2000):
            h = gate_service.proses_masuk(UID_B)
        self.assertEqual((h["status"], h["reason"]), ("deny", "SALDO_KURANG"))
        self.assertEqual(self.fake.sessions, [])


class TestKeluar(GateServiceBase):
    def masuk_lalu_keluar_setelah(self, uid, menit):
        gate_service.proses_masuk(uid)
        self.clock = T0 + timedelta(minutes=menit)
        return gate_service.proses_keluar(uid)

    def test_keluar_memotong_saldo_sekali_dan_menutup_sesi(self):
        h = self.masuk_lalu_keluar_setelah(UID_A, 130)  # 2 jam 10 menit -> 3 jam -> 4000
        self.assertEqual((h["status"], h["reason"], h["fee"], h["balance"]), ("allow", "OK", 4000, 16000))
        self.assertEqual(self.fake.balance(UID_A), 16000)
        self.assertEqual(len(self.fake.transactions), 1)
        t = self.fake.transactions[0]
        self.assertEqual((t["balance_before"], t["balance_after"], t["ref_id"]), (20000, 16000, "EXIT-1"))
        self.assertEqual(self.fake.sessions[0]["status"], "closed")

    def test_saldo_kurang_ditolak_tanpa_mengubah_apa_pun(self):
        h = self.masuk_lalu_keluar_setelah(UID_B, 30)
        self.assertEqual((h["status"], h["reason"], h["fee"]), ("deny", "SALDO_KURANG", 2000))
        self.assertEqual(self.fake.balance(UID_B), 0)
        self.assertEqual(self.fake.transactions, [])
        self.assertEqual(self.fake.sessions[0]["status"], "open")

    def test_keluar_diulang_cepat_tidak_memotong_dua_kali(self):
        self.masuk_lalu_keluar_setelah(UID_A, 30)
        self.clock += timedelta(seconds=3)
        h = gate_service.proses_keluar(UID_A)
        self.assertEqual((h["status"], h["reason"]), ("deny", "DUPLIKAT"))
        self.assertEqual(self.fake.balance(UID_A), 18000)
        self.assertEqual(len(self.fake.transactions), 1)
        self.assertIn("DUPLICATE_EXIT", self.event_names())

    def test_keluar_tanpa_masuk(self):
        h = gate_service.proses_keluar(UID_A)
        self.assertEqual((h["status"], h["reason"]), ("deny", "TIDAK_ADA_SESI"))
        self.assertIn("EXIT_WITHOUT_ENTRY", self.event_names())
        self.assertEqual(self.fake.balance(UID_A), 20000)

    def test_keluar_lewat_jendela_duplikat_menjadi_tidak_ada_sesi(self):
        self.masuk_lalu_keluar_setelah(UID_A, 30)
        self.clock += timedelta(seconds=60)
        h = gate_service.proses_keluar(UID_A)
        self.assertEqual(h["reason"], "TIDAK_ADA_SESI")

    def test_simulate_fail_rollback_saldo_dan_riwayat_konsisten(self):  # T10
        gate_service.proses_masuk(UID_A)
        self.clock = T0 + timedelta(minutes=30)
        with mock.patch.object(Config, "SIMULATE_FAIL", True):
            with self.assertRaises(RuntimeError):
                gate_service.proses_keluar(UID_A)
        self.assertEqual(self.fake.balance(UID_A), 20000)        # saldo kembali
        self.assertEqual(self.fake.transactions, [])             # tidak ada ledger setengah jadi
        self.assertEqual(self.fake.sessions[0]["status"], "open")  # sesi masih open

    def test_ref_id_bentrok_dibalas_duplikat(self):
        gate_service.proses_masuk(UID_A)
        self.fake.transactions.append({"id": 99, "card_id": 1, "ref_id": "EXIT-1"})
        self.clock = T0 + timedelta(minutes=30)
        h = gate_service.proses_keluar(UID_A)
        self.assertEqual((h["status"], h["reason"]), ("deny", "DUPLIKAT"))
        self.assertEqual(self.fake.balance(UID_A), 20000)  # rollback


class TestRouteGate(GateServiceBase):
    """Uji endpoint lewat Flask test client (memastikan blueprint terdaftar)."""

    def setUp(self):
        super().setUp()

        class TestConfig(Config):
            TESTING = True
            DEVICE_API_KEY = "kunci-uji"

        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.h = {"X-API-Key": "kunci-uji"}

    def scan(self, body, headers=None):
        return self.client.post("/api/gate/scan", json=body, headers=self.h if headers is None else headers)

    def test_endpoint_terdaftar_dan_allow(self):
        r = self.scan({"uid": UID_A, "gate": "entry"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"status": "allow", "reason": "OK", "balance": 20000, "fee": 0})

    def test_tanpa_api_key_401_dan_tercatat(self):
        r = self.scan({"uid": UID_A, "gate": "entry"}, headers={})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()["error"]["code"], "INVALID_API_KEY")
        self.assertIn("INVALID_API_KEY", self.event_names())

    def test_uid_tidak_valid_400(self):
        r = self.scan({"uid": "xyz", "gate": "entry"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"]["code"], "VALIDATION_ERROR")
        self.assertIn("INVALID_INPUT", self.event_names())

    def test_gate_tidak_valid_400(self):
        r = self.scan({"uid": UID_A, "gate": "samping"})
        self.assertEqual(r.status_code, 400)

    def test_uid_huruf_kecil_dinormalkan(self):
        r = self.scan({"uid": UID_A.lower(), "gate": "entry"})
        self.assertEqual(r.get_json()["status"], "allow")

    def test_error_tak_terduga_dibalas_deny_error_sistem(self):
        with mock.patch.object(gate_service, "proses_masuk", side_effect=RuntimeError("boom")):
            r = self.scan({"uid": UID_A, "gate": "entry"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"status": "deny", "reason": "ERROR_SISTEM", "balance": None, "fee": 0})


if __name__ == "__main__":
    unittest.main()
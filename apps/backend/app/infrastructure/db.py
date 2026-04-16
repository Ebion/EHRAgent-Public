"""SQLite DB utilities (example).

This module owns:
- creating a local SQLite DB file
- returning connections
- initializing tables
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path


def _default_db_path() -> Path:
    return Path(os.getenv("EHRAgent_DB_PATH", "./EHRAgent.db")).resolve()


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(_default_db_path()))
    conn.row_factory = sqlite3.Row
    return conn


def is_seeded() -> bool:
    """Return True if the DB already contains patient rows (skip re-ingest)."""
    try:
        conn = connect()
        count = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
        conn.close()
        return count > 0
    except Exception:
        return False


def init_db() -> None:
    """Create tables if they do not exist."""
    conn = connect()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS patients (
            patient_id TEXT PRIMARY KEY,
            name TEXT,
            dob TEXT,
            gender TEXT
        );

        CREATE TABLE IF NOT EXISTS labs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT,
            lab_name TEXT,
            value TEXT,
            unit TEXT,
            reference_range TEXT,
            sample_date TEXT
        );

        CREATE TABLE IF NOT EXISTS medications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT,
            generic_name TEXT,
            dosage TEXT,
            frequency TEXT,
            route TEXT,
            start_date TEXT,
            end_date TEXT
        );

        CREATE TABLE IF NOT EXISTS allergies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT,
            allergen_name TEXT,
            reaction_name TEXT,
            severity TEXT
        );

        CREATE TABLE IF NOT EXISTS diagnosis (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT,
            code_display TEXT,
            code_system TEXT,
            code_value TEXT,
            onset_date TEXT
        );

        CREATE TABLE IF NOT EXISTS procedures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT,
            code_display TEXT,
            performed_start TEXT,
            performed_end TEXT
        );

        CREATE TABLE IF NOT EXISTS encounters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            encounter_id TEXT,
            patient_id TEXT,
            class_display TEXT,
            type_display TEXT,
            reason TEXT,
            diagnosis TEXT,
            provider TEXT,
            location TEXT,
            period_start TEXT,
            period_end TEXT
        );

        CREATE TABLE IF NOT EXISTS visits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            visit_id TEXT,
            patient_id TEXT,
            encounter_id TEXT,
            class_display TEXT,
            type_display TEXT,
            outcome TEXT,
            provider TEXT,
            location TEXT,
            period_start TEXT,
            period_end TEXT
        );

        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            note_id TEXT,
            patient_id TEXT,
            document_name TEXT,
            entered_date TEXT,
            generated_text TEXT
        );

        CREATE TABLE IF NOT EXISTS note_sections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            note_id TEXT,
            section_key TEXT,
            section_text TEXT
        );

        CREATE TABLE IF NOT EXISTS vitals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT,
            visit_id TEXT,
            category TEXT,
            vital_name TEXT,
            value REAL,
            unit TEXT,
            recorded_at TEXT
        );
        """
    )

    conn.commit()
    conn.close()

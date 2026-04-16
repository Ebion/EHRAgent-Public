"""Ingest patient JSON files from the repo-level `data/` folder into SQLite.

No LLM is involved here. This is deterministic ingestion.
Ingest is skipped entirely if the DB already contains patient rows.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from app.infrastructure.db import connect, init_db, is_seeded

logger = logging.getLogger(__name__)


def _repo_data_dir() -> Path | None:
    """Find the repo-level data/ directory by walking up from this file."""
    current = Path(__file__).resolve().parent
    while current != current.parent:
        candidate = current / "data"
        if candidate.is_dir():
            return candidate
        current = current.parent
    return None


def ingest_all() -> None:
    init_db()

    if is_seeded():
        logger.info("DB already seeded — skipping ingest.")
        return

    data_dir = _repo_data_dir()
    if data_dir is None:
        logger.warning("data/ directory not found — skipping ingest.")
        return

    for path in (data_dir / "patient1.json", data_dir / "patient2.json"):
        if path.exists():
            ingest_file(path)
            logger.info("Ingested %s", path.name)
        else:
            logger.warning("Data file not found: %s", path)


def ingest_file(path: Path) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))

    sections: dict[str, object] = {}
    for item in payload:
        if isinstance(item, dict):
            sections.update(item)

    patient = sections.get("patient")
    if not isinstance(patient, dict):
        return

    patient_id = patient.get("patient_id")
    if not patient_id:
        return

    name = patient.get("name")
    if isinstance(name, dict):
        name = (
            f"{name.get('given', '').strip()} {name.get('family', '').strip()}".strip()
        )

    dob = patient.get("dob") or patient.get("birthDate")
    gender = patient.get("gender")

    conn = connect()
    cur = conn.cursor()

    cur.execute(
        """
        INSERT INTO patients (patient_id, name, dob, gender)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(patient_id) DO UPDATE SET
            name=excluded.name, dob=excluded.dob, gender=excluded.gender
        """,
        (patient_id, name, dob, gender),
    )

    # Labs
    for lab in _list(sections, "labs"):
        cur.execute(
            """
            INSERT INTO labs (patient_id, lab_name, value, unit, reference_range, sample_date)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                patient_id,
                lab.get("labName"),
                lab.get("value"),
                lab.get("uom"),
                lab.get("referenceRange"),
                lab.get("sampleCollectionDate"),
            ),
        )

    # Medications
    for med in _list(sections, "medications"):
        cur.execute(
            """
            INSERT INTO medications (
                patient_id, generic_name, dosage, frequency, route, start_date, end_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                patient_id,
                med.get("genericName"),
                med.get("dosage"),
                med.get("frequency"),
                med.get("route"),
                med.get("startDate"),
                med.get("endDate"),
            ),
        )

    # Allergies
    for a in _list(sections, "allergies"):
        reaction = a.get("reaction")
        reaction_name = (
            reaction.get("reactionname") if isinstance(reaction, dict) else None
        )
        severity = reaction.get("severity") if isinstance(reaction, dict) else None
        cur.execute(
            """
            INSERT INTO allergies (patient_id, allergen_name, reaction_name, severity)
            VALUES (?, ?, ?, ?)
            """,
            (patient_id, a.get("allergenname"), reaction_name, severity),
        )

    # Diagnosis
    for d in _list(sections, "diagnosis"):
        codes = d.get("code")
        if isinstance(codes, list) and codes:
            c0 = codes[0] if isinstance(codes[0], dict) else {}
            cur.execute(
                """
                INSERT INTO diagnosis (patient_id, code_display, code_system, code_value, onset_date)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    patient_id,
                    c0.get("display"),
                    c0.get("system"),
                    c0.get("code"),
                    d.get("onset_date"),
                ),
            )

    # Procedures
    for p in _list(sections, "procedures"):
        code_display = None
        codes = p.get("code")
        if isinstance(codes, list) and codes and isinstance(codes[0], dict):
            code_display = codes[0].get("display")
        performed = p.get("performedPeriod")
        start = end = None
        if isinstance(performed, dict):
            start = performed.get("start")
            end = performed.get("end")
        cur.execute(
            """
            INSERT INTO procedures (patient_id, code_display, performed_start, performed_end)
            VALUES (?, ?, ?, ?)
            """,
            (patient_id, code_display, start, end),
        )

    # Encounters
    for enc in _list(sections, "encounters"):
        enc_patient_id = enc.get("patientId") or patient_id
        class_display = enc.get("class", {}).get("display")
        type_display = _first_coding_display(enc.get("type"))
        reason = _first_coding_display(enc.get("reasonCode"))
        diagnosis = (
            ", ".join(
                d.get("display", "")
                for d in _ensure_list(enc.get("diagnosis"))
                if isinstance(d, dict)
            )
            or None
        )
        provider = None
        for part in _ensure_list(enc.get("participants")):
            if isinstance(part, dict):
                provider = part.get("individual", {}).get("display")
                break
        location = None
        for loc in _ensure_list(enc.get("location")):
            if isinstance(loc, dict):
                location = loc.get("display")
                break
        period = enc.get("period", {})
        cur.execute(
            """
            INSERT INTO encounters (
                encounter_id, patient_id, class_display, type_display,
                reason, diagnosis, provider, location, period_start, period_end
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                enc.get("_id"),
                enc_patient_id,
                class_display,
                type_display,
                reason,
                diagnosis,
                provider,
                location,
                period.get("start"),
                period.get("end"),
            ),
        )

    # Visits
    for v in _list(sections, "visits"):
        vis_patient_id = v.get("patient_id") or patient_id
        class_display = v.get("class", {}).get("display")
        type_display = _first_coding_display(v.get("type"))
        provider = v.get("participant", {}).get("individual", {}).get("display")
        location = (
            v.get("location", {}).get("display")
            if isinstance(v.get("location"), dict)
            else None
        )
        period_start = (
            v.get("location", {}).get("period", {}).get("start")
            if isinstance(v.get("location"), dict)
            else None
        )
        period_end = (
            v.get("location", {}).get("period", {}).get("end")
            if isinstance(v.get("location"), dict)
            else None
        )
        cur.execute(
            """
            INSERT INTO visits (
                visit_id, patient_id, encounter_id, class_display, type_display,
                outcome, provider, location, period_start, period_end
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                v.get("_id"),
                vis_patient_id,
                ", ".join(_ensure_list(v.get("encounterID"))),
                class_display,
                type_display,
                v.get("outcome"),
                provider,
                location,
                period_start,
                period_end,
            ),
        )

    # Vitals / observations (extracted from visits)
    for v in _list(sections, "visits"):
        vis_patient_id = v.get("patient_id") or patient_id
        visit_id = v.get("_id")
        period = v.get("location", {}) if isinstance(v.get("location"), dict) else {}
        recorded_at = period.get("period", {}).get("start")
        for obs in _ensure_list(v.get("observation")):
            if not isinstance(obs, dict):
                continue
            category = obs.get("category")
            vital_name = (
                _first_coding_display([obs.get("code", {})])
                if obs.get("code")
                else None
            )
            vq = obs.get("valueQuantity", {}) or {}
            value = vq.get("value")
            unit = vq.get("unit")
            cur.execute(
                """
                INSERT INTO vitals (patient_id, visit_id, category, vital_name, value, unit, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vis_patient_id,
                    visit_id,
                    category,
                    vital_name,
                    value,
                    unit,
                    recorded_at,
                ),
            )

    # Notes
    for note in _list(sections, "notes"):
        note_id = note.get("_id")
        cur.execute(
            """
            INSERT INTO notes (note_id, patient_id, document_name, entered_date, generated_text)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                note_id,
                patient_id,
                note.get("document_name"),
                note.get("entered_date"),
                note.get("generatedtext"),
            ),
        )
        for section in _ensure_list(note.get("sections")):
            if isinstance(section, dict):
                cur.execute(
                    """
                    INSERT INTO note_sections (note_id, section_key, section_text)
                    VALUES (?, ?, ?)
                    """,
                    (note_id, section.get("key"), section.get("text")),
                )

    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _list(sections: dict, key: str) -> list[dict]:
    items = sections.get(key)
    return [i for i in (items or []) if isinstance(i, dict)]


def _ensure_list(value: object) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _first_coding_display(field: object) -> str | None:
    for entry in _ensure_list(field):
        if isinstance(entry, dict):
            for coding in _ensure_list(entry.get("coding")):
                if isinstance(coding, dict) and coding.get("display"):
                    return coding["display"]
    return None

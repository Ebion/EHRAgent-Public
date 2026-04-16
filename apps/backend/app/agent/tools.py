"""EHR tools (example).

Key requirements:
- No text-to-SQL.
- Each tool executes a specific, hard-coded SQL query.
- Tools return a concise, LLM-friendly formatted string ("response wrapper").
"""

from __future__ import annotations

from datetime import date

from agents import function_tool

from app.infrastructure.db import connect
from app.agent.trace import record
from app.agent.constants import LAB_ALIASES, VITAL_ALIASES


def _calc_age(dob_iso: str | None) -> int | None:
    if not dob_iso:
        return None
    try:
        y, m, d = (int(x) for x in dob_iso.split("-")[:3])
        today = date.today()
        return today.year - y - ((today.month, today.day) < (m, d))
    except Exception:
        return None


def _lab_search_terms(lab_name: str) -> list[str]:
    """Return the lab name plus any known aliases for broader LIKE matching."""
    lower = lab_name.lower().strip()
    aliases = LAB_ALIASES.get(lower, [])
    return list({lower} | {a.lower() for a in aliases})


@function_tool
def get_patient_summary(patient_id: str) -> str:
    """Get demographics summary for a patient.

    Use this when the user asks who the patient is, age, DOB, gender, or demographics.
    """
    record("get_patient_summary", {"patient_id": patient_id})

    conn = connect()
    row = conn.execute(
        "SELECT patient_id, name, dob, gender FROM patients WHERE patient_id = ?",
        (patient_id,),
    ).fetchone()
    conn.close()

    if not row:
        return f"No patient found for patient_id={patient_id}."

    age = _calc_age(row["dob"])
    age_str = str(age) if age is not None else "unknown"
    return f"Patient {row['patient_id']}: {row['name']} / {age_str} / {row['gender']} (DOB: {row['dob']})"


@function_tool
def get_lab_results(patient_id: str, lab_name: str | None = None) -> str:
    """Retrieve lab results for a patient.

    Use this when the user asks about HbA1c, creatinine, liver function tests, labs in a year, etc.
    Accepts common abbreviations (HbA1c, CBC, LFT, eGFR) as well as full names.
    Omit lab_name to retrieve all labs for the patient.
    """
    record("get_lab_results", {"patient_id": patient_id, "lab_name": lab_name})

    conn = connect()
    if lab_name:
        terms = _lab_search_terms(lab_name)
        placeholders = " OR ".join("lower(lab_name) LIKE ?" for _ in terms)
        params = [patient_id] + [f"%{t}%" for t in terms]
        rows = conn.execute(
            f"""
            SELECT lab_name, value, unit, reference_range, sample_date
            FROM labs
            WHERE patient_id = ? AND ({placeholders})
            ORDER BY sample_date DESC
            """,
            params,
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT lab_name, value, unit, reference_range, sample_date
            FROM labs
            WHERE patient_id = ?
            ORDER BY sample_date DESC
            """,
            (patient_id,),
        ).fetchall()
    conn.close()

    if not rows:
        return f"No lab results found for patient_id={patient_id}" + (
            f" matching '{lab_name}'." if lab_name else "."
        )

    lines = ["Lab Results:"]
    for r in rows[:20]:
        unit = f" {r['unit']}" if r["unit"] and r["unit"] != "N/A" else ""
        ref = f" (ref: {r['reference_range']})" if r["reference_range"] else ""
        lines.append(f"- {r['lab_name']} ({r['sample_date']}): {r['value']}{unit}{ref}")
    return "\n".join(lines)


@function_tool
def get_medications(patient_id: str, active_only: bool = True) -> str:
    """Retrieve medication list for a patient.

    Use this when the user asks about what drugs the patient is taking (e.g., Metformin).
    """
    record("get_medications", {"patient_id": patient_id, "active_only": active_only})

    conn = connect()
    rows = conn.execute(
        """
        SELECT generic_name, dosage, frequency, route, start_date, end_date
        FROM medications
        WHERE patient_id = ?
        """,
        (patient_id,),
    ).fetchall()
    conn.close()

    if not rows:
        return f"No medications found for patient_id={patient_id}."

    def is_active(end_date: str | None) -> bool:
        if not end_date:
            return True
        return str(end_date).strip().lower() == "present"

    lines = ["Medications:"]
    for r in rows:
        active = is_active(r["end_date"])
        if active_only and not active:
            continue
        status = "Active" if active else f"Ended ({r['end_date']})"
        lines.append(
            f"- {r['generic_name']} {r['dosage']} ({r['frequency']}, {r['route']}): {status}"
        )
    return (
        "\n".join(lines)
        if len(lines) > 1
        else f"No active medications for patient_id={patient_id}."
    )


@function_tool
def get_allergies(patient_id: str) -> str:
    """Retrieve allergies for a patient.

    Use this when the user asks about allergies or severe/life-threatening allergies.
    """
    record("get_allergies", {"patient_id": patient_id})

    conn = connect()
    rows = conn.execute(
        """
        SELECT allergen_name, reaction_name, severity
        FROM allergies
        WHERE patient_id = ?
        """,
        (patient_id,),
    ).fetchall()
    conn.close()

    if not rows:
        return f"No allergies found for patient_id={patient_id}."

    lines = ["Allergies:"]
    for r in rows:
        lines.append(
            f"- {r['allergen_name']}: {r['reaction_name']} (Severity: {r['severity']})"
        )
    return "\n".join(lines)


@function_tool
def get_problem_list(patient_id: str) -> str:
    """Retrieve problem list / diagnoses for a patient."""
    record("get_problem_list", {"patient_id": patient_id})

    conn = connect()
    rows = conn.execute(
        """
        SELECT DISTINCT code_display, onset_date
        FROM diagnosis
        WHERE patient_id = ?
        ORDER BY onset_date DESC
        """,
        (patient_id,),
    ).fetchall()
    conn.close()

    if not rows:
        return f"No diagnoses found for patient_id={patient_id}."

    lines = ["Problem List:"]
    for r in rows[:30]:
        lines.append(f"- {r['code_display']} (onset: {r['onset_date']})")
    return "\n".join(lines)


@function_tool
def get_procedures(patient_id: str) -> str:
    """Retrieve procedures for a patient."""
    record("get_procedures", {"patient_id": patient_id})

    conn = connect()
    rows = conn.execute(
        """
        SELECT DISTINCT code_display, performed_start, performed_end
        FROM procedures
        WHERE patient_id = ?
        ORDER BY performed_start DESC
        """,
        (patient_id,),
    ).fetchall()
    conn.close()

    if not rows:
        return f"No procedures found for patient_id={patient_id}."

    lines = ["Procedures:"]
    for r in rows[:30]:
        lines.append(f"- {r['code_display']} ({r['performed_start']})")
    return "\n".join(lines)


@function_tool
def get_encounters(patient_id: str) -> str:
    """Retrieve encounter and visit history for a patient.

    Use this when the user asks about hospital visits, ED visits, admissions,
    appointments, or who the treating physician was.
    """
    record("get_encounters", {"patient_id": patient_id})

    conn = connect()
    rows = conn.execute(
        """
        SELECT class_display, type_display, reason, diagnosis, provider, location,
               period_start, period_end
        FROM encounters
        WHERE patient_id = ?
        ORDER BY period_start DESC
        """,
        (patient_id,),
    ).fetchall()
    conn.close()

    if not rows:
        return f"No encounters found for patient_id={patient_id}."

    lines = ["Encounters:"]
    for r in rows[:20]:
        parts = [f"- [{r['class_display']}] {r['type_display']}"]
        if r["period_start"]:
            parts.append(f"  Date: {r['period_start'][:10]}")
        if r["provider"]:
            parts.append(f"  Provider: {r['provider']}")
        if r["reason"]:
            parts.append(f"  Reason: {r['reason']}")
        if r["diagnosis"]:
            parts.append(f"  Diagnosis: {r['diagnosis']}")
        if r["location"]:
            parts.append(f"  Location: {r['location']}")
        lines.append("\n".join(parts))
    return "\n".join(lines)


@function_tool
def get_clinical_notes(patient_id: str, keyword: str | None = None) -> str:
    """Retrieve clinical notes for a patient, optionally filtered by keyword.

    Use this when the user asks about clinical notes, discharge summaries,
    physician notes, chief complaints, or care plans.
    """
    record("get_clinical_notes", {"patient_id": patient_id, "keyword": keyword})

    conn = connect()
    if keyword:
        # Normalise hyphens↔spaces so "x-ray" matches "x ray" and vice versa.
        kw_base = keyword.lower().strip()
        kw_hyph = kw_base.replace(" ", "-")  # "x ray"  → "x-ray"
        kw_space = kw_base.replace("-", " ")  # "x-ray"  → "x ray"
        patterns = list({f"%{v}%" for v in (kw_base, kw_hyph, kw_space)})
        # SQLite doesn't allow column aliases in WHERE; inline the replace() per column.
        rows = conn.execute(
            f"""
            SELECT n.note_id, n.document_name, n.entered_date, n.generated_text
            FROM notes n
            WHERE n.patient_id = ?
              AND (
                {" OR ".join("replace(lower(n.generated_text),'-',' ') LIKE ?" for _ in patterns)}
                OR {" OR ".join("replace(lower(n.document_name),'-',' ') LIKE ?" for _ in patterns)}
                OR EXISTS (
                    SELECT 1 FROM note_sections ns
                    WHERE ns.note_id = n.note_id
                      AND ({" OR ".join("replace(lower(ns.section_text),'-',' ') LIKE ?" for _ in patterns)})
                )
              )
            ORDER BY n.entered_date DESC
            """,
            [patient_id] + patterns + patterns + patterns,
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT note_id, document_name, entered_date, generated_text
            FROM notes
            WHERE patient_id = ?
            ORDER BY entered_date DESC
            """,
            (patient_id,),
        ).fetchall()
    conn.close()

    if not rows:
        return f"No clinical notes found for patient_id={patient_id}" + (
            f" matching '{keyword}'." if keyword else "."
        )

    lines = ["Clinical Notes:"]
    for r in rows[:10]:
        lines.append(
            f"- {r['document_name']} ({r['entered_date'][:10] if r['entered_date'] else 'unknown date'})"
        )
        if r["generated_text"]:
            lines.append(f"  {r['generated_text'][:300]}")
    return "\n".join(lines)


def _vital_search_terms(vital_name: str) -> list[str]:
    lower = vital_name.lower().strip()
    aliases = VITAL_ALIASES.get(lower, [])
    return list({lower} | {a.lower() for a in aliases})


@function_tool
def get_vitals(patient_id: str, vital_name: str | None = None) -> str:
    """Retrieve vital signs for a patient (BP, heart rate, weight, temperature, O2 sat, etc.).

    Use this when the user asks about blood pressure trends, whether a patient is
    haemodynamically stable, weight changes (critical for heart failure), or any
    observation recorded during a visit.
    Accepts common abbreviations: BP, HR, Temp, O2 Sat, SpO2, RR.
    Omit vital_name to retrieve all recorded vitals.
    """
    record("get_vitals", {"patient_id": patient_id, "vital_name": vital_name})

    conn = connect()
    if vital_name:
        terms = _vital_search_terms(vital_name)
        placeholders = " OR ".join("lower(vital_name) LIKE ?" for _ in terms)
        params = [patient_id] + [f"%{t}%" for t in terms]
        rows = conn.execute(
            f"""
            SELECT vital_name, value, unit, category, recorded_at
            FROM vitals
            WHERE patient_id = ? AND ({placeholders})
            ORDER BY recorded_at DESC
            """,
            params,
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT vital_name, value, unit, category, recorded_at
            FROM vitals
            WHERE patient_id = ?
            ORDER BY recorded_at DESC
            """,
            (patient_id,),
        ).fetchall()
    conn.close()

    if not rows:
        return f"No vitals found for patient_id={patient_id}" + (
            f" matching '{vital_name}'." if vital_name else "."
        )

    lines = ["Vitals:"]
    for r in rows[:20]:
        unit = f" {r['unit']}" if r["unit"] else ""
        date = r["recorded_at"][:10] if r["recorded_at"] else "unknown"
        lines.append(f"- {r['vital_name']} ({date}): {r['value']}{unit}")
    return "\n".join(lines)


@function_tool
def resolve_patient_id(name: str) -> str:
    """Look up a patient_id from a patient's name.

    Use this BEFORE calling any other tool when the user refers to a patient by
    name (e.g. "John Doe") and no ACTIVE PATIENT patient_id has been provided,
    or when you are unsure which patient_id corresponds to the name in the query.
    Returns the patient_id to use in subsequent tool calls.
    """
    record("resolve_patient_id", {"name": name})

    conn = connect()
    # Match on each word in the query independently so "John Doe" finds "John A. Doe".
    words = [w.strip(".,") for w in name.lower().split() if w.strip(".,")]
    where_clause = " AND ".join("lower(name) LIKE ?" for _ in words)
    params = [f"%{w}%" for w in words]
    rows = conn.execute(
        f"SELECT patient_id, name FROM patients WHERE {where_clause} ORDER BY patient_id",
        params,
    ).fetchall()
    conn.close()

    if not rows:
        return f"No patient found matching name '{name}'."
    if len(rows) == 1:
        r = rows[0]
        return f"Found: patient_id={r['patient_id']}  name={r['name']}"
    lines = [f"Multiple matches for '{name}':"]
    for r in rows:
        lines.append(f"- {r['patient_id']}: {r['name']}")
    return "\n".join(lines)


@function_tool
def search_guidelines(query: str) -> str:
    """Search clinical guidelines using semantic search over indexed PDF documents.

    Use this for questions about treatment recommendations, diagnostic criteria,
    drug classes, ESC/ACC guidelines, evidence levels, device therapy, or any
    evidence-based clinical protocols (e.g. HFrEF, HFpEF, LVEF thresholds,
    first-line therapy, ICD indications, diuretics, monitoring requirements).
    """
    from app.rag.pipeline import retrieve_and_format

    record("search_guidelines", {"query": query})
    return retrieve_and_format(query)

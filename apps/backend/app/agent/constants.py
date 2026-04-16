"""Lookup tables shared across agent tools."""

from __future__ import annotations

# Maps a user-supplied term (or abbreviation) to a list of equivalent stored names.
# Used to broaden LIKE searches without text-to-SQL.

LAB_ALIASES: dict[str, list[str]] = {
    "hba1c": ["hemoglobin a1c", "haemoglobin a1c", "glycated hemoglobin", "a1c"],
    "hemoglobin a1c": ["hba1c", "a1c", "glycated hemoglobin"],
    "a1c": ["hba1c", "hemoglobin a1c", "glycated hemoglobin"],
    "cbc": ["complete blood count", "full blood count", "fbc"],
    "complete blood count": ["cbc", "fbc"],
    "fbc": ["complete blood count", "cbc"],
    "lft": ["liver function test", "liver function tests", "liver panel"],
    "liver function test": ["lft", "liver panel"],
    "liver function tests": ["lft", "liver panel"],
    "egfr": ["egfr", "gfr", "estimated gfr", "estimated glomerular filtration rate"],
    "gfr": ["egfr", "estimated gfr"],
    "creatinine": ["creat", "serum creatinine"],
    "creat": ["creatinine", "serum creatinine"],
    "wbc": ["white blood cells", "white blood cell count", "leukocytes"],
    "white blood cells": ["wbc", "white blood cell count"],
    "hgb": ["hemoglobin", "haemoglobin", "hemoglobin mass volume"],
    "hemoglobin": ["hgb", "hb", "haemoglobin"],
    "albumin": ["serum albumin"],
    "bilirubin": ["total bilirubin", "serum bilirubin"],
    "ast": ["aspartate aminotransferase", "sgot"],
    "alt": ["alanine aminotransferase", "sgpt"],
}

VITAL_ALIASES: dict[str, list[str]] = {
    "bp": ["blood pressure", "systolic blood pressure", "diastolic blood pressure"],
    "blood pressure": [
        "bp",
        "systolic blood pressure",
        "diastolic blood pressure",
        "systolic",
        "diastolic",
    ],
    "systolic": ["systolic blood pressure", "bp"],
    "diastolic": ["diastolic blood pressure", "bp"],
    "hr": ["heart rate", "pulse"],
    "heart rate": ["hr", "pulse"],
    "pulse": ["heart rate", "hr"],
    "weight": ["body weight", "wt", "mass"],
    "wt": ["weight", "body weight"],
    "temp": ["temperature", "body temperature"],
    "temperature": ["temp", "body temperature"],
    "o2 sat": ["oxygen saturation", "spo2", "o2sat", "pulse oximetry"],
    "o2sat": ["oxygen saturation", "spo2", "o2 sat"],
    "spo2": ["oxygen saturation", "o2 sat", "o2sat", "pulse oximetry"],
    "oxygen saturation": ["spo2", "o2 sat", "pulse oximetry"],
    "rr": ["respiratory rate", "resp rate", "respirations"],
    "respiratory rate": ["rr", "resp rate"],
    "lvef": ["ejection fraction", "left ventricular ejection fraction", "ef"],
    "ef": ["ejection fraction", "lvef", "left ventricular ejection fraction"],
    "ejection fraction": ["lvef", "ef", "left ventricular ejection fraction"],
}

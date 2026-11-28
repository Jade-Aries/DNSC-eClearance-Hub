from __future__ import annotations

from enum import Enum


class StudentStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    GRADUATED = "GRADUATED"
    LOA = "LOA"
    DROPPED = "DROPPED"


class ClearanceStatus(str, Enum):
    PENDING = "PENDING"
    CLEARED = "CLEARED"
    HOLD = "HOLD"


PROGRAM_ALIASES: dict[str, str] = {
    "BSIT": "BSIT",
    "BACHELOR OF SCIENCE IN INFORMATION TECHNOLOGY": "BSIT",
    "BSIS": "BSIS",
    "BACHELOR OF SCIENCE IN INFORMATION SYSTEMS": "BSIS",
    "BSCS": "BSCS",
    "BACHELOR OF SCIENCE IN COMPUTER SCIENCE": "BSCS",
    "BSCRIM": "BSCRIM",
    "BACHELOR OF SCIENCE IN CRIMINOLOGY": "BSCRIM",
    "BSED-MATH": "BSED-MATH",
    "BACHELOR OF SECONDARY EDUCATION MAJOR IN MATHEMATICS": "BSED-MATH",
    "BSED": "BSED",
    "BACHELOR OF SECONDARY EDUCATION": "BSED",
    "BEED": "BEED",
    "BACHELOR OF ELEMENTARY EDUCATION": "BEED",
    "BTLED": "BTLED",
    "BACHELOR OF TECHNOLOGY AND LIVELIHOOD EDUCATION": "BTLED",
    "BPA": "BPA",
    "BACHELOR OF PUBLIC ADMINISTRATION": "BPA",
    "BSBA": "BSBA",
    "BACHELOR OF SCIENCE IN BUSINESS ADMINISTRATION": "BSBA",
    "BSENTREP": "BSENTREP",
    "BACHELOR OF SCIENCE IN ENTREPRENEURSHIP": "BSENTREP",
    "BSFAS": "BSFAS",
    "BACHELOR OF SCIENCE IN FISHERIES AND AQUATIC SCIENCES": "BSFAS",
    "BSMB": "BSMB",
    "BACHELOR OF SCIENCE IN MARINE BIOLOGY": "BSMB",
    "BSFT": "BSFT",
    "BACHELOR OF SCIENCE IN FOOD TECHNOLOGY": "BSFT",
    "BSSW": "BSSW",
    "BACHELOR OF SCIENCE IN SOCIAL WORK": "BSSW",
    "BSDC": "BSDC",
    "BACHELOR OF SCIENCE IN DEVELOPMENT COMMUNICATION": "BSDC",
    "BSM": "BSM",
    "BACHELOR OF SCIENCE IN MIDWIFERY": "BSM",
}


def normalize_student_id(raw: str) -> str:
    cleaned = (raw or "").strip().upper()
    if not cleaned:
        raise ValueError("student_id is required")
    return cleaned


def normalize_student_status(raw: str | None) -> str:
    cleaned = (raw or "ACTIVE").strip().upper().replace(" ", "_")
    if cleaned == "ENROLLED":
        return StudentStatus.ACTIVE.value
    try:
        return StudentStatus(cleaned).value
    except ValueError as exc:
        raise ValueError(f"Invalid student_status: {raw!r}") from exc


def normalize_clearance_status(raw: str | None) -> str:
    cleaned = (raw or "PENDING").strip().upper().replace(" ", "_")
    try:
        return ClearanceStatus(cleaned).value
    except ValueError as exc:
        raise ValueError(f"Invalid clearance status: {raw!r}") from exc


def normalize_program(raw: str | None) -> str:
    cleaned = " ".join((raw or "").strip().split())
    if not cleaned:
        return "UNSPECIFIED"
    upper = cleaned.upper()
    if upper in PROGRAM_ALIASES:
        return PROGRAM_ALIASES[upper]
    return upper

"""Generate synthetic resume fixtures for testing.

Run once to create or regenerate the binary fixtures:
    python tests/fixtures/make_sample_resume.py

Both fixtures contain only fabricated data and are safe to commit.

resume A (synthetic_candidate.pdf):
    Alex Johnson — standard section order, two experiences, two projects,
    three open-source contributions, two achievements, one education.

resume B (resume_b.pdf):
    Sam Rivera — education-first section order, uses WORK EXPERIENCE and
    TECHNICAL SKILLS headings to verify alias resolution, no open-source
    section.
"""

from __future__ import annotations

import io
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

# ---------------------------------------------------------------------------
# Resume A — Alex Johnson
# ---------------------------------------------------------------------------

RESUME_TEXT_A = (
    "Alex Johnson\n"
    "alex@example.com | +1 555 100 2000\n"
    "\n"
    "PROFESSIONAL SUMMARY\n"
    "Software engineering student building ML tooling and embedded firmware.\n"
    "\n"
    "CORE COMPETENCIES\n"
    "Languages: Python, C++, JavaScript, TypeScript, SQL, C, HTML/CSS\n"
    "Frameworks: FastAPI, Flask, React, Vite, REST APIs, WebSocket\n"
    "Tools: Git, Linux, Docker, pandas, NumPy, scikit-learn\n"
    "Platforms: PostgreSQL, Airflow, Redis\n"
    "\n"
    "PROFESSIONAL EXPERIENCE\n"
    "Nexaflow Systems | Backend Engineering Intern | Remote\n"
    "May 2025 - Aug 2025\n"
    "• Stack: Python, FastAPI, PostgreSQL, Docker\n"
    "• Developed REST APIs for real-time telemetry ingestion.\n"
    "• Reduced p99 latency by 30% through query optimisation.\n"
    "OpenCircuit Labs | Software Intern | On-site\n"
    "Jun 2024 - Aug 2024\n"
    "• Stack: C++, Arduino, FreeRTOS, CMake\n"
    "• Wrote firmware drivers for SPI and I2C sensor buses.\n"
    "• Reduced idle power consumption by 20%.\n"
    "\n"
    "PROJECTS\n"
    "traceroute-vis | Python, FastAPI, React, Docker\n"
    "• Network path visualisation dashboard with live WebSocket updates.\n"
    "• Streams traceroute output to a React frontend in real time.\n"
    "embedd-kit: | C, FreeRTOS, ESP32-S3, CMake\n"
    "• Lightweight embedded sensor firmware library for ESP32-S3.\n"
    "• Provides a HAL for I2C, SPI and UART peripherals.\n"
    "\n"
    "OPEN SOURCE CONTRIBUTIONS\n"
    "fictorg/datastream | Python data pipeline library\n"
    "• Added progress-bar support to batch CSV import, PR #17, merged.\n"
    "• Fixed memory leak in streaming reader, PR #12, merged.\n"
    "sampleuser/vizlib | JavaScript charting library\n"
    "• Added polar projection support for 2D diagrams, PR #5.\n"
    "\n"
    "ACHIEVEMENTS\n"
    "FooBar Foundation Scholar 2025 - Selected from 400 applicants in a competitive process.\n"
    "NovaStar Hackathon Winner 2024 - First place out of 120 participating teams.\n"
    "\n"
    "EDUCATION\n"
    "Springfield Technical University | BSc Computer Science\n"
    "Springfield, XY | Sep 2022 - May 2026 (Expected)\n"
)

ANNOTATIONS_A = [
    (50, 755, 250, 768, "https://github.com/alex-dev"),
    (50, 742, 250, 755, "https://www.linkedin.com/in/alex-johnson-dev"),
    (50, 729, 250, 742, "https://github.com/alex-dev/traceroute-vis"),
    (50, 716, 250, 729, "https://github.com/alex-dev/embedd-kit"),
    (50, 703, 250, 716, "https://github.com/fictorg/datastream/pull/17"),
    (50, 690, 250, 703, "https://github.com/fictorg/datastream/pull/12"),
    (50, 677, 250, 690, "https://github.com/sampleuser/vizlib/pull/5"),
]

# ---------------------------------------------------------------------------
# Resume B — Sam Rivera (education first; different section heading aliases)
# ---------------------------------------------------------------------------

RESUME_TEXT_B = (
    "Sam Rivera\n"
    "sam@example.org | +1 555 200 3001\n"
    "\n"
    "EDUCATION\n"
    "Millfield College of Engineering | BE Electrical Engineering\n"
    "Toronto, ON | Sep 2021 - Apr 2025\n"
    "\n"
    "WORK EXPERIENCE\n"
    "DataBridge Analytics | Data Engineering Co-op | Toronto, ON\n"
    "Jan 2024 - Apr 2024\n"
    "• Stack: Python, pandas, PostgreSQL, Airflow\n"
    "• Built ETL pipelines processing 10M records daily.\n"
    "• Reduced pipeline runtime by 35% through parallelisation.\n"
    "Finterra Tech | Backend Developer | Remote\n"
    "May 2023 - Dec 2023\n"
    "• Stack: Python, Flask, PostgreSQL, Docker\n"
    "• Developed REST APIs for financial data aggregation.\n"
    "• Wrote unit and integration tests achieving 90% coverage.\n"
    "\n"
    "TECHNICAL SKILLS\n"
    "Languages: Python, SQL, R, MATLAB, JavaScript, HTML/CSS\n"
    "Frameworks: Flask, FastAPI, pandas, scikit-learn, NumPy, SQLAlchemy\n"
    "Tools: Git, Docker, Airflow, Tableau, dbt, PostgreSQL\n"
    "Cloud: AWS S3, Google BigQuery, Snowflake\n"
    "\n"
    "PROJECTS\n"
    "ml-audit | Python, scikit-learn, pandas\n"
    "• Automated model bias detection tool.\n"
    "• Reports disparate impact metrics across demographic groups.\n"
    "pipeline-viz | Python, React, FastAPI\n"
    "• Visualises data pipeline DAGs with execution metrics.\n"
    "micro-etl | Python, pandas, PostgreSQL\n"
    "• Lightweight ETL micro-framework for small-team data projects.\n"
    "\n"
    "ACHIEVEMENTS\n"
    "Brightside Fellowship 2024 - Competitive grant awarded to 20 engineering students.\n"
    "RegEx Hackathon Winner 2023 - First place team among 85 participants.\n"
    "Dean's List 2022 - Recognised for academic excellence.\n"
)

ANNOTATIONS_B = [
    (50, 755, 250, 768, "https://github.com/sam-rv"),
    (50, 742, 250, 755, "https://www.linkedin.com/in/sam-rivera-eng"),
    (50, 729, 250, 742, "https://github.com/sam-rv/ml-audit"),
    (50, 716, 250, 729, "https://github.com/sam-rv/pipeline-viz"),
    (50, 703, 250, 716, "https://github.com/sam-rv/micro-etl"),
]


# ---------------------------------------------------------------------------
# PDF builder helpers
# ---------------------------------------------------------------------------


def _build_content(text: str) -> bytes:
    """Return a PDF content stream that places each line of text top-to-bottom."""
    lines = text.split("\n")
    parts = [b"BT\n/F1 9 Tf\n50 760 Td\n12 TL\n"]
    for line in lines:
        encoded = bytearray()
        for ch in line:
            byte_val = ch.encode("cp1252", errors="replace")[0]
            if byte_val in (40, 41, 92):  # ( ) \  — must be escaped in PDF strings
                encoded.extend(b"\\" + bytes([byte_val]))
            else:
                encoded.append(byte_val)
        parts.append(b"T*\n(" + bytes(encoded) + b") Tj\n")
    parts.append(b"ET\n")
    return b"".join(parts)


def _uri_annot(writer: PdfWriter, x0: float, y0: float, x1: float, y1: float, uri: str) -> object:
    return writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Link"),
                NameObject("/Rect"): ArrayObject(
                    [NumberObject(x0), NumberObject(y0), NumberObject(x1), NumberObject(y1)]
                ),
                NameObject("/A"): DictionaryObject(
                    {
                        NameObject("/Type"): NameObject("/Action"),
                        NameObject("/S"): NameObject("/URI"),
                        NameObject("/URI"): TextStringObject(uri),
                    }
                ),
                NameObject("/Border"): ArrayObject(
                    [NumberObject(0), NumberObject(0), NumberObject(0)]
                ),
            }
        )
    )


def _build_pdf(text: str, annotations: list[tuple[float, float, float, float, str]]) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)

    # Map byte 0x95 (149) to /bullet (U+2022) via /Differences so pypdf extracts '•' correctly.
    encoding = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Encoding"),
                NameObject("/BaseEncoding"): NameObject("/WinAnsiEncoding"),
                NameObject("/Differences"): ArrayObject([NumberObject(149), NameObject("/bullet")]),
            }
        )
    )
    font_obj = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): encoding,
            }
        )
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_obj})}
    )

    stream = DecodedStreamObject()
    stream.set_data(_build_content(text))
    page.replace_contents(stream)

    page[NameObject("/Annots")] = ArrayObject(
        [_uri_annot(writer, *coords) for coords in annotations]
    )

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def generate_resume_a(output_path: Path) -> None:
    output_path.write_bytes(_build_pdf(RESUME_TEXT_A, ANNOTATIONS_A))


def generate_resume_b(output_path: Path) -> None:
    output_path.write_bytes(_build_pdf(RESUME_TEXT_B, ANNOTATIONS_B))


def main() -> None:
    fixtures = Path(__file__).parent

    out_a = fixtures / "synthetic_candidate.pdf"
    generate_resume_a(out_a)
    print(f"Written {out_a} ({out_a.stat().st_size} bytes)")

    out_b = fixtures / "resume_b.pdf"
    generate_resume_b(out_b)
    print(f"Written {out_b} ({out_b.stat().st_size} bytes)")


if __name__ == "__main__":
    main()

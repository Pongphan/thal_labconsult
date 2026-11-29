"""Read UTF-8 laboratory CSV records before assigning values to clinical fields."""
from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Iterable, Iterator
from io import BytesIO, TextIOWrapper


def csv_records(data: bytes, required: Iterable[str] = ()) -> Iterator[tuple[int, dict[str, str]]]:
    """Yield physical line numbers and original values with case-normalized headers."""
    with TextIOWrapper(BytesIO(data), encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            header = next((fields for fields in reader if fields), [])
            if not header:
                raise ValueError("ไม่พบหัวตาราง CSV")
            names = [name.strip().lower() for name in header]
            duplicates = [name for name, count in Counter(names).items() if count > 1]
            if duplicates:
                raise ValueError("หัวคอลัมน์ซ้ำในไฟล์ CSV · " + ", ".join(duplicates))
            if "" in names:
                raise ValueError("มีหัวคอลัมน์ว่างในไฟล์ CSV กรุณาตรวจสอบแถวหัวตาราง")
            missing = set(required).difference(names)
            if missing:
                raise ValueError("ต้องมีคอลัมน์ " + ", ".join(sorted(missing)))
            for fields in reader:
                if not fields:
                    continue
                if len(fields) != len(names):
                    raise ValueError(f"แถว {reader.line_num} · มี {len(fields)} ช่อง แต่หัวตารางกำหนด {len(names)} ช่อง")
                yield reader.line_num, dict(zip(names, fields))
        except UnicodeDecodeError as exc:
            raise ValueError("กรุณาใช้ไฟล์ CSV ที่เข้ารหัส UTF-8") from exc
        except csv.Error as exc:
            raise ValueError(f"รูปแบบ CSV ไม่ถูกต้องใกล้แถว {reader.line_num}") from exc

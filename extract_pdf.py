"""
PDF 목차 추출 스크립트
각 교재(서브노트, 인천, 한일) PDF에서 텍스트를 추출해 toc_data.xlsx로 저장.

- 텍스트 PDF (한일):  pdfplumber 직접 추출
- 이미지 PDF (서브노트, 인천): EasyOCR → 좌표 기반 열 파싱

실행: python extract_pdf.py
결과: data/toc_data.xlsx
"""

import os, re, sys
import numpy as np
import pdfplumber
import fitz
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR  = os.path.join(BASE_DIR, "data")

BOOKS = {
    "서브노트": os.path.join(BASE_DIR, "서브노트 목차.pdf"),
    "인천":    os.path.join(BASE_DIR, "인천 목차.pdf"),
    "한일":    os.path.join(BASE_DIR, "한일 목차.pdf"),
}

# ── OCR ──────────────────────────────────────────────────────────────────────

_reader = None

def get_reader():
    global _reader
    if _reader is None:
        print("  EasyOCR 로딩 중...")
        import easyocr
        _reader = easyocr.Reader(["ko", "en"], gpu=False, verbose=False)
    return _reader


def ocr_page(page_fitz) -> list[dict]:
    """페이지를 OCR하여 {x, y, text, conf} 리스트 반환 (y,x 정렬)."""
    mat = fitz.Matrix(2.0, 2.0)
    pix = page_fitz.get_pixmap(matrix=mat)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 4:
        img = img[:, :, :3]
    results = get_reader().readtext(img, detail=1, paragraph=False)
    items = []
    for r in results:
        if r[2] < 0.3:
            continue
        bbox = r[0]
        items.append({"x": int(bbox[0][0]), "y": int(bbox[0][1]),
                      "text": r[1].strip(), "conf": round(r[2], 2)})
    return sorted(items, key=lambda d: (d["y"], d["x"]))


# ── 노이즈 필터 ───────────────────────────────────────────────────────────────

NOISE_PAT = re.compile(
    r"^(\d{1,4}\s*page|"         # "12 page"
    r"\d{1,3}점|"                  # "10점", "25점"
    r"\d{3}회|"                    # "127회"
    r"\d+교시\s*\d*번?|"           # "1교시 9번"
    r"\d교시?\d*번?|"
    r"[A-Za-z]{1,10}|"            # "page", "CONIENIS"
    r"\d{1,2}$)$",                # standalone small number
    re.I
)

def is_noise_text(text: str) -> bool:
    return bool(NOISE_PAT.fullmatch(text.strip()))


def is_section_header(text: str) -> bool:
    """'01 산업안전보건법' 형태 섹션 헤더."""
    return bool(re.match(r"^\d{2}\s+[가-힣]", text))


def is_valid_title(title: str) -> bool:
    title = str(title).strip()
    if not title:
        return False
    if re.fullmatch(r"\d+|\d+\s*번", title):
        return False
    return bool(re.search(r"[가-힣A-Za-z]", title))


# ── 서브노트 페이지 파서 (좌표 기반 4열 테이블) ───────────────────────────────

def group_rows(items: list[dict], tol: int = 22) -> list[list[dict]]:
    """y좌표 기준으로 같은 행을 묶는다."""
    if not items:
        return []
    rows, current = [], [items[0]]
    for item in items[1:]:
        if abs(item["y"] - current[-1]["y"]) <= tol:
            current.append(item)
        else:
            rows.append(current)
            current = [item]
    rows.append(current)
    return rows


def parse_subnote_page(
    items: list[dict],
    current_section: str,
    current_seq: int = 0,
) -> tuple[list[dict], str, int]:
    """서브노트 한 페이지의 OCR 결과를 구조화된 레코드로 변환."""
    records = []
    if not items:
        return records, current_section, current_seq

    max_x = max(d["x"] for d in items)
    max_y = max(d["y"] for d in items)
    row_tol = max(14, int(max_y * 0.012))
    rows = group_rows(items, tol=row_tol)
    for row in rows:
        texts = " ".join(d["text"] for d in sorted(row, key=lambda d: d["x"]))
        if is_section_header(texts):
            current_section = texts

    score_items = sorted(
        [
            d for d in items
            if re.fullmatch(r"\d+\s*점", d["text"])
            and 0.12 <= (d["x"] / max_x) <= 0.30
        ],
        key=lambda d: (d["y"], d["x"]),
    )

    if not score_items:
        return records, current_section, current_seq

    y_values = [d["y"] for d in score_items]

    for idx, score in enumerate(score_items):
        prev_y = y_values[idx - 1] if idx > 0 else score["y"] - 80
        next_y = y_values[idx + 1] if idx + 1 < len(y_values) else score["y"] + 80
        upper = (prev_y + score["y"]) / 2
        lower = (score["y"] + next_y) / 2

        row_items = [
            d for d in items
            if upper <= d["y"] < lower
        ]

        num_candidates = [
            d for d in row_items
            if d["x"] < score["x"] - 10 and re.fullmatch(r"\d{1,4}", d["text"])
        ]
        if num_candidates:
            num_text = min(num_candidates, key=lambda d: abs(d["y"] - score["y"]))["text"]
            current_seq = int(num_text)
        else:
            current_seq += 1

        title_parts = [
            d["text"] for d in sorted(row_items, key=lambda d: (d["y"], d["x"]))
            if d["x"] >= score["x"] + max(35, max_x * 0.035)
            and d["x"] < max_x * 0.82
            and not re.fullmatch(r"\d+\s*점", d["text"])
            and not is_noise_text(d["text"])
            and not re.match(r"^\d{3}회", d["text"])
            and not re.match(r"^\d+교시", d["text"])
        ]
        title = " ".join(title_parts).strip()
        if not is_valid_title(title):
            continue

        records.append({
            "교재":   "서브노트",
            "파트":   "",
            "챕터":   current_section,
            "문제번호": current_seq,
            "제목":   title,
            "내용":   title,
        })

    return records, current_section, current_seq


# ── 한일 / 범용 텍스트 PDF 파서 ──────────────────────────────────────────────

ITEM_PAT     = re.compile(r"^(\d{1,4})[.\)]\s{1,5}(.{3,})$")
ITEM_PAT2    = re.compile(r"^(\d{1,4})\s{2,6}(.{3,})$")
SECTION_PAT  = re.compile(r"^[가-힣\s]{3,25}[형목차](\s*목\s*차)?$")
CHAPTER_PAT  = re.compile(r"^(제?\s*\d+\s*장\s*.{0,40})$")
PART_PAT     = re.compile(r"^(Part\s*\d+|제\d+[편부]).{0,40}$", re.I)


def parse_text_lines(name: str, pages_lines: list[list[str]]) -> list[dict]:
    records = []
    current_part = current_chapter = ""
    cur_num = cur_title = None
    cur_content: list[str] = []

    def flush():
        nonlocal cur_num, cur_title, cur_content
        if cur_num is None:
            return
        content = "\n".join(cur_content).strip() or cur_title
        records.append({
            "교재": name, "파트": current_part, "챕터": current_chapter,
            "문제번호": int(cur_num), "제목": cur_title, "내용": content,
        })
        cur_num = cur_title = None
        cur_content = []

    for lines in pages_lines:
        for line in lines:
            line = line.strip()
            if not line or (len(line) <= 1) or re.fullmatch(r"\d{1,4}", line):
                continue

            if PART_PAT.match(line):
                flush(); current_part = line; current_chapter = ""; continue
            if CHAPTER_PAT.match(line):
                flush(); current_chapter = line; continue
            if SECTION_PAT.match(line):
                flush(); current_chapter = line; continue

            m = ITEM_PAT.match(line) or ITEM_PAT2.match(line)
            if m:
                flush()
                cur_num = m.group(1)
                cur_title = m.group(2).strip()
                if not is_valid_title(cur_title):
                    cur_num = cur_title = None
                    cur_content = []
                    continue
                cur_content = [cur_title]
                continue

            if cur_num is not None:
                cur_content.append(line)

    flush()
    return records


# ── 인천 범용 파서 ────────────────────────────────────────────────────────────

def parse_incheon_page(items: list[dict], current_section: str = "") -> tuple[list[dict], str]:
    """인천 PDF: 좌표 기반 범용 파서 (구조 미확인으로 최대한 텍스트 수집)."""
    records = []
    rows = group_rows(items, tol=20)
    seq = 0

    for row in rows:
        row = sorted(row, key=lambda d: d["x"])
        texts = [d["text"] for d in row if d["conf"] >= 0.4]
        full = " ".join(texts).strip()
        if not full:
            continue

        # 섹션 헤더
        if is_section_header(full) or SECTION_PAT.match(full):
            current_section = full
            continue

        # 번호로 시작하는 항목
        m = re.match(r"^(\d{1,3})[.\)]\s*(.{3,})$", full)
        if m:
            seq = int(m.group(1))
            title = m.group(2).strip()
            if is_valid_title(title) and not is_noise_text(title):
                records.append({
                    "교재": "인천", "파트": "", "챕터": current_section,
                    "문제번호": seq, "제목": title, "내용": title,
                })
            continue

        # 의미 있는 긴 텍스트 (노이즈 아닌 한국어 20자 이상)
        if len(full) >= 15 and re.search("[가-힣]{5,}", full) and not is_noise_text(full):
            seq += 1
            if not is_valid_title(full):
                continue
            records.append({
                "교재": "인천", "파트": "", "챕터": current_section,
                "문제번호": seq, "제목": full, "내용": full,
            })

    return records, current_section


# ── 메인 추출 ─────────────────────────────────────────────────────────────────

def extract_text_book(name: str, path: str) -> list[dict]:
    with pdfplumber.open(path) as pdf:
        pages_lines = [
            (p.extract_text() or "").splitlines() for p in pdf.pages
        ]
    records = parse_text_lines(name, pages_lines)
    print(f"    -> {len(records)}개 항목")
    return records


def extract_image_book_subnote(path: str) -> list[dict]:
    doc = fitz.open(path)
    total = len(doc)
    all_records = []
    current_section = ""
    current_seq = 0
    for i, page in enumerate(doc):
        print(f"    OCR {i+1}/{total} ...", end="\r", flush=True)
        items = ocr_page(page)
        recs, current_section, current_seq = parse_subnote_page(
            items,
            current_section,
            current_seq,
        )
        all_records.extend(recs)
    doc.close()
    print()
    return all_records


def extract_image_book_incheon(path: str) -> list[dict]:
    doc = fitz.open(path)
    total = len(doc)
    all_records = []
    current_section = ""
    for i, page in enumerate(doc):
        print(f"    OCR {i+1}/{total} ...", end="\r", flush=True)
        items = ocr_page(page)
        recs, current_section = parse_incheon_page(items, current_section)
        all_records.extend(recs)
    doc.close()
    print()
    return all_records


def extract_book(name: str, path: str) -> list[dict]:
    if not os.path.exists(path):
        print(f"  [경고] 파일 없음: {path}", file=sys.stderr)
        return []

    print(f"\n[{name}] 시작")

    # 텍스트 PDF 여부 확인
    with pdfplumber.open(path) as pdf:
        sample = "".join((p.extract_text() or "") for p in pdf.pages[:3])
    is_image = len(sample.strip()) < 50

    if not is_image:
        print(f"  텍스트 PDF → pdfplumber ({len(sample[:20])}...)")
        return extract_text_book(name, path)

    print(f"  이미지 PDF → EasyOCR")
    if name == "서브노트":
        return extract_image_book_subnote(path)
    else:
        return extract_image_book_incheon(path)


# ── 진입점 ────────────────────────────────────────────────────────────────────

def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    all_records = []

    for name, path in BOOKS.items():
        records = extract_book(name, path)
        all_records.extend(records)

    if not all_records:
        print("\n추출된 데이터가 없습니다.")
        sys.exit(1)

    df = pd.DataFrame(all_records,
                      columns=["교재", "파트", "챕터", "문제번호", "제목", "내용"])
    out = os.path.join(DATA_DIR, "toc_data.xlsx")
    df.to_excel(out, index=False)

    print(f"\n완료: {len(df)}개 항목 -> {out}")
    print(df.groupby("교재")["문제번호"].count().to_string())

    print("\n--- 교재별 샘플 ---")
    for book in df["교재"].unique():
        print(f"\n[{book}]")
        for _, row in df[df["교재"] == book].head(3).iterrows():
            print(f"  #{row['문제번호']:>3}  [{row['챕터'][:20]}]  {str(row['제목'])[:55]}")


if __name__ == "__main__":
    main()

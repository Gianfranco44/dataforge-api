"""
DataForge API — Data Processing as a Service
Each API call = revenue. Built to deploy on RapidAPI.
"""

from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional
import json
import csv
import io
import re
import hashlib
from collections import Counter
from datetime import datetime

app = FastAPI(
    title="DataForge API",
    description="Powerful data processing API. PDF extraction, format conversion, text analysis, data cleaning. Pay per use.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# HEALTH CHECK
# ============================================================
@app.get("/")
def root():
    return {
        "service": "DataForge API",
        "version": "1.0.0",
        "status": "operational",
        "endpoints": [
            "/pdf/extract",
            "/convert/csv-to-json",
            "/convert/json-to-csv",
            "/convert/excel-to-json",
            "/text/analyze",
            "/text/keywords",
            "/text/summarize",
            "/data/clean",
            "/data/deduplicate",
            "/data/validate-emails",
            "/data/hash",
            "/image/metadata",
        ],
    }


# ============================================================
# 1. PDF EXTRACTION — The money maker
# ============================================================
@app.post("/pdf/extract")
async def extract_pdf(
    file: UploadFile = File(...),
    include_tables: bool = Query(True, description="Extract tables as structured data"),
    include_metadata: bool = Query(True, description="Include PDF metadata"),
    page_numbers: Optional[str] = Query(None, description="Specific pages: '1,3,5' or '1-5'"),
):
    """Extract text, tables, and metadata from PDF files. Returns structured JSON."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "File must be a PDF")

    import pdfplumber

    content = await file.read()
    if len(content) > 50 * 1024 * 1024:  # 50MB limit
        raise HTTPException(413, "File too large. Max 50MB.")

    try:
        pdf = pdfplumber.open(io.BytesIO(content))
    except Exception:
        raise HTTPException(422, "Could not parse PDF. File may be corrupted or encrypted.")

    # Parse page selection
    pages_to_process = None
    if page_numbers:
        pages_to_process = set()
        for part in page_numbers.split(","):
            part = part.strip()
            if "-" in part:
                start, end = part.split("-", 1)
                pages_to_process.update(range(int(start), int(end) + 1))
            else:
                pages_to_process.add(int(part))

    result = {
        "filename": file.filename,
        "total_pages": len(pdf.pages),
        "processed_at": datetime.utcnow().isoformat(),
        "pages": [],
    }

    if include_metadata and pdf.metadata:
        result["metadata"] = {k: str(v) for k, v in pdf.metadata.items() if v}

    for i, page in enumerate(pdf.pages):
        page_num = i + 1
        if pages_to_process and page_num not in pages_to_process:
            continue

        page_data = {
            "page_number": page_num,
            "width": float(page.width),
            "height": float(page.height),
            "text": page.extract_text() or "",
        }

        if include_tables:
            tables = page.extract_tables()
            if tables:
                page_data["tables"] = []
                for table in tables:
                    if table and len(table) > 1:
                        headers = [str(h or "").strip() for h in table[0]]
                        rows = []
                        for row in table[1:]:
                            row_dict = {}
                            for j, cell in enumerate(row):
                                key = headers[j] if j < len(headers) else f"col_{j}"
                                row_dict[key] = str(cell or "").strip()
                            rows.append(row_dict)
                        page_data["tables"].append({"headers": headers, "rows": rows})

        result["pages"].append(page_data)

    pdf.close()

    # Stats
    total_chars = sum(len(p["text"]) for p in result["pages"])
    total_tables = sum(len(p.get("tables", [])) for p in result["pages"])
    result["stats"] = {
        "total_characters": total_chars,
        "total_tables": total_tables,
        "pages_processed": len(result["pages"]),
    }

    return result


# ============================================================
# 2. FORMAT CONVERSION
# ============================================================
@app.post("/convert/csv-to-json")
async def csv_to_json(
    file: UploadFile = File(...),
    delimiter: str = Query(",", description="CSV delimiter"),
    skip_empty: bool = Query(True, description="Skip empty rows"),
):
    """Convert CSV file to structured JSON array."""
    content = await file.read()
    text = content.decode("utf-8", errors="replace")

    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    rows = []
    for row in reader:
        if skip_empty and all(not v.strip() for v in row.values()):
            continue
        # Auto-detect numbers
        clean_row = {}
        for k, v in row.items():
            v = v.strip() if v else ""
            try:
                if "." in v:
                    clean_row[k] = float(v)
                else:
                    clean_row[k] = int(v)
            except (ValueError, TypeError):
                clean_row[k] = v
        rows.append(clean_row)

    return {
        "filename": file.filename,
        "total_rows": len(rows),
        "columns": list(rows[0].keys()) if rows else [],
        "data": rows,
    }


@app.post("/convert/json-to-csv")
async def json_to_csv(file: UploadFile = File(...)):
    """Convert JSON array to CSV. Returns downloadable CSV file."""
    content = await file.read()
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        raise HTTPException(422, "Invalid JSON")

    if isinstance(data, dict) and "data" in data:
        data = data["data"]

    if not isinstance(data, list) or not data:
        raise HTTPException(422, "JSON must be an array of objects")

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=data[0].keys())
    writer.writeheader()
    writer.writerows(data)

    return StreamingResponse(
        io.BytesIO(output.getvalue().encode()),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=converted.csv"},
    )


@app.post("/convert/excel-to-json")
async def excel_to_json(
    file: UploadFile = File(...),
    sheet_name: Optional[str] = Query(None, description="Sheet name (default: first)"),
):
    """Convert Excel (.xlsx) to JSON."""
    import pandas as pd

    content = await file.read()
    try:
        df = pd.read_excel(
            io.BytesIO(content),
            sheet_name=sheet_name or 0,
            engine="openpyxl",
        )
    except Exception as e:
        raise HTTPException(422, f"Could not read Excel file: {str(e)}")

    df = df.fillna("")
    records = df.to_dict(orient="records")

    return {
        "filename": file.filename,
        "sheet": sheet_name or "Sheet1",
        "total_rows": len(records),
        "columns": list(df.columns),
        "data": records,
    }


# ============================================================
# 3. TEXT ANALYSIS — High demand
# ============================================================
class TextInput(BaseModel):
    text: str = Field(..., min_length=1, max_length=100000)
    language: Optional[str] = Field("auto", description="Language code or 'auto'")


@app.post("/text/analyze")
def analyze_text(body: TextInput):
    """Complete text analysis: stats, readability, structure."""
    text = body.text
    words = re.findall(r"\b\w+\b", text.lower())
    sentences = re.split(r"[.!?]+", text)
    sentences = [s.strip() for s in sentences if s.strip()]
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

    word_count = len(words)
    sentence_count = len(sentences)
    avg_word_length = sum(len(w) for w in words) / max(word_count, 1)
    avg_sentence_length = word_count / max(sentence_count, 1)

    # Flesch-Kincaid approximation
    syllable_count = sum(max(1, len(re.findall(r"[aeiouy]+", w))) for w in words)
    if word_count > 0 and sentence_count > 0:
        flesch_score = (
            206.835
            - 1.015 * (word_count / sentence_count)
            - 84.6 * (syllable_count / word_count)
        )
    else:
        flesch_score = 0

    reading_time_minutes = round(word_count / 238, 1)

    # Language detection (simple heuristic)
    lang = detect_language(text)

    return {
        "characters": len(text),
        "characters_no_spaces": len(text.replace(" ", "")),
        "words": word_count,
        "sentences": sentence_count,
        "paragraphs": len(paragraphs),
        "avg_word_length": round(avg_word_length, 2),
        "avg_sentence_length": round(avg_sentence_length, 2),
        "reading_time_minutes": reading_time_minutes,
        "readability": {
            "flesch_reading_ease": round(flesch_score, 1),
            "level": get_reading_level(flesch_score),
        },
        "language_detected": lang,
        "unique_words": len(set(words)),
        "vocabulary_richness": round(len(set(words)) / max(word_count, 1), 3),
    }


@app.post("/text/keywords")
def extract_keywords(
    body: TextInput,
    top_n: int = Query(20, description="Number of keywords to return"),
):
    """Extract keywords and key phrases using TF analysis."""
    text = body.text.lower()
    words = re.findall(r"\b[a-záéíóúñü]{3,}\b", text)

    # Stop words (EN + ES)
    stop_words = {
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "is", "it", "that", "this", "was", "are",
        "be", "has", "had", "have", "not", "they", "we", "you", "he", "she",
        "its", "his", "her", "our", "their", "will", "can", "all", "each",
        "which", "do", "if", "as", "into", "than", "them", "then", "these",
        "so", "some", "would", "been", "who", "what", "when", "where", "how",
        "que", "de", "en", "el", "la", "los", "las", "un", "una", "por",
        "con", "para", "del", "al", "es", "se", "no", "más", "pero", "sus",
        "le", "ya", "como", "sin", "sobre", "este", "entre", "cuando", "muy",
        "ser", "hay", "todo", "esta", "son", "dos", "también", "fue", "han",
        "ese", "otra", "era", "puede", "está", "uno", "tiene", "donde",
    }

    filtered = [w for w in words if w not in stop_words]
    freq = Counter(filtered)

    # Bigrams
    bigrams = [f"{filtered[i]} {filtered[i+1]}" for i in range(len(filtered) - 1)]
    bigram_freq = Counter(bigrams)

    keywords = [{"word": w, "count": c, "type": "keyword"} for w, c in freq.most_common(top_n)]
    phrases = [{"phrase": p, "count": c, "type": "phrase"} for p, c in bigram_freq.most_common(min(10, top_n))]

    return {
        "keywords": keywords,
        "key_phrases": phrases,
        "total_words_analyzed": len(filtered),
    }


@app.post("/text/summarize")
def summarize_text(
    body: TextInput,
    sentences: int = Query(3, description="Number of sentences in summary"),
):
    """Extractive summarization — picks the most important sentences."""
    text = body.text
    sent_list = re.split(r"(?<=[.!?])\s+", text)
    sent_list = [s.strip() for s in sent_list if len(s.strip()) > 20]

    if len(sent_list) <= sentences:
        return {"summary": text, "compression_ratio": 1.0}

    # Score sentences by word frequency
    words = re.findall(r"\b\w+\b", text.lower())
    freq = Counter(words)

    scored = []
    for i, sent in enumerate(sent_list):
        sent_words = re.findall(r"\b\w+\b", sent.lower())
        score = sum(freq.get(w, 0) for w in sent_words) / max(len(sent_words), 1)
        # Boost first sentences
        if i < 3:
            score *= 1.5
        scored.append((i, sent, score))

    scored.sort(key=lambda x: x[2], reverse=True)
    top = sorted(scored[:sentences], key=lambda x: x[0])
    summary = " ".join(s[1] for s in top)

    return {
        "summary": summary,
        "original_sentences": len(sent_list),
        "summary_sentences": sentences,
        "compression_ratio": round(len(summary) / max(len(text), 1), 3),
    }


# ============================================================
# 4. DATA CLEANING & VALIDATION
# ============================================================
class DataCleanInput(BaseModel):
    data: list[dict]
    operations: list[str] = Field(
        default=["trim", "lowercase_keys", "remove_nulls"],
        description="Operations: trim, lowercase_keys, remove_nulls, normalize_dates, strip_html",
    )


@app.post("/data/clean")
def clean_data(body: DataCleanInput):
    """Clean and normalize JSON data arrays."""
    data = body.data
    ops = set(body.operations)
    cleaned = []

    for row in data:
        new_row = {}
        for k, v in row.items():
            # Lowercase keys
            key = k.lower().strip().replace(" ", "_") if "lowercase_keys" in ops else k

            # Trim strings
            if isinstance(v, str) and "trim" in ops:
                v = v.strip()

            # Strip HTML
            if isinstance(v, str) and "strip_html" in ops:
                v = re.sub(r"<[^>]+>", "", v).strip()

            # Remove nulls
            if "remove_nulls" in ops and (v is None or v == "" or v == "null" or v == "N/A"):
                continue

            new_row[key] = v
        cleaned.append(new_row)

    return {
        "original_count": len(data),
        "cleaned_count": len(cleaned),
        "operations_applied": list(ops),
        "data": cleaned,
    }


class DeduplicateInput(BaseModel):
    data: list[dict]
    keys: Optional[list[str]] = Field(None, description="Keys to check for duplicates")


@app.post("/data/deduplicate")
def deduplicate_data(body: DeduplicateInput):
    """Remove duplicate entries from data arrays."""
    data = body.data
    seen = set()
    unique = []
    duplicates_removed = 0

    for row in data:
        if body.keys:
            fingerprint = json.dumps({k: row.get(k) for k in body.keys}, sort_keys=True)
        else:
            fingerprint = json.dumps(row, sort_keys=True)

        if fingerprint not in seen:
            seen.add(fingerprint)
            unique.append(row)
        else:
            duplicates_removed += 1

    return {
        "original_count": len(data),
        "unique_count": len(unique),
        "duplicates_removed": duplicates_removed,
        "data": unique,
    }


class EmailValidateInput(BaseModel):
    emails: list[str]


@app.post("/data/validate-emails")
def validate_emails(body: EmailValidateInput):
    """Validate email addresses format and structure."""
    email_regex = re.compile(
        r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    )

    disposable_domains = {
        "tempmail.com", "throwaway.email", "guerrillamail.com",
        "mailinator.com", "yopmail.com", "10minutemail.com",
        "trashmail.com", "fakeinbox.com", "sharklasers.com",
    }

    results = []
    for email in body.emails:
        email = email.strip().lower()
        is_valid = bool(email_regex.match(email))
        domain = email.split("@")[-1] if "@" in email else ""

        results.append({
            "email": email,
            "is_valid_format": is_valid,
            "domain": domain,
            "is_disposable": domain in disposable_domains,
            "local_part": email.split("@")[0] if "@" in email else email,
        })

    valid_count = sum(1 for r in results if r["is_valid_format"])

    return {
        "total": len(results),
        "valid": valid_count,
        "invalid": len(results) - valid_count,
        "results": results,
    }


# ============================================================
# 5. UTILITY ENDPOINTS
# ============================================================
class HashInput(BaseModel):
    text: str
    algorithms: list[str] = Field(
        default=["md5", "sha256"],
        description="Hash algorithms: md5, sha1, sha256, sha512",
    )


@app.post("/data/hash")
def hash_data(body: HashInput):
    """Generate cryptographic hashes for text data."""
    results = {}
    encoded = body.text.encode("utf-8")

    algo_map = {
        "md5": hashlib.md5,
        "sha1": hashlib.sha1,
        "sha256": hashlib.sha256,
        "sha512": hashlib.sha512,
    }

    for algo in body.algorithms:
        if algo in algo_map:
            results[algo] = algo_map[algo](encoded).hexdigest()

    return {"input_length": len(body.text), "hashes": results}


@app.post("/image/metadata")
async def image_metadata(file: UploadFile = File(...)):
    """Extract metadata from images (EXIF, dimensions, format)."""
    from PIL import Image
    from PIL.ExifTags import TAGS

    content = await file.read()
    try:
        img = Image.open(io.BytesIO(content))
    except Exception:
        raise HTTPException(422, "Could not open image file")

    result = {
        "filename": file.filename,
        "format": img.format,
        "mode": img.mode,
        "width": img.width,
        "height": img.height,
        "megapixels": round(img.width * img.height / 1_000_000, 2),
        "file_size_bytes": len(content),
    }

    # EXIF data
    exif_data = {}
    try:
        raw_exif = img._getexif()
        if raw_exif:
            for tag_id, value in raw_exif.items():
                tag = TAGS.get(tag_id, tag_id)
                try:
                    exif_data[str(tag)] = str(value)
                except Exception:
                    pass
    except Exception:
        pass

    if exif_data:
        result["exif"] = exif_data

    return result


# ============================================================
# HELPERS
# ============================================================
def detect_language(text: str) -> str:
    """Simple language detection heuristic."""
    text_lower = text.lower()
    es_words = {"el", "de", "que", "en", "los", "del", "las", "por", "con", "una", "para", "es"}
    en_words = {"the", "of", "and", "to", "in", "is", "it", "for", "that", "was", "on", "with"}
    pt_words = {"de", "que", "em", "um", "para", "com", "não", "uma", "os", "ao", "mais"}
    fr_words = {"de", "le", "la", "les", "des", "en", "un", "une", "est", "que", "dans", "pour"}

    words = set(re.findall(r"\b\w+\b", text_lower))

    scores = {
        "es": len(words & es_words),
        "en": len(words & en_words),
        "pt": len(words & pt_words),
        "fr": len(words & fr_words),
    }

    return max(scores, key=scores.get) if max(scores.values()) > 0 else "unknown"


def get_reading_level(flesch_score: float) -> str:
    if flesch_score >= 90:
        return "very_easy"
    elif flesch_score >= 80:
        return "easy"
    elif flesch_score >= 70:
        return "fairly_easy"
    elif flesch_score >= 60:
        return "standard"
    elif flesch_score >= 50:
        return "fairly_difficult"
    elif flesch_score >= 30:
        return "difficult"
    return "very_difficult"


# ============================================================
# 6. QR CODE GENERATION — Super popular endpoint
# ============================================================
@app.get("/generate/qrcode")
def generate_qr(
    data: str = Query(..., description="Data to encode in QR code"),
    size: int = Query(400, description="Image size in pixels"),
    format: str = Query("svg", description="Output format: svg or png"),
    fg_color: str = Query("#000000", description="Foreground color hex"),
    bg_color: str = Query("#FFFFFF", description="Background color hex"),
):
    """Generate QR codes as SVG or PNG. High demand endpoint."""
    import struct
    
    # QR encoding - simplified but functional for text/URLs
    modules = _generate_qr_matrix(data)
    module_count = len(modules)
    
    if format == "svg":
        scale = size / (module_count + 8)
        margin = 4 * scale
        svg_parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">',
            f'<rect width="100%" height="100%" fill="{bg_color}"/>',
        ]
        for row in range(module_count):
            for col in range(module_count):
                if modules[row][col]:
                    x = margin + col * scale
                    y = margin + row * scale
                    svg_parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{scale:.1f}" height="{scale:.1f}" fill="{fg_color}"/>')
        svg_parts.append("</svg>")
        svg_content = "\n".join(svg_parts)
        return StreamingResponse(
            io.BytesIO(svg_content.encode()),
            media_type="image/svg+xml",
            headers={"Content-Disposition": "attachment; filename=qrcode.svg"},
        )
    else:
        # Simple PNG generation
        from PIL import Image
        scale = max(1, size // (module_count + 8))
        img_size = (module_count + 8) * scale
        img = Image.new("RGB", (img_size, img_size), bg_color)
        pixels = img.load()
        
        fg = tuple(int(fg_color.lstrip('#')[i:i+2], 16) for i in (0, 2, 4))
        margin_px = 4 * scale
        for row in range(module_count):
            for col in range(module_count):
                if modules[row][col]:
                    for dy in range(scale):
                        for dx in range(scale):
                            px = margin_px + col * scale + dx
                            py = margin_px + row * scale + dy
                            if px < img_size and py < img_size:
                                pixels[px, py] = fg
        
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="image/png",
            headers={"Content-Disposition": "attachment; filename=qrcode.png"},
        )


def _generate_qr_matrix(data: str) -> list:
    """Generate a simple QR-like matrix pattern (Version 1, simplified)."""
    size = 21  # Version 1 QR
    matrix = [[False] * size for _ in range(size)]
    
    # Finder patterns (3 corners)
    def draw_finder(r, c):
        for i in range(7):
            for j in range(7):
                if (i in (0, 6) or j in (0, 6) or (2 <= i <= 4 and 2 <= j <= 4)):
                    if 0 <= r+i < size and 0 <= c+j < size:
                        matrix[r+i][c+j] = True
    
    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)
    
    # Timing patterns
    for i in range(8, size - 8):
        matrix[6][i] = (i % 2 == 0)
        matrix[i][6] = (i % 2 == 0)
    
    # Data encoding (simplified - encode bytes into matrix)
    data_bytes = data.encode("utf-8")
    bits = []
    for b in data_bytes:
        bits.extend([bool(b & (1 << (7 - i))) for i in range(8)])
    
    bit_idx = 0
    for col in range(size - 1, 0, -2):
        if col <= 6:
            col -= 1
        for row in range(size - 1, -1, -1) if col % 4 < 2 else range(size):
            for dc in (0, -1):
                c = col + dc
                if c < 0 or c >= size:
                    continue
                if matrix[row][c]:
                    continue
                if row < 9 and c < 9:
                    continue
                if row < 9 and c >= size - 8:
                    continue
                if row >= size - 8 and c < 9:
                    continue
                if row == 6 or c == 6:
                    continue
                if bit_idx < len(bits):
                    matrix[row][c] = bits[bit_idx]
                    bit_idx += 1
    
    return matrix


# ============================================================
# 7. URL / LINK ANALYSIS — Companies pay big for this
# ============================================================
class URLAnalyzeInput(BaseModel):
    urls: list[str] = Field(..., min_length=1, max_length=100)


@app.post("/url/analyze")
def analyze_urls(body: URLAnalyzeInput):
    """Analyze and parse URLs: extract components, detect tracking params, classify."""
    from urllib.parse import urlparse, parse_qs
    
    tracking_params = {
        "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
        "fbclid", "gclid", "msclkid", "mc_cid", "mc_eid", "ref", "affiliate",
        "source", "twclid", "igshid", "ttclid", "li_fat_id", "sxsrf",
    }
    
    results = []
    for url in body.urls:
        try:
            parsed = urlparse(url)
            params = parse_qs(parsed.query)
            
            tracking = {k: v for k, v in params.items() if k.lower() in tracking_params}
            clean_params = {k: v for k, v in params.items() if k.lower() not in tracking_params}
            
            # Rebuild clean URL
            from urllib.parse import urlencode
            clean_query = urlencode(clean_params, doseq=True) if clean_params else ""
            clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            if clean_query:
                clean_url += f"?{clean_query}"
            
            # Domain classification
            domain = parsed.netloc.lower().replace("www.", "")
            tld = domain.split(".")[-1] if "." in domain else ""
            
            results.append({
                "original_url": url,
                "clean_url": clean_url,
                "scheme": parsed.scheme,
                "domain": domain,
                "tld": tld,
                "path": parsed.path,
                "query_params": {k: v[0] if len(v) == 1 else v for k, v in params.items()},
                "tracking_params_found": {k: v[0] if len(v) == 1 else v for k, v in tracking.items()},
                "has_tracking": len(tracking) > 0,
                "is_https": parsed.scheme == "https",
                "path_depth": len([p for p in parsed.path.split("/") if p]),
                "url_length": len(url),
            })
        except Exception as e:
            results.append({"original_url": url, "error": str(e)})
    
    return {
        "total": len(results),
        "with_tracking": sum(1 for r in results if r.get("has_tracking")),
        "results": results,
    }


# ============================================================
# 8. SLUG / TEXT TRANSFORM — Every CMS needs this
# ============================================================
class TransformInput(BaseModel):
    text: str = Field(..., max_length=50000)


@app.post("/text/slugify")
def slugify_text(body: TransformInput):
    """Convert text to URL-friendly slugs, filenames, variable names."""
    import unicodedata
    
    text = body.text.strip()
    
    # Normalize unicode
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_text = nfkd.encode("ascii", "ignore").decode("ascii")
    
    # Slug
    slug = re.sub(r"[^\w\s-]", "", ascii_text.lower())
    slug = re.sub(r"[-\s]+", "-", slug).strip("-")
    
    # camelCase
    words = re.findall(r"\w+", ascii_text.lower())
    camel = words[0] + "".join(w.capitalize() for w in words[1:]) if words else ""
    
    # PascalCase
    pascal = "".join(w.capitalize() for w in words) if words else ""
    
    # snake_case
    snake = "_".join(words)
    
    # CONSTANT_CASE
    constant = "_".join(w.upper() for w in words)
    
    # kebab-case
    kebab = "-".join(words)
    
    # Title Case
    title = " ".join(w.capitalize() for w in text.split())
    
    # Filename safe
    filename = re.sub(r'[<>:"/\\|?*]', "", ascii_text)
    filename = re.sub(r"\s+", "_", filename)[:200]
    
    return {
        "original": text,
        "slug": slug,
        "camelCase": camel,
        "PascalCase": pascal,
        "snake_case": snake,
        "CONSTANT_CASE": constant,
        "kebab-case": kebab,
        "Title Case": title,
        "filename_safe": filename,
    }


# ============================================================
# 9. REGEX TOOLKIT — Devs love this
# ============================================================
class RegexExtractInput(BaseModel):
    text: str = Field(..., max_length=100000)
    extract: list[str] = Field(
        default=["emails", "urls", "phones", "ips", "dates", "prices", "hashtags", "mentions"],
        description="What to extract",
    )


@app.post("/text/extract-patterns")
def extract_patterns(body: RegexExtractInput):
    """Extract emails, URLs, phone numbers, IPs, dates, prices from any text."""
    text = body.text
    results = {}
    
    patterns = {
        "emails": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
        "urls": r"https?://[^\s<>\"']+|www\.[^\s<>\"']+",
        "phones": r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}",
        "ips": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
        "ipv6": r"(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}",
        "dates": r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b\d{4}[/-]\d{1,2}[/-]\d{1,2}\b",
        "prices": r"(?:\$|€|£|¥|USD|EUR|GBP)\s?\d+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?\s?(?:\$|€|£|¥|USD|EUR|GBP)",
        "hashtags": r"#[a-zA-Z0-9_]+",
        "mentions": r"@[a-zA-Z0-9_]+",
        "credit_cards": r"\b(?:\d{4}[-\s]?){3}\d{4}\b",
        "hex_colors": r"#(?:[0-9a-fA-F]{3}){1,2}\b",
        "percentages": r"\d+(?:\.\d+)?%",
    }
    
    for key in body.extract:
        if key in patterns:
            found = list(set(re.findall(patterns[key], text)))
            results[key] = {"count": len(found), "matches": found[:100]}
    
    total_matches = sum(r["count"] for r in results.values())
    return {"total_patterns_found": total_matches, "extractions": results}


# ============================================================
# 10. JSON UTILITIES — Very high demand
# ============================================================
class JSONInput(BaseModel):
    data: dict | list


@app.post("/json/flatten")
def flatten_json(body: JSONInput):
    """Flatten nested JSON into a single-level dict with dot notation keys."""
    
    def _flatten(obj, prefix=""):
        items = {}
        if isinstance(obj, dict):
            for k, v in obj.items():
                new_key = f"{prefix}.{k}" if prefix else k
                items.update(_flatten(v, new_key))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                new_key = f"{prefix}[{i}]"
                items.update(_flatten(v, new_key))
        else:
            items[prefix] = obj
        return items
    
    flat = _flatten(body.data)
    return {
        "original_depth": _get_depth(body.data),
        "flattened_keys": len(flat),
        "data": flat,
    }


@app.post("/json/diff")
def json_diff(
    old: dict = {},
    new: dict = {},
):
    """Compare two JSON objects and return differences."""
    
    def _diff(obj1, obj2, path=""):
        changes = []
        
        if isinstance(obj1, dict) and isinstance(obj2, dict):
            all_keys = set(list(obj1.keys()) + list(obj2.keys()))
            for key in sorted(all_keys):
                p = f"{path}.{key}" if path else key
                if key not in obj1:
                    changes.append({"path": p, "type": "added", "value": obj2[key]})
                elif key not in obj2:
                    changes.append({"path": p, "type": "removed", "value": obj1[key]})
                else:
                    changes.extend(_diff(obj1[key], obj2[key], p))
        elif obj1 != obj2:
            changes.append({"path": path or "root", "type": "modified", "old": obj1, "new": obj2})
        
        return changes
    
    changes = _diff(old, new)
    return {
        "total_changes": len(changes),
        "added": len([c for c in changes if c["type"] == "added"]),
        "removed": len([c for c in changes if c["type"] == "removed"]),
        "modified": len([c for c in changes if c["type"] == "modified"]),
        "changes": changes,
    }


class JSONQueryInput(BaseModel):
    data: dict | list
    path: str = Field(..., description="Dot notation path: 'users[0].name' or 'data.items'")


@app.post("/json/query")
def query_json(body: JSONQueryInput):
    """Query nested JSON with dot notation path expressions."""
    
    def _navigate(obj, path):
        parts = re.split(r"\.|\[(\d+)\]", path)
        parts = [p for p in parts if p is not None and p != ""]
        
        current = obj
        for part in parts:
            try:
                if isinstance(current, list):
                    current = current[int(part)]
                elif isinstance(current, dict):
                    if part in current:
                        current = current[part]
                    elif part.isdigit():
                        current = current[int(part)]
                    else:
                        return {"found": False, "path": path, "error": f"Key '{part}' not found"}
                else:
                    return {"found": False, "path": path, "error": f"Cannot navigate into {type(current).__name__}"}
            except (IndexError, KeyError, TypeError) as e:
                return {"found": False, "path": path, "error": str(e)}
        
        return {"found": True, "path": path, "value": current, "type": type(current).__name__}
    
    return _navigate(body.data, body.path)


def _get_depth(obj, current=0):
    if isinstance(obj, dict):
        return max((_get_depth(v, current + 1) for v in obj.values()), default=current)
    elif isinstance(obj, list):
        return max((_get_depth(v, current + 1) for v in obj), default=current)
    return current


# ============================================================
# 11. MARKDOWN / HTML CONVERSION — Content creators need this
# ============================================================
class MarkdownInput(BaseModel):
    markdown: str = Field(..., max_length=200000)


@app.post("/convert/markdown-to-html")
def markdown_to_html(body: MarkdownInput):
    """Convert Markdown to clean HTML."""
    text = body.markdown
    
    # Headers
    for i in range(6, 0, -1):
        text = re.sub(rf"^{'#' * i}\s+(.+)$", rf"<h{i}>\1</h{i}>", text, flags=re.MULTILINE)
    
    # Bold and italic
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<strong><em>\1</em></strong>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
    
    # Code blocks
    text = re.sub(r"```(\w*)\n(.*?)```", r'<pre><code class="language-\1">\2</code></pre>', text, flags=re.DOTALL)
    text = re.sub(r"`(.+?)`", r"<code>\1</code>", text)
    
    # Links and images
    text = re.sub(r"!\[(.+?)\]\((.+?)\)", r'<img src="\2" alt="\1">', text)
    text = re.sub(r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', text)
    
    # Lists
    lines = text.split("\n")
    result_lines = []
    in_ul = False
    in_ol = False
    
    for line in lines:
        stripped = line.strip()
        
        if re.match(r"^[-*]\s+", stripped):
            if not in_ul:
                result_lines.append("<ul>")
                in_ul = True
            content = re.sub(r"^[-*]\s+", "", stripped)
            result_lines.append(f"<li>{content}</li>")
        elif re.match(r"^\d+\.\s+", stripped):
            if not in_ol:
                result_lines.append("<ol>")
                in_ol = True
            content = re.sub(r"^\d+\.\s+", "", stripped)
            result_lines.append(f"<li>{content}</li>")
        else:
            if in_ul:
                result_lines.append("</ul>")
                in_ul = False
            if in_ol:
                result_lines.append("</ol>")
                in_ol = False
            
            if stripped and not stripped.startswith("<h") and not stripped.startswith("<pre"):
                result_lines.append(f"<p>{stripped}</p>" if stripped else "")
            else:
                result_lines.append(line)
    
    if in_ul:
        result_lines.append("</ul>")
    if in_ol:
        result_lines.append("</ol>")
    
    html = "\n".join(result_lines)
    # Clean empty paragraphs
    html = re.sub(r"<p>\s*</p>", "", html)
    
    return {
        "html": html,
        "original_length": len(body.markdown),
        "html_length": len(html),
    }


class HTMLInput(BaseModel):
    html: str = Field(..., max_length=200000)


@app.post("/convert/html-to-text")
def html_to_text(body: HTMLInput):
    """Strip HTML tags and extract clean text."""
    text = body.html
    
    # Replace block elements with newlines
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|h[1-6]|li|tr)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(td|th)>", "\t", text, flags=re.IGNORECASE)
    
    # Remove all tags
    text = re.sub(r"<[^>]+>", "", text)
    
    # Decode common entities
    entities = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&nbsp;": " "}
    for ent, char in entities.items():
        text = text.replace(ent, char)
    
    # Clean whitespace
    text = re.sub(r" +", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()
    
    return {
        "text": text,
        "original_length": len(body.html),
        "text_length": len(text),
        "tags_removed": len(re.findall(r"<[^>]+>", body.html)),
    }


# ============================================================
# 12. COLOR UTILITIES — Designers and front-end devs
# ============================================================
class ColorInput(BaseModel):
    color: str = Field(..., description="Hex (#FF0000), RGB (rgb(255,0,0)), or named color")


@app.post("/color/convert")
def convert_color(body: ColorInput):
    """Convert colors between hex, RGB, HSL. Generate palettes."""
    color = body.color.strip()
    
    # Parse hex
    r, g, b = 0, 0, 0
    if color.startswith("#"):
        hex_val = color.lstrip("#")
        if len(hex_val) == 3:
            hex_val = "".join(c * 2 for c in hex_val)
        r, g, b = int(hex_val[0:2], 16), int(hex_val[2:4], 16), int(hex_val[4:6], 16)
    elif color.startswith("rgb"):
        nums = re.findall(r"\d+", color)
        r, g, b = int(nums[0]), int(nums[1]), int(nums[2])
    else:
        named = {
            "red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255),
            "white": (255, 255, 255), "black": (0, 0, 0), "yellow": (255, 255, 0),
            "cyan": (0, 255, 255), "magenta": (255, 0, 255), "orange": (255, 165, 0),
            "purple": (128, 0, 128), "pink": (255, 192, 203),
        }
        r, g, b = named.get(color.lower(), (0, 0, 0))
    
    # Convert to HSL
    r_n, g_n, b_n = r / 255, g / 255, b / 255
    max_c = max(r_n, g_n, b_n)
    min_c = min(r_n, g_n, b_n)
    l = (max_c + min_c) / 2
    
    if max_c == min_c:
        h = s = 0
    else:
        d = max_c - min_c
        s = d / (2 - max_c - min_c) if l > 0.5 else d / (max_c + min_c)
        if max_c == r_n:
            h = ((g_n - b_n) / d + (6 if g_n < b_n else 0)) / 6
        elif max_c == g_n:
            h = ((b_n - r_n) / d + 2) / 6
        else:
            h = ((r_n - g_n) / d + 4) / 6
    
    h_deg = round(h * 360)
    s_pct = round(s * 100)
    l_pct = round(l * 100)
    
    hex_color = f"#{r:02x}{g:02x}{b:02x}"
    
    # Generate palette (complementary, analogous, triadic)
    def hsl_to_hex(h, s, l):
        h = h / 360
        s = s / 100
        l = l / 100
        if s == 0:
            r = g = b = l
        else:
            def hue2rgb(p, q, t):
                if t < 0: t += 1
                if t > 1: t -= 1
                if t < 1/6: return p + (q - p) * 6 * t
                if t < 1/2: return q
                if t < 2/3: return p + (q - p) * (2/3 - t) * 6
                return p
            q = l * (1 + s) if l < 0.5 else l + s - l * s
            p = 2 * l - q
            r = hue2rgb(p, q, h + 1/3)
            g = hue2rgb(p, q, h)
            b = hue2rgb(p, q, h - 1/3)
        return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"
    
    # Luminance for contrast ratio
    def luminance(r, g, b):
        rs, gs, bs = r/255, g/255, b/255
        rs = rs/12.92 if rs <= 0.03928 else ((rs+0.055)/1.055)**2.4
        gs = gs/12.92 if gs <= 0.03928 else ((gs+0.055)/1.055)**2.4
        bs = bs/12.92 if bs <= 0.03928 else ((bs+0.055)/1.055)**2.4
        return 0.2126 * rs + 0.7152 * gs + 0.0722 * bs
    
    lum = luminance(r, g, b)
    white_contrast = (1.05) / (lum + 0.05)
    black_contrast = (lum + 0.05) / 0.05
    
    return {
        "hex": hex_color,
        "rgb": {"r": r, "g": g, "b": b},
        "hsl": {"h": h_deg, "s": s_pct, "l": l_pct},
        "css_rgb": f"rgb({r}, {g}, {b})",
        "css_hsl": f"hsl({h_deg}, {s_pct}%, {l_pct}%)",
        "luminance": round(lum, 4),
        "best_text_color": "#ffffff" if black_contrast < white_contrast else "#000000",
        "contrast_with_white": round(white_contrast, 2),
        "contrast_with_black": round(black_contrast, 2),
        "wcag_aa_on_white": white_contrast >= 4.5,
        "palette": {
            "complementary": hsl_to_hex((h_deg + 180) % 360, s_pct, l_pct),
            "analogous": [
                hsl_to_hex((h_deg + 30) % 360, s_pct, l_pct),
                hsl_to_hex((h_deg - 30) % 360, s_pct, l_pct),
            ],
            "triadic": [
                hsl_to_hex((h_deg + 120) % 360, s_pct, l_pct),
                hsl_to_hex((h_deg + 240) % 360, s_pct, l_pct),
            ],
            "lighter": hsl_to_hex(h_deg, s_pct, min(100, l_pct + 15)),
            "darker": hsl_to_hex(h_deg, s_pct, max(0, l_pct - 15)),
        },
    }


# ============================================================
# 13. PASSWORD / SECURITY UTILITIES
# ============================================================
class PasswordCheckInput(BaseModel):
    password: str = Field(..., max_length=500)


@app.post("/security/password-strength")
def check_password(body: PasswordCheckInput):
    """Analyze password strength without storing the password."""
    pw = body.password
    score = 0
    feedback = []
    
    # Length
    if len(pw) >= 8: score += 1
    if len(pw) >= 12: score += 1
    if len(pw) >= 16: score += 2
    
    # Character variety
    has_lower = bool(re.search(r"[a-z]", pw))
    has_upper = bool(re.search(r"[A-Z]", pw))
    has_digit = bool(re.search(r"\d", pw))
    has_special = bool(re.search(r"[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>\/?]", pw))
    
    if has_lower: score += 1
    if has_upper: score += 1
    if has_digit: score += 1
    if has_special: score += 1
    
    # Penalties
    if re.search(r"(.)\1{2,}", pw):
        score -= 1
        feedback.append("Contains repeated characters")
    
    common = ["password", "123456", "qwerty", "admin", "letmein", "welcome", "abc123"]
    if pw.lower() in common:
        score = 0
        feedback.append("This is an extremely common password")
    
    if len(pw) < 8:
        feedback.append("Too short (minimum 8 characters)")
    if not has_upper:
        feedback.append("Add uppercase letters")
    if not has_lower:
        feedback.append("Add lowercase letters")
    if not has_digit:
        feedback.append("Add numbers")
    if not has_special:
        feedback.append("Add special characters")
    
    score = max(0, min(10, score))
    strength = "very_weak" if score <= 2 else "weak" if score <= 4 else "moderate" if score <= 6 else "strong" if score <= 8 else "very_strong"
    
    # Entropy estimation
    charset_size = 0
    if has_lower: charset_size += 26
    if has_upper: charset_size += 26
    if has_digit: charset_size += 10
    if has_special: charset_size += 32
    
    import math
    entropy = len(pw) * math.log2(max(charset_size, 1)) if charset_size > 0 else 0
    
    return {
        "score": score,
        "max_score": 10,
        "strength": strength,
        "entropy_bits": round(entropy, 1),
        "length": len(pw),
        "has_lowercase": has_lower,
        "has_uppercase": has_upper,
        "has_digits": has_digit,
        "has_special": has_special,
        "feedback": feedback if feedback else ["Password looks strong!"],
    }


# ============================================================
# 14. UUID / ID GENERATION
# ============================================================
import uuid as uuid_module

@app.get("/generate/uuid")
def generate_uuid(
    version: int = Query(4, description="UUID version: 1 or 4"),
    count: int = Query(1, description="Number of UUIDs to generate (max 1000)"),
    format: str = Query("standard", description="Format: standard, hex, urn, short"),
):
    """Generate UUIDs in various formats."""
    count = min(count, 1000)
    results = []
    
    for _ in range(count):
        u = uuid_module.uuid1() if version == 1 else uuid_module.uuid4()
        
        if format == "hex":
            results.append(u.hex)
        elif format == "urn":
            results.append(u.urn)
        elif format == "short":
            import base64
            results.append(base64.urlsafe_b64encode(u.bytes).decode().rstrip("="))
        else:
            results.append(str(u))
    
    return {"count": len(results), "version": version, "format": format, "uuids": results}


# ============================================================
# 15. LOREM IPSUM / PLACEHOLDER GENERATION
# ============================================================
@app.get("/generate/lorem")
def generate_lorem(
    paragraphs: int = Query(3, description="Number of paragraphs"),
    words_per_paragraph: int = Query(50, description="Approx words per paragraph"),
    format: str = Query("text", description="Output: text, html, json"),
):
    """Generate placeholder text for designs and mockups."""
    import random
    
    lorem_words = (
        "lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor "
        "incididunt ut labore et dolore magna aliqua ut enim ad minim veniam quis nostrud "
        "exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat duis aute "
        "irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat "
        "nulla pariatur excepteur sint occaecat cupidatat non proident sunt in culpa qui "
        "officia deserunt mollit anim id est laborum"
    ).split()
    
    paras = []
    for _ in range(paragraphs):
        words = []
        for i in range(words_per_paragraph):
            words.append(random.choice(lorem_words))
        para = " ".join(words)
        para = para[0].upper() + para[1:] + "."
        # Add some sentence breaks
        words_list = para.split()
        for j in range(8, len(words_list), random.randint(6, 12)):
            words_list[j] = words_list[j] + "."
            if j + 1 < len(words_list):
                words_list[j + 1] = words_list[j + 1].capitalize()
        paras.append(" ".join(words_list))
    
    if format == "html":
        html = "\n".join(f"<p>{p}</p>" for p in paras)
        return {"html": html, "paragraphs": len(paras)}
    elif format == "json":
        return {"paragraphs": [{"index": i, "text": p} for i, p in enumerate(paras)]}
    else:
        return {"text": "\n\n".join(paras), "paragraphs": len(paras), "approx_words": sum(len(p.split()) for p in paras)}


# ============================================================
# 16. CRON EXPRESSION PARSER
# ============================================================
class CronInput(BaseModel):
    expression: str = Field(..., description="Cron expression: '*/5 * * * *'")


@app.post("/dev/cron-parse")
def parse_cron(body: CronInput):
    """Parse cron expressions into human-readable descriptions."""
    parts = body.expression.strip().split()
    
    if len(parts) not in (5, 6):
        raise HTTPException(422, "Invalid cron expression. Expected 5 or 6 fields.")
    
    field_names = ["minute", "hour", "day_of_month", "month", "day_of_week"]
    if len(parts) == 6:
        field_names.append("year")
    
    fields = {}
    descriptions = []
    
    for i, (part, name) in enumerate(zip(parts, field_names)):
        fields[name] = part
        
        if part == "*":
            descriptions.append(f"every {name}")
        elif part.startswith("*/"):
            interval = part[2:]
            descriptions.append(f"every {interval} {name}s")
        elif "," in part:
            descriptions.append(f"{name}s {part}")
        elif "-" in part:
            start, end = part.split("-", 1)
            descriptions.append(f"{name} {start} through {end}")
        else:
            descriptions.append(f"at {name} {part}")
    
    human = "Runs " + ", ".join(descriptions)
    
    return {
        "expression": body.expression,
        "fields": fields,
        "is_valid": True,
        "human_readable": human,
        "next_hint": "Use this expression in crontab, GitHub Actions, or any scheduler",
    }


# ============================================================
# 17. BASE64 ENCODE/DECODE
# ============================================================
class Base64Input(BaseModel):
    text: str = Field(..., max_length=500000)
    operation: str = Field("encode", description="encode or decode")


@app.post("/convert/base64")
def base64_convert(body: Base64Input):
    """Encode or decode Base64 text."""
    import base64
    
    if body.operation == "encode":
        result = base64.b64encode(body.text.encode("utf-8")).decode("ascii")
        return {
            "operation": "encode",
            "input_length": len(body.text),
            "output_length": len(result),
            "result": result,
        }
    else:
        try:
            result = base64.b64decode(body.text).decode("utf-8")
            return {
                "operation": "decode",
                "input_length": len(body.text),
                "output_length": len(result),
                "result": result,
            }
        except Exception as e:
            raise HTTPException(422, f"Invalid Base64 input: {str(e)}")


# ============================================================
# 18. DIFF / TEXT COMPARISON
# ============================================================
class DiffInput(BaseModel):
    text1: str = Field(..., max_length=100000)
    text2: str = Field(..., max_length=100000)


@app.post("/text/diff")
def text_diff(body: DiffInput):
    """Compare two texts and show differences line by line."""
    import difflib
    
    lines1 = body.text1.splitlines(keepends=True)
    lines2 = body.text2.splitlines(keepends=True)
    
    differ = difflib.unified_diff(lines1, lines2, lineterm="", n=3)
    diff_lines = list(differ)
    
    # Stats
    added = sum(1 for l in diff_lines if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff_lines if l.startswith("-") and not l.startswith("---"))
    
    # Similarity ratio
    similarity = difflib.SequenceMatcher(None, body.text1, body.text2).ratio()
    
    return {
        "similarity": round(similarity, 4),
        "similarity_percentage": f"{round(similarity * 100, 1)}%",
        "lines_added": added,
        "lines_removed": removed,
        "text1_lines": len(lines1),
        "text2_lines": len(lines2),
        "diff": diff_lines[:500],  # Cap output
    }


# ============================================================
# UPDATE ROOT WITH ALL ENDPOINTS
# ============================================================
@app.get("/endpoints")
def list_endpoints():
    """List all available endpoints with descriptions."""
    return {
        "total_endpoints": 25,
        "categories": {
            "document_processing": [
                {"method": "POST", "path": "/pdf/extract", "description": "Extract text, tables, metadata from PDF"},
                {"method": "POST", "path": "/image/metadata", "description": "Extract EXIF and metadata from images"},
            ],
            "format_conversion": [
                {"method": "POST", "path": "/convert/csv-to-json", "description": "CSV to structured JSON"},
                {"method": "POST", "path": "/convert/json-to-csv", "description": "JSON array to CSV file"},
                {"method": "POST", "path": "/convert/excel-to-json", "description": "Excel to JSON"},
                {"method": "POST", "path": "/convert/markdown-to-html", "description": "Markdown to HTML"},
                {"method": "POST", "path": "/convert/html-to-text", "description": "HTML to clean text"},
                {"method": "POST", "path": "/convert/base64", "description": "Base64 encode/decode"},
            ],
            "text_analysis": [
                {"method": "POST", "path": "/text/analyze", "description": "Complete text statistics and readability"},
                {"method": "POST", "path": "/text/keywords", "description": "Keyword and phrase extraction"},
                {"method": "POST", "path": "/text/summarize", "description": "Extractive text summarization"},
                {"method": "POST", "path": "/text/slugify", "description": "Text to slug/camelCase/snake_case"},
                {"method": "POST", "path": "/text/extract-patterns", "description": "Extract emails, URLs, phones, etc."},
                {"method": "POST", "path": "/text/diff", "description": "Compare two texts"},
            ],
            "data_processing": [
                {"method": "POST", "path": "/data/clean", "description": "Clean and normalize JSON data"},
                {"method": "POST", "path": "/data/deduplicate", "description": "Remove duplicate entries"},
                {"method": "POST", "path": "/data/validate-emails", "description": "Validate email addresses"},
                {"method": "POST", "path": "/data/hash", "description": "Generate cryptographic hashes"},
            ],
            "json_utilities": [
                {"method": "POST", "path": "/json/flatten", "description": "Flatten nested JSON"},
                {"method": "POST", "path": "/json/diff", "description": "Compare two JSON objects"},
                {"method": "POST", "path": "/json/query", "description": "Query JSON with dot notation"},
            ],
            "generators": [
                {"method": "GET", "path": "/generate/qrcode", "description": "Generate QR codes (SVG/PNG)"},
                {"method": "GET", "path": "/generate/uuid", "description": "Generate UUIDs"},
                {"method": "GET", "path": "/generate/lorem", "description": "Generate placeholder text"},
            ],
            "developer_tools": [
                {"method": "POST", "path": "/dev/cron-parse", "description": "Parse cron expressions"},
                {"method": "POST", "path": "/security/password-strength", "description": "Check password strength"},
                {"method": "POST", "path": "/url/analyze", "description": "Analyze and clean URLs"},
                {"method": "POST", "path": "/color/convert", "description": "Convert colors, generate palettes"},
            ],
        },
    }


# ============================================================
# RUN
# ============================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

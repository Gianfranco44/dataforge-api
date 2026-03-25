# ⚡ DataForge API

**Data processing as a service. 25 endpoints. Pay per call.**

Extract data from PDFs, convert formats, analyze text, clean data, validate emails, generate QR codes — all through a single REST API with consistent JSON responses.

## Quick Start

```bash
# Extract tables from a PDF
curl -X POST https://dataforge-api.onrender.com/pdf/extract \
  -F "file=@invoice.pdf"

# Analyze text
curl -X POST https://dataforge-api.onrender.com/text/analyze \
  -H "Content-Type: application/json" \
  -d '{"text": "Your text here..."}'

# Generate a QR code
curl "https://dataforge-api.onrender.com/generate/qrcode?data=https://example.com&format=svg"

# Validate emails
curl -X POST https://dataforge-api.onrender.com/data/validate-emails \
  -H "Content-Type: application/json" \
  -d '{"emails": ["user@gmail.com", "fake@mailinator.com"]}'
```

## Endpoints

### Document Processing
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/pdf/extract` | Extract text, tables, metadata from PDFs |
| POST | `/image/metadata` | Extract EXIF, dimensions, format from images |

### Format Conversion
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/convert/csv-to-json` | CSV to JSON with auto type detection |
| POST | `/convert/json-to-csv` | JSON array to downloadable CSV |
| POST | `/convert/excel-to-json` | Excel (.xlsx) to JSON |
| POST | `/convert/markdown-to-html` | Markdown to clean HTML |
| POST | `/convert/html-to-text` | Strip HTML tags, extract text |
| POST | `/convert/base64` | Base64 encode/decode |

### Text Analysis
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/text/analyze` | Word count, readability, language detection |
| POST | `/text/keywords` | Keyword and phrase extraction |
| POST | `/text/summarize` | Extractive summarization |
| POST | `/text/slugify` | Convert to slug/camelCase/snake_case/etc |
| POST | `/text/extract-patterns` | Extract emails, URLs, phones, IPs, prices |
| POST | `/text/diff` | Compare two texts line by line |

### Data Processing
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/data/clean` | Trim, normalize, remove nulls, strip HTML |
| POST | `/data/deduplicate` | Smart deduplication by key fields |
| POST | `/data/validate-emails` | Format validation + disposable detection |
| POST | `/data/hash` | MD5, SHA1, SHA256, SHA512 hashing |

### JSON Utilities
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/json/flatten` | Flatten nested JSON to dot notation |
| POST | `/json/diff` | Compare two JSON objects |
| POST | `/json/query` | Query with dot notation paths |

### Generators
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/generate/qrcode` | QR codes in SVG or PNG |
| GET | `/generate/uuid` | UUID v1/v4, batch generation |
| GET | `/generate/lorem` | Placeholder text |

### Developer Tools
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/dev/cron-parse` | Parse cron to human-readable |
| POST | `/security/password-strength` | Password analysis and scoring |
| POST | `/url/analyze` | Parse URLs, detect trackers |
| POST | `/color/convert` | Hex/RGB/HSL + palettes + WCAG |

## Interactive Documentation

Once running, visit `/docs` for the full Swagger UI where you can test every endpoint interactively.

## Run Locally

```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

## Deploy

### Render (Free)
Push to GitHub → Connect to Render → Auto-deploys. Config in `render.yaml`.

### Docker
```bash
docker build -t dataforge-api .
docker run -p 8000:8000 dataforge-api
```

### Railway / Fly.io / DigitalOcean
Standard Python deployment. See `requirements.txt` for dependencies.

## Tech Stack

- **Python 3.12** + **FastAPI**
- **pdfplumber** for PDF processing
- **Pandas** + **openpyxl** for Excel
- **Pillow** for image metadata

## License

MIT — do whatever you want with it.

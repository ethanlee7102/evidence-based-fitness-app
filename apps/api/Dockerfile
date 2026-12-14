FROM python:3.11-slim

WORKDIR /app

# System library for opencv-python-headless (pulled in by docling's OCR, ingest only).
# libgl1-mesa-glx (for the removed video feature's full OpenCV) is gone: it no longer
# exists in Debian bookworm, which python:3.11-slim is built on.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Expose port
EXPOSE 8000

# Run the application
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]

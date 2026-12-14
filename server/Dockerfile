FROM python:3.12-slim

# ffmpeg để ghép full.mp4 khi cần
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Dữ liệu (SQLite + các lượt chạy) nằm dưới /app/data để mount volume
ENV STUDIO_HOST=0.0.0.0 \
    STUDIO_PORT=8787 \
    STUDIO_DATA_DIR=/app/data/runs \
    PYTHONUNBUFFERED=1

EXPOSE 8787
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8787"]

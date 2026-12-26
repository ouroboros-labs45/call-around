# For a host that runs containers. Set PUBLIC_HOST, SARVAM_API_KEY and LIVE=1 there. Without a disk, searches are lost when it restarts.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system callaround && install -d -o callaround /state
COPY . .
USER callaround
ENV HOST=0.0.0.0 PORT=8000 STATE_DIR=/state PYTHONDONTWRITEBYTECODE=1
CMD ["python", "server.py"]

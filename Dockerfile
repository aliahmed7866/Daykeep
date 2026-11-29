FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DAYKEEP_DATA_DIR=/data
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY daykeep ./daykeep
RUN useradd --system --uid 10001 --create-home daykeep && mkdir /data && chown daykeep:daykeep /data
USER daykeep
VOLUME /data
EXPOSE 8096
CMD ["python", "-m", "daykeep", "--host", "0.0.0.0", "--port", "8096"]

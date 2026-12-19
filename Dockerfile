FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends libarchive-tools && (cd /tmp && apt-get download tesseract-ocr-eng && dpkg-deb -x tesseract-ocr-eng_*.deb /opt/mdm-ocr && rm tesseract-ocr-eng_*.deb) && rm -rf /var/lib/apt/lists/* && python -m pip install --no-cache-dir --upgrade pip==26.3.1 && python -m pip install --no-cache-dir -r requirements.txt && python -m pip check && python -m pip uninstall -y pip && useradd -m -u 1000 mdm && mkdir -p /data /magazines /comics && chown mdm:mdm /data /magazines /comics
COPY --chown=mdm:mdm app/ /app/
ENV MDM_DATA=/data MDM_STORAGE_ROOT=/magazines RDM_COMICS_ROOT=/comics PYTHONUNBUFFERED=1 TESSDATA_PREFIX=/opt/mdm-ocr/usr/share/tesseract-ocr/5/tessdata
USER mdm
EXPOSE 8080
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8080"]

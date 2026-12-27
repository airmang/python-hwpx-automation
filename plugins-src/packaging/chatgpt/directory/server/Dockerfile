# docker build -t hwpx-text-checks . && docker run -e PUBLIC_HOST=<host> -p 8000:8000 hwpx-text-checks
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HWPX_NO_UPDATE_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --no-create-home --shell /usr/sbin/nologin app
COPY app.py .
USER app
EXPOSE 8000
CMD ["python", "app.py"]

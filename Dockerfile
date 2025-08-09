# syntax=docker/dockerfile:1
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy app code and static files
COPY main.py ./
COPY static/ ./static/

EXPOSE 3000 5000
CMD ["python", "main.py"]

FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --no-compile -r requirements.txt

COPY app.py .

EXPOSE 8080

USER 10001:10001

CMD ["python", "app.py"]

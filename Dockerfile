FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app

COPY devops-task-board/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY devops-task-board/ .

USER 10001:10001
EXPOSE 8080
CMD ["python", "app.py"]

# Pure standard-library project: the only "dependency" is the interpreter, so it is pinned here.
FROM python:3.12.7-slim
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
WORKDIR /app
COPY . .
CMD ["python", "-m", "yubi_bond"]

FROM python:3.11-slim
WORKDIR /stage
COPY src src
ENV CUEYARD_DB=/state/timeline.sqlite PYTHONPATH=/stage/src PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
CMD ["python3", "-m", "cueyard", "serve", "--host", "0.0.0.0"]

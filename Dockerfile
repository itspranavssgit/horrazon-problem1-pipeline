FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY tests ./tests
COPY sql ./sql
COPY sources ./sources
CMD ["python", "-m", "src.pipeline", "--init"]

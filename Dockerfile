FROM docker.io/library/python:3.12-slim AS agent
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends libsndfile1 libglib2.0-0 libportaudio2 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
EXPOSE 7860
CMD ["python", "-m", "app.bot", "-t", "webrtc", "--host", "0.0.0.0", "--port", "7860"]

FROM agent AS verification
COPY harness.py ./
COPY tests ./tests
COPY fixtures ./fixtures
CMD ["python", "-m", "unittest", "discover"]

FROM agent AS runtime

FROM python:3.12-slim
WORKDIR /app
# g++ is only needed if you switch to EXECUTOR=local; Judge0 does the real sandboxing.
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY dsa_debugger ./dsa_debugger
RUN useradd -m app && chown -R app /app
USER app
EXPOSE 8000
CMD ["uvicorn", "dsa_debugger.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home scout
COPY access.py agent.py app.py brief.py sources.py snapshot.json ./
USER scout
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=3)"
CMD ["python","-m","streamlit","run","app.py","--server.headless=true","--server.address=0.0.0.0","--browser.gatherUsageStats=false"]

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app.py test_app.py portfolio.html ./
COPY CareDesk/router.py CareDesk/
COPY CareDesk/caredesk/__init__.py CareDesk/caredesk/rag_engine.py CareDesk/caredesk/
COPY CareDesk/data/clinical_runbooks_16.csv CareDesk/data/
USER 10001
EXPOSE 8000
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--no-access-log"]

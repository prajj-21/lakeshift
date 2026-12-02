FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt requirements-live.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-live.txt
COPY . .
ENV LS_DATA_DIR=/tmp/lakeshift/data LS_REPORT_DIR=/tmp/lakeshift/reports
EXPOSE 8501
CMD ["streamlit", "run", "app/streamlit_app.py", "--server.port=8501", "--server.address=0.0.0.0"]

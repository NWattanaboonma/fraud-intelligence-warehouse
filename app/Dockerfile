FROM python:3.11-slim
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /project/app
EXPOSE 8501
CMD ["streamlit", "run", "dashboard.py"]

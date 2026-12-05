FROM apache/airflow:3.2.2-python3.12

COPY requirements.txt /tmp/delivery-requirements.txt
RUN pip install --no-cache-dir "apache-airflow==3.2.2" -r /tmp/delivery-requirements.txt

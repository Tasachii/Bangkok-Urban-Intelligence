FROM python:3.12-slim

RUN pip install --no-cache-dir "dbt-core==1.12.7" "dbt-postgres==1.9.0"

ENTRYPOINT ["dbt"]

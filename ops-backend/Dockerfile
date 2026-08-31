FROM swr.cn-south-1.myhuaweicloud.com/recovery-pro/python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN pip config set global.index-url https://mirrors.huaweicloud.com/repository/pypi/simple

COPY ops-backend/requirements.txt .
RUN pip install -r requirements.txt

COPY ops-backend/ .

EXPOSE 9091

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9091", "--no-access-log"]

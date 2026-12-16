FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements.txt .
COPY wheels/ /wheels/
RUN pip install --no-index --find-links=/wheels --no-cache-dir --only-binary=:all: -r requirements.txt
COPY reader.py demo.py ./
USER 10001:10001
ENTRYPOINT ["python","-B","-u"]
CMD ["demo.py"]


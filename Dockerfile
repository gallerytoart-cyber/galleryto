FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GALLERYTO_DATA=/data GALLERYTO_MODELS=/opt/galleryto/models
WORKDIR /opt/galleryto
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
COPY scripts ./scripts
COPY docs/licenses ./licenses
COPY LICENSE THIRD_PARTY.md ./
RUN python -m scripts.get_models
RUN groupadd --gid 10001 galleryto && useradd --uid 10001 --gid galleryto --no-create-home galleryto \
    && mkdir /data && chown galleryto:galleryto /data
USER 10001:10001
EXPOSE 8801
CMD ["python", "-m", "app"]

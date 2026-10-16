FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends texlive-latex-base texlive-pictures dvisvgm python3 fonts-lmodern && rm -rf /var/lib/apt/lists/*
COPY render.py /opt/render.py
ENV openin_any=p openout_any=p
USER 65534:65534
ENTRYPOINT ["python3", "/opt/render.py"]

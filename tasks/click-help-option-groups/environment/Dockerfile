FROM python:3.12-slim
# git: the verifier restores test files from history; less: click's pager tests need a real pager.
RUN apt-get update && apt-get install -y --no-install-recommends git less \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /repo
# Depth-1 fetch of the base commit only, then drop the remote: the solver sees no future history.
RUN git init -q . \
 && git remote add origin https://github.com/pallets/click.git \
 && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
 && git checkout -q FETCH_HEAD \
 && git remote remove origin
RUN pip install --no-cache-dir -e . "pytest==9.0.2"
ENV PYTHONDONTWRITEBYTECODE=1

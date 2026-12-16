FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/lexflow/backend
COPY requirements-software.txt requirements-software-native.txt ./
RUN pip install --no-cache-dir -r requirements-software.txt -r requirements-software-native.txt
RUN python -c "import urllib.request,hashlib,pathlib; data=urllib.request.urlopen('https://repo.maven.apache.org/maven2/org/benf/cfr/0.152/cfr-0.152.jar',timeout=40).read(); assert hashlib.sha256(data).hexdigest()=='f686e8f3ded377d7bc87d216a90e9e9512df4156e75b06c655a16648ae8765b2'; p=pathlib.Path('../.local-tools/software-binary/cfr-0.152.jar'); p.parent.mkdir(parents=True); p.write_bytes(data)"
COPY app/services/software_worker.py app/services/software_lineage.py app/services/
COPY app/services/software_p0/flow.py app/services/software_p0/
COPY app/services/software_p1/binary.py app/services/software_p1/
COPY app/services/software_p3/correspondence.py app/services/software_p3/
COPY app/services/software_p7/*.py app/services/software_p7/
USER 65534:65534
ENV HOME=/tmp
ENTRYPOINT ["python","-I","-B","/opt/lexflow/backend/app/services/software_p7/isolation.py"]

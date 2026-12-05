FROM postgres:16-alpine

RUN apk add --no-cache py3-pip py3-psycopg2 py3-psutil py3-yaml su-exec \
    && python3 -m venv --system-site-packages --without-pip /opt/patroni \
    && /opt/patroni/bin/python -m pip install --no-cache-dir 'patroni[etcd3]==4.1.5' \
    && /opt/patroni/bin/patroni --version

COPY patroni.yml /etc/patroni/00-common.yml
COPY patroni-entrypoint.sh /usr/local/bin/patroni-entrypoint.sh

ENTRYPOINT ["sh", "/usr/local/bin/patroni-entrypoint.sh"]

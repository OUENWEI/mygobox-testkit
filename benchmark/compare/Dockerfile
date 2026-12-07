FROM debian:trixie-slim

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends \
      ca-certificates \
      curl \
      libcap2 \
      libseccomp2 \
      libprotobuf32 \
      libnl-3-200 \
      libnl-route-3-200 \
      libstdc++6 \
      procps \
      python3 \
      strace \
      util-linux \
    && rm -rf /var/lib/apt/lists/*

COPY bin/isolate /usr/local/bin/isolate
COPY bin/nsjail /usr/local/bin/nsjail
COPY bin/runprog /usr/local/bin/runprog
COPY bin/go-judge-new /usr/local/bin/go-judge
COPY bin/go-judge-init /usr/local/bin/go-judge-init
COPY bin/mygoboxrun /usr/local/bin/mygoboxrun
COPY bin/seccomp-exec /usr/local/bin/seccomp-exec
COPY bin/securityprobe /usr/local/bin/securityprobe
COPY bin/securityrun /usr/local/bin/securityrun
COPY bin/workload /usr/local/bin/workload
COPY data/io.bin /usr/share/io.bin
COPY config/isolate /usr/local/etc/isolate
COPY config/mount.yaml /opt/mount.yaml
COPY harness/setup_cgroup.sh /harness/setup_cgroup.sh
COPY harness/run_bench.py /harness/run_bench.py
COPY security.py /harness/security.py

RUN chmod 755 /usr/local/bin/isolate /usr/local/bin/nsjail \
      /usr/local/bin/runprog /usr/local/bin/go-judge /usr/local/bin/go-judge-init \
      /usr/local/bin/mygoboxrun /usr/local/bin/seccomp-exec /usr/local/bin/workload \
      /usr/local/bin/securityprobe /usr/local/bin/securityrun \
      /harness/setup_cgroup.sh /harness/run_bench.py

WORKDIR /harness
ENTRYPOINT ["/bin/bash", "-lc"]

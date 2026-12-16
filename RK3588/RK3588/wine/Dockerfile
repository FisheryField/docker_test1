FROM --platform=linux/amd64 debian:trixie-slim AS prep
RUN apt-get update && apt-get install -y --no-install-recommends wine64
ENV HOME=/tmp WINEPREFIX=/tmp/p WINEDEBUG=-all
RUN /usr/lib/wine/wine64 wineboot -i && /usr/lib/wine/wineserver -w && test -f /tmp/p/drive_c/windows/system32/kernel32.dll && tar -C /tmp -cf /prefix.tar p
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends box64 libx11-6 liblzma5 libbsd0 libfontconfig1 libfreetype6 libunwind8 libexpat1 libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=prep /usr/lib/x86_64-linux-gnu/ /usr/lib/x86_64-linux-gnu/
COPY --from=prep /usr/lib/wine/ /usr/lib/wine/
COPY --from=prep /usr/share/wine/ /usr/share/wine/
COPY --from=prep /prefix.tar /
COPY runtime/ /runtime/
COPY app/ /app/
COPY run.sh /run.sh
WORKDIR /app
USER 10001:10001
ENTRYPOINT ["/bin/sh","/run.sh"]

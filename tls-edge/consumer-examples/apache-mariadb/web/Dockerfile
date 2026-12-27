# Apache httpd image for the apache-mariadb stack: the official pinned httpd
# base (versions/oci-images.json, oci.httpd) plus one tiny module,
# mod_forwarded_ssl, so an Apache `.htaccess` that tests %{HTTPS} works unchanged
# behind the TLS-terminating tls-edge (see docs/DESIGN.md).
#
# Both stages use the SAME pinned base; tests/test_project.py asserts the base
# line against the cmru record. The build context is the project root
# (docker build --file web/Dockerfile <project dir>).
FROM httpd:2.4.72-alpine@sha256:5f1037c652aeef1cba075073b478cccb3427c3926acf939f838f3eba33425b34 AS build
# apxs needs the APR headers + a C compiler; the source comes from the project root
# build context (docker build --file web/Dockerfile <project dir>).
COPY web/mod_forwarded_ssl.c /src/mod_forwarded_ssl.c
RUN apk add --no-cache --virtual .build-deps apr-dev apr-util-dev gcc musl-dev \
 && mkdir -p /tmp/mod && cp /src/mod_forwarded_ssl.c /tmp/mod/ \
 && cd /tmp/mod && apxs -c mod_forwarded_ssl.c \
 && mkdir -p /out && cp /tmp/mod/.libs/mod_forwarded_ssl.so /out/mod_forwarded_ssl.so \
 && apk del .build-deps

FROM httpd:2.4.72-alpine@sha256:5f1037c652aeef1cba075073b478cccb3427c3926acf939f838f3eba33425b34
COPY --from=build /out/mod_forwarded_ssl.so /usr/local/lib/apache2/mod_forwarded_ssl.so

# PHP-FPM image for the nginx-mariadb stack: the cmru-resolved official php-fpm
# base (versions/oci-images.json, oci.php-fpm) plus the MySQL PDO driver the
# official image does not bundle. The base tag@digest is asserted against the
# cmru record by tests/test_project.py.
FROM php:8.5.14-fpm-alpine@sha256:5773ad51c021843cfb14c27c52b65ac090eb246ff49e46431379dee1b4cefe9c

RUN apk add --no-cache --virtual .build-deps $PHPIZE_DEPS \
 && docker-php-ext-install -j"$(nproc)" pdo_mysql mysqli \
 && apk del .build-deps

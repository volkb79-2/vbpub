# PHP-FPM image for the nginx-mariadb stack: the cmru-resolved official php-fpm
# base (versions/oci-images.json, oci.php-fpm) plus the MySQL PDO driver the
# official image does not bundle. The base tag@digest is asserted against the
# cmru record by tests/test_project.py.
FROM php:8.5.12-fpm-alpine@sha256:951fb5b1780219b81d5daffa4cebef8e0077c537f3893d9790a5dfcd66ca334d

RUN apk add --no-cache --virtual .build-deps $PHPIZE_DEPS \
 && docker-php-ext-install -j"$(nproc)" pdo_mysql mysqli \
 && apk del .build-deps

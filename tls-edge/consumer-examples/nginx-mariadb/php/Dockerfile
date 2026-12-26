# PHP-FPM image for the nginx-mariadb stack: the cmru-resolved official php-fpm
# base (versions/oci-images.json, oci.php-fpm) plus the MySQL PDO driver, the
# image extensions the relax-profile site needs (gd with freetype/jpeg/webp,
# exif, intl), and the site's production php.ini settings. The base tag@digest
# is asserted against the cmru record by tests/test_project.py.
FROM php:8.5.14-fpm-alpine@sha256:5773ad51c021843cfb14c27c52b65ac090eb246ff49e46431379dee1b4cefe9c

# Runtime shared libraries stay installed: gd needs libpng/libjpeg-turbo/freetype/
# libwebp, intl needs icu-libs. The -dev headers are build-only (.build-deps).
RUN apk add --no-cache libpng libjpeg-turbo freetype libwebp icu-libs \
 && apk add --no-cache --virtual .build-deps $PHPIZE_DEPS libpng-dev libjpeg-turbo-dev freetype-dev libwebp-dev icu-dev \
 && docker-php-ext-configure gd --with-freetype --with-jpeg --with-webp \
 && docker-php-ext-install -j"$(nproc)" pdo_mysql mysqli gd exif intl \
 && apk del .build-deps

COPY php/zz-site.ini /usr/local/etc/php/conf.d/zz-site.ini

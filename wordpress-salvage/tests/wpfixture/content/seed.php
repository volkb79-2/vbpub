<?php

global $wp_rewrite;

function fixture_check($result, $action) {
    if (is_wp_error($result)) {
        WP_CLI::error($action . ': ' . $result->get_error_message());
    }
    if (!$result) {
        WP_CLI::error($action);
    }
    return $result;
}

function fixture_path($url) {
    return wp_parse_url($url, PHP_URL_PATH);
}

function fixture_write($path, $contents) {
    fixture_check(file_put_contents($path, $contents) === strlen($contents), "Cannot write $path");
}

$theme = 'salvage-fixture';
$theme_dir = get_theme_root() . '/' . $theme;
foreach (['style.css', 'functions.php', 'parts/header.html', 'parts/footer.html'] as $file) {
    $target = "$theme_dir/$file";
    fixture_check(wp_mkdir_p(dirname($target)), "Cannot create directory for $target");
    fixture_write($target, file_get_contents(__DIR__ . "/theme/$file"));
}
wp_clean_themes_cache();
if (get_stylesheet() !== $theme) {
    $theme_error = wp_get_theme($theme)->errors();
    if ($theme_error) {
        WP_CLI::error($theme_error->get_error_message());
    }
    switch_theme($theme);
}

// This database belongs to the disposable fixture, including the default sample content.
foreach (wp_get_nav_menus() as $menu) {
    fixture_check(wp_delete_nav_menu($menu), "Cannot delete menu $menu->name");
}
$previous = get_posts([
    'post_type' => ['attachment', 'page', 'post'],
    'post_status' => array_values(get_post_stati()),
    'numberposts' => -1,
]);
foreach ($previous as $item) {
    fixture_check(wp_delete_post($item->ID, true), "Cannot remove post $item->ID");
}
$default_category = (int) get_option('default_category');
foreach (get_terms(['taxonomy' => ['category', 'post_tag'], 'hide_empty' => false]) as $term) {
    if ((int) $term->term_id !== $default_category) {
        fixture_check(wp_delete_term($term->term_id, $term->taxonomy), "Cannot remove term $term->name");
    }
}

update_option('blog_public', 1);
update_option('blogdescription', 'Field notes from a bilingual archive.');
update_option('timezone_string', 'UTC');
update_option('show_on_front', 'posts');
update_option('upload_path', 'wp-content/uploads/wpfixture');
update_option('uploads_use_yearmonth_folders', 0);
$wp_rewrite->set_permalink_structure('/%postname%/');
$wp_rewrite->flush_rules(false);
fixture_write(ABSPATH . '.htaccess', <<<'HTACCESS'
RewriteEngine On
RewriteRule ^index\.php$ - [L]
RewriteCond %{REQUEST_FILENAME} !-f
RewriteCond %{REQUEST_FILENAME} !-d
RewriteRule . /index.php [L]

HTACCESS);

$date = '2024-02-03 10:00:00';
$common = [
    'post_author' => get_current_user_id(),
    'post_status' => 'publish',
    'post_date' => $date,
    'post_date_gmt' => $date,
    'comment_status' => 'closed',
    'ping_status' => 'closed',
];

require_once ABSPATH . 'wp-admin/includes/image.php';
require_once ABSPATH . 'wp-admin/includes/file.php';
require_once ABSPATH . 'wp-admin/includes/media.php';
$media = [];
$upload_dir = wp_upload_dir()['basedir'];
foreach (['harbor-small.png', 'harbor-large.png', 'archive-only.png'] as $filename) {
    // An interrupted sideload can leave a file before its attachment row is saved.
    $target = "$upload_dir/$filename";
    if (is_file($target)) {
        fixture_check(unlink($target), "Cannot replace $target");
    }
    $title = str_replace(['-', '.png'], [' ', ''], ucfirst($filename));
    $id = fixture_check(media_handle_sideload(
        ['name' => $filename, 'tmp_name' => __DIR__ . "/$filename"],
        0,
        $title,
        ['post_date' => $date, 'post_date_gmt' => $date]
    ), "Cannot upload $filename");
    $url = wp_get_attachment_url($id);
    $media[$filename] = ['filename' => $filename, 'path' => fixture_path($url), 'linked' => $filename !== 'archive-only.png'];
}

$small = esc_url($media['harbor-small.png']['path']);
$large = esc_url($media['harbor-large.png']['path']);
$gallery = "<figure><img src=\"$small\" srcset=\"$small 320w, $large 640w\" sizes=\"(max-width: 640px) 100vw, 640px\" alt=\"Harbor at dusk\"><figcaption>Two sizes of the same view.</figcaption></figure>";

// Parents appear before children. Sibling order deliberately differs from insertion order.
$pages = [
    'en' => ['English archive', null, 10, '<p>Welcome to the harbor archive. [icon fa="anchor"]</p>'],
    'about' => ['About the archive', 'en', 20, '<p>Notes from the volunteers who maintain the collection.</p>'],
    'trail' => ['Walking trail', 'about', 5, '<p>Follow the trail from the old lighthouse to the harbor.</p>'],
    'gallery' => ['Harbor gallery', 'en', 10, $gallery],
    'de' => ['Deutsches Archiv', null, 20, '<p>Willkommen im Hafenarchiv. Hier sammeln wir Geschichten aus der Küstenregion.</p>'],
    'ueber-uns' => ['Über uns', 'de', 20, '<p>Wir pflegen die Fotos und Dokumente des Archivs.</p>'],
    'kontakt' => ['Kontakt', 'de', 10, '<p>Schreiben Sie an [antispambot]archiv@example.invalid[/antispambot].</p>'],
    'base-links' => ['Base URL example', null, 30, '<p><a href="gallery/">Gallery URL relative to the HTML base</a></p>'],
    'legacy-query' => ['Legacy query page', null, 40, '<p>The old query URL continues to serve this page directly.</p>'],
    'members' => ['Members notes', null, 50, '<p>Notes omitted from the public discovery fixtures.</p>'],
    'link-mix' => ['Link formats', null, 60, ''],
];
$ids = [];
$page_manifest = [];
$query_path = '';
foreach ($pages as $slug => [$title, $parent, $order, $content]) {
    if ($slug === 'link-mix') {
        $absolute = esc_url(get_permalink($ids['gallery']));
        $query = esc_url($query_path);
        $content = "<p><a href=\"$absolute\">Absolute gallery link</a> <a href=\"/de/kontakt/\">Root-relative contact link</a> <a href=\"../en/about/\">Document-relative about link</a> <a href=\"$query\">Legacy query link</a></p>";
    }
    $id = fixture_check(wp_insert_post(wp_slash($common + [
        'post_type' => 'page',
        'post_name' => $slug,
        'post_title' => $title,
        'post_parent' => $parent === null ? 0 : $ids[$parent],
        'menu_order' => $order,
        'post_content' => $content,
    ]), true), "Cannot insert page $slug");
    $ids[$slug] = $id;
    $page_manifest[] = ['slug' => get_post_field('post_name', $id), 'parent' => $parent, 'menu_order' => $order, 'path' => fixture_path(get_permalink($id))];
    if ($slug === 'legacy-query') {
        $query_path = '/?page_id=' . $id;
    }
}

$categories = ['Field Notes', 'Archive'];
$tags = ['harbor', 'history'];
$category_ids = [];
foreach ($categories as $name) {
    $category_ids[] = fixture_check(wp_insert_term($name, 'category'), "Cannot create category $name")['term_id'];
}
$post = fixture_check(wp_insert_post($common + [
    'post_type' => 'post',
    'post_name' => 'harbor-notebook',
    'post_title' => 'Harbor notebook',
    'post_content' => '<p>The volunteer crew catalogued the first photographs in February.</p>',
    'post_category' => $category_ids,
    'tags_input' => $tags,
], true), 'Cannot insert the fixture post');

$menus = [
    'primary' => ['English Navigation', ['en' => null, 'about' => 'en', 'trail' => 'about', 'gallery' => null, 'link-mix' => null]],
    'footer' => ['Deutsche Navigation', ['de' => null, 'ueber-uns' => null, 'kontakt' => null]],
];
$locations = [];
$menu_manifest = [];
foreach ($menus as $location => [$name, $entries]) {
    $menu = fixture_check(wp_create_nav_menu($name), "Cannot create menu $name");
    $locations[$location] = $menu;
    $items = [];
    foreach ($entries as $slug => $parent) {
        $items[$slug] = fixture_check(wp_update_nav_menu_item($menu, 0, [
            'menu-item-object-id' => $ids[$slug],
            'menu-item-object' => 'page',
            'menu-item-type' => 'post_type',
            'menu-item-parent-id' => $parent === null ? 0 : $items[$parent],
            'menu-item-position' => count($items) + 1,
            'menu-item-status' => 'publish',
        ]), "Cannot add $slug to $name");
    }
    $menu_manifest[] = ['name' => $name, 'location' => $location, 'items' => $entries];
}
set_theme_mod('nav_menu_locations', $locations);
delete_option('theme_switch_menu_locations');

$sitemap_path = '/fixture-sitemap.xml';
$listed = array_map(static function ($slug) use ($ids) {
    return fixture_path(get_permalink($ids[$slug]));
}, ['en', 'gallery', 'de', 'kontakt']);
$xml = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">\n";
foreach ($listed as $path) {
    $xml .= '  <url><loc>' . esc_xml(home_url($path)) . "</loc></url>\n";
}
fixture_write(ABSPATH . ltrim($sitemap_path, '/'), $xml . "</urlset>\n");
$disallow = fixture_path(get_permalink($ids['members']));
fixture_write(ABSPATH . 'robots.txt', "User-agent: *\nDisallow: $disallow\nSitemap: " . home_url($sitemap_path) . "\n");

echo wp_json_encode([
    'base_url' => home_url(),
    'pages' => $page_manifest,
    'menus' => $menu_manifest,
    'media' => array_values($media),
    'posts' => [['slug' => get_post_field('post_name', $post), 'path' => fixture_path(get_permalink($post))]],
    'categories' => $categories,
    'tags' => $tags,
    'robots' => ['path' => '/robots.txt', 'disallow' => $disallow],
    'sitemap' => ['path' => $sitemap_path, 'listed_paths' => $listed],
    'base_href' => ['page' => fixture_path(get_permalink($ids['base-links'])), 'path' => '/en/'],
    'query_permalink' => $query_path,
    'mixed_links' => fixture_path(get_permalink($ids['link-mix'])),
], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR) . "\n";

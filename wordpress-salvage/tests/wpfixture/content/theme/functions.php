<?php

add_shortcode('icon', static function ($atts) {
    $args = shortcode_atts(['fa' => 'compass'], $atts);
    return '<span class="fixture-icon" data-icon="' . esc_attr($args['fa']) . '">✦</span>';
});

add_shortcode('antispambot', static function ($atts, $value = '') {
    // Alternate decimal character references so the HTML is stable across requests.
    $email = sanitize_email($value);
    $encoded = '';
    foreach (str_split($email) as $index => $char) {
        $encoded .= $index % 2 === 0 ? '&#' . ord($char) . ';' : esc_html($char);
    }
    return '<span class="fixture-contact">' . $encoded . '</span>';
});

add_action('after_setup_theme', static function () {
    register_nav_menus(['primary' => 'Primary', 'footer' => 'Footer']);
});

add_action('init', static function () {
    register_block_type('wpfixture/menu', [
        'attributes' => ['location' => ['type' => 'string']],
        'render_callback' => static function ($attributes) {
            return wp_nav_menu([
                'theme_location' => $attributes['location'],
                'fallback_cb' => false,
                'container' => 'nav',
                'container_aria_label' => ucfirst($attributes['location']),
                'echo' => false,
            ]) ?: '';
        },
    ]);
});

add_action('wp_head', static function () {
    if (is_page('base-links')) {
        echo '<base href="' . esc_url(home_url('/en/')) . '">' . "\n";
    }
}, 0);

add_filter('redirect_canonical', static function ($redirect) {
    return isset($_GET['page_id']) && is_page('legacy-query') ? false : $redirect;
});

add_filter('wp_sitemaps_enabled', '__return_false');
add_filter('pre_wp_mail', '__return_true');

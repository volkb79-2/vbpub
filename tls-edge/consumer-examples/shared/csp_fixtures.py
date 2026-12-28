#!/usr/bin/env python3
"""Shared derived-CSP fixture table for both consumer-example test suites.

This module is tests-only data: it is imported by
``apache-mariadb/tests/test_project.py`` and
``nginx-mariadb/tests/test_project.py`` (via ``tls-edge/consumer-examples/shared``)
so both scanners are checked against the exact same contract table. It is NOT
vendored into a stack's ``hooks/`` directory and is not shipped.

Edit a row here and both suites pick it up; every row must derive the same
policy from both stacks' hooks.
"""
from __future__ import annotations

R3_CSP_TAIL = (
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)


def csp(*segments: str) -> str:
    """Render the expected policy for ``segments`` with ``default-src`` and the tail."""
    return "; ".join(("default-src 'self'", *segments, R3_CSP_TAIL))


QUOTE_AWARE_CSP_FIXTURES = (
    # 1 quoted '>' before type must not turn a data block into JS (parent: RED apache .html, both .php)
    ("html1", "index.html", '<script data-note="a > b" type="text/template"><img src="https://x.example.test/a.png"></script>', csp()),
    ("php1", "index.php", '<script data-note="a > b" type="text/template"><img src="https://x.example.test/a.png"></script>', csp()),
    # 2 style/import inside a data block contributes nothing (parent: RED apache .html, both .php)
    ("html2", "index.html", '<script data-note="a > b" type="text/template"><style>@import url(https://x.example.test/a.css);</style></script>', csp()),
    ("php2", "index.php", '<script data-note="a > b" type="text/template"><style>@import url(https://x.example.test/a.css);</style></script>', csp()),
    # 3 quoted '>' before src keeps the src origin and suppresses fallback inline (parent: RED apache .html, both .php)
    ("html3", "index.html", '<script data-note="a > b" src="https://cdn.example.test/a.js"></script>', csp("script-src 'self' https://cdn.example.test")),
    ("php3", "index.php", '<script data-note="a > b" src="https://cdn.example.test/a.js"></script>', csp("script-src 'self' https://cdn.example.test")),
    # 4 quoted '>' before type=text/javascript still classifies the JS body; parent: GUARD
    ("html4", "index.html", '<script data-note="a > b" type="text/javascript">fetch("https://js.example.test/a")</script>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://js.example.test")),
    ("php4", "index.php", '<script data-note="a > b" type="text/javascript">fetch("https://js.example.test/a")</script>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://js.example.test")),
    # 5 quoted '>' in a style tag; parent: GUARD
    ("html5", "index.html", '<style data-note="a > b">@import url(https://s.example.test/x.css);</style>', csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    ("php5", "index.php", '<style data-note="a > b">@import url(https://s.example.test/x.css);</style>', csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    # 6 a <script> literal inside a quoted attribute is not a tag (parent: RED apache .html, both .php)
    ("html6", "index.html", '<div title="<script>"></div><style>@import url(https://s.example.test/x.css);</style>', csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    ("php6", "index.php", '<div title="<script>"></div><style>@import url(https://s.example.test/x.css);</style>', csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    # 7 an <img> literal inside a quoted attribute is not a tag (parent: RED apache .html and .php; nginx .php GUARD)
    ("html7", "index.html", '<div data-x="<img src=\'https://a.example.test/x.png\'>"></div>', csp()),
    ("php7", "index.php", '<div data-x="<img src=\'https://a.example.test/x.png\'>"></div>', csp()),
    # 8 comments and CDATA are inactive (parent: RED apache .html and both .php)
    ("html8", "index.html", '<!-- <img src="https://c.example.test/a.png"> --><![CDATA[<img src="https://c.example.test/a.png">]]>', csp()),
    ("php8", "index.php", '<?php ?><!-- <img src="https://c.example.test/a.png"> -->', csp()),
    ("php8cdata", "index.php", '<![CDATA[<img src="https://c.example.test/a.png">]]>', csp()),
    # 9 a <style> block inside a comment is inactive (parent: RED apache .html and both .php)
    ("html9", "index.html", '<!-- <style>@import url(https://c.example.test/x.css);</style> -->', csp()),
    ("php9", "index.php", '<?php ?><!-- <style>@import url(https://c.example.test/x.css);</style> -->', csp()),
    # 10 prose fetch() in html is not API code; parent: RED apache .html
    ("html10", "index.html", '<p>fetch("https://t.example.test/api")</p>', csp()),
    # 11 unclosed non-JS data block to EOF contributes nothing; parent: RED apache .html
    ("html11", "index.html", '<script data-note="a > b" type="text/template">unclosed to EOF', csp()),
    # 12 unclosed inline JS script runs to EOF and is classified (parent: RED nginx .html; both .php GUARD)
    ("html12", "index.html", '<script>fetch("https://x.example.test/a")', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://x.example.test")),
    ("php12", "index.php", '<script>fetch("https://x.example.test/a")', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://x.example.test")),
    # 13 unclosed style runs to EOF and is classified uniformly (parent: RED both .html and apache .php; nginx .php GUARD)
    ("html13", "index.html", '<style>@import url(https://s.example.test/x.css);', csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    ("php13", "index.php", '<style>@import url(https://s.example.test/x.css);', csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    # 14 boolean src counts as present so fallback() adds no unsafe-inline (parent: RED apache .html, both .php)
    ("html14", "index.html", '<script src>fallback()</script>', csp()),
    ("php14", "index.php", '<script src>fallback()</script>', csp()),
    # 15 existing guard rows; parent: GUARD
    ("html15a", "index.html", '<script src="https://cdn.example.test/a.js">fallback()</script>', csp("script-src 'self' https://cdn.example.test")),
    ("html15b", "index.html", '<script>inline()</script>', csp("script-src 'self' 'unsafe-inline'")),
    ("html15c", "index.html", '<script>var tpl = \'<video src="https://jstag.example.test/noext">\';</script>', csp("script-src 'self' 'unsafe-inline'")),
    ("html15d", "index.html", '<template><img src="https://tpl.example.test/a.png"></template>', csp("img-src 'self' https://tpl.example.test")),
    # 16 quoted ')' inside a CSS URL; parent: RED nginx .css
    ("css16", "site.css", '@import url("https://st.example.test/a)b.css");\nbody{background:url("https://st.example.test/a)b.png")}', csp("style-src 'self' https://st.example.test", "img-src 'self' https://st.example.test")),
    # 18 onclick fetch(): inline handler fetch() is scanned as JS in both .html and .php (parent: RED both for html18; php18 GUARD)
    ("html18", "index.html", '<button onclick="fetch(\'https://oc.example.test/x\')">b</button>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://oc.example.test")),
    ("php18", "index.php", '<button onclick="fetch(\'https://oc.example.test/x\')">b</button>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://oc.example.test")),
    # tokenizer pinning: <script/> is raw-text (/> does not self-close), duplicate attrs first wins,
    # unquoted '<' followed by a letter makes the tag unprovable and later tags stay scannable
    # <script/> is raw-text, not self-closing (parent: RED nginx .html)
    ("html_selfclose", "index.html", '<script/>fetch("https://sc.example.test/a")</script>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://sc.example.test")),
    # duplicate attributes: first wins (parent: RED both .html)
    ("html_dup_attr", "index.html", '<script type="text/javascript" type="text/template">fetch("https://dup.example.test/a")</script>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://dup.example.test")),
    # duplicate attributes: first src wins (parent: RED both .html)
    ("html_dup_src", "index.html", '<img src="https://first.example.test/a.png" src="https://second.example.test/b.png">', csp("img-src 'self' https://first.example.test")),
    ("html_unquoted_lt", "index.html", '<div foo=<img src="https://after.example.test/a.png">', csp("img-src 'self' https://after.example.test")),
    # 19 PHP string escapes are normalised before scanning .php (parent: rows 1-3 nginx RED/apache GUARD; rows 4-7 RED both)
    ("php_esc_img", "index.php", r'<?php echo "<img src=\"https://a.example.test/x.png\">"; ?>', csp("img-src 'self' https://a.example.test")),
    ("php_esc_script_src", "index.php", r'<?php echo "<script src=\"https://a.example.test/x.js\"></script>"; ?>', csp("script-src 'self' https://a.example.test")),
    ("php_esc_iframe", "index.php", r'<?php echo "<iframe src=\"https://a.example.test/x\"></iframe>"; ?>', csp("frame-src 'self' https://a.example.test")),
    ("php_esc_link", "index.php", r'<?php echo "<link rel=\"stylesheet\" href=\"https://a.example.test/x.css\">"; ?>', csp("style-src 'self' https://a.example.test")),
    ("php_esc_meta", "index.php", r'<?php echo "<meta property=\"og:image\" content=\"https://a.example.test/x.png\">"; ?>', csp("img-src 'self' https://a.example.test")),
    ("php_esc_js_href", "index.php", r'<?php echo "<a href=\"javascript:alert(1)\">x</a>"; ?>', csp("script-src 'self' 'unsafe-inline'")),
    ("php_esc_js_script", "index.php", r'<?php echo "<script type=\"text/javascript\">fetch(\"https://a.example.test/api\")</script>"; ?>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://a.example.test")),
    # PHP single-quoted markup guard (parent: GUARD)
    ("php_single_quote", "index.php", '<?php echo \'<img src="https://s.example.test/x.png">\'; ?>', csp("img-src 'self' https://s.example.test")),
    # 20 data: tokens inside inactive spans do not count (parent: RED both for all seven witness rows)
    ("html_data_comment", "index.html", "<!-- data:image/png;base64,AAAA -->", csp()),
    ("html_data_cdata", "index.html", "<![CDATA[data:image/png;base64,AAAA]]>", csp()),
    ("html_data_template", "index.html", '<script type="text/template">data:image/png;base64,AAAA</script>', csp()),
    ("php_data_template", "index.php", '<script type="text/template">data:image/png;base64,AAAA</script>', csp()),
    ("php_data_comment", "index.php", "<?php ?><!-- data:image/png;base64,AAAA -->", csp()),
    ("html_data_font_comment", "index.html", "<!-- data:font/woff2;base64,AAAA -->", csp()),
    ("html_data_font_template", "index.html", '<script type="text/template">data:font/woff2;base64,AAAA</script>', csp()),
    # active data: content guards (parent: GUARD)
    ("html_data_img_attr", "index.html", '<img src="data:image/png;base64,AAAA">', csp("img-src 'self' data:")),
    ("html_data_img_script", "index.html", '<script>var u=`data:image/jpeg;base64,AAAA`</script>', csp("script-src 'self' 'unsafe-inline'", "img-src 'self' data:")),
    ("html_data_font_style", "index.html", '<style>@font-face{src:url("data:font/woff2;base64,AAAA")}</style>', csp("style-src 'self' 'unsafe-inline'", "font-src 'self' data:")),
    ("css_data_img", "site.css", 'body{background:url("data:image/png;base64,AAAA")}', csp("img-src 'self' data:")),
    ("php_data_img", "index.php", '<?php echo \'<img src="data:image/png;base64,AAAA">\'; ?>', csp("img-src 'self' data:")),
    # 21 inline on* handlers and javascript: links are scanned as JS code (parent: RED both for these two witnesses)
    ("html_on_lit", "index.html", '<button onclick="img.src=\'https://rt.example.test/a.png\'">b</button>', csp("script-src 'self' 'unsafe-inline'", "img-src 'self' https://rt.example.test")),
    ("html_js_href", "index.html", '<a href="javascript:navigator.sendBeacon(\'https://sb.example.test/x\')">x</a>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://sb.example.test")),
    # inline-handler guards (parent: GUARD)
    ("html_js_void", "index.html", '<a href="javascript:void(0)">x</a>', csp("script-src 'self' 'unsafe-inline'")),
    ("html_on_alert", "index.html", '<button onclick="alert(\'hi\')">b</button>', csp("script-src 'self' 'unsafe-inline'")),
    ("html_on_comment", "index.html", '<!-- <button onclick="fetch(\'https://nc.example.test/x\')">b</button> -->', csp()),
    ("html_on_template", "index.html", '<script type="text/template"><button onclick="fetch(\'https://nd.example.test/x\')">b</button></script>', csp()),
    # 22 unified URL extraction/trimming and origin normalisation (parent: RED as annotated; guards below GUARD)
    ("html_src_multi", "index.html", '<img src="x https://a.example.test/x.png y">', csp("img-src 'self' https://a.example.test")),
    ("html_iframe_nested", "index.html", '<iframe src="<img src=\'https://z.example.test/a.png\'>">', csp("frame-src 'self' https://z.example.test")),
    ("html_css_url_code", "index.html", '<script>a{background:url(https://c.example.test/x.png)}</script>', csp("script-src 'self' 'unsafe-inline'", "img-src 'self' https://c.example.test")),
    ("html_ipv6_src", "index.html", '<img src="https://[2001:db8::1]/a.png">', csp()),
    # origin-normalisation guards (parent: GUARD)
    ("html_port_443", "index.html", '<img src="https://a.example.test:443/x.png">', csp("img-src 'self' https://a.example.test")),
    ("html_port_8443", "index.html", '<img src="https://a.example.test:8443/x.png">', csp("img-src 'self' https://a.example.test:8443")),
    ("html_http_port_80", "index.html", '<img src="http://plain.example.test:80/x.png">', csp("img-src 'self' http://plain.example.test")),
    ("html_proto_rel", "index.html", '<img src="//proto.example.test/x.png">', csp("img-src 'self' https://proto.example.test")),
    ("html_fetch_port", "index.html", '<script>fetch("https://api.example.test:8443/x")</script>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://api.example.test:8443")),
    ("html_query_paren", "index.html", '<img src="https://a.example.test/a.png?x=(1)">', csp("img-src 'self' https://a.example.test")),
    # 23 HTML5 raw-text end tags allow '/' before '>' (parent: RED both)
    ("html_end_slash", "index.html", '<script>var x=1;</script/><style>body{color:red}</style>', csp("script-src 'self' 'unsafe-inline'", "style-src 'self' 'unsafe-inline'")),
    # 24 CSS ws:// and wss:// url() also record connect-src in both stacks (round-5 finding 3)
    ("css_ws_url", "site.css", 'a{background:url("ws://a.example.test/x.png")}', csp("img-src 'self' ws://a.example.test", "connect-src 'self' ws://a.example.test")),
    ("css_wss_url", "site.css", 'a{background:url("wss://a.example.test/x.png")}', csp("img-src 'self' wss://a.example.test", "connect-src 'self' wss://a.example.test")),
    ("css_https_url_guard", "site.css", 'a{background:url("https://a.example.test/x.png")}', csp("img-src 'self' https://a.example.test")),
    # 25 URL scheme needs a left word boundary: xwss:// and xhttps:// are not URLs (round-5 finding 4)
    ("html_xwss", "index.html", '<script>var x="xwss://a.example.test/s"</script>', csp("script-src 'self' 'unsafe-inline'")),
    ("js_xwss", "app.js", 'var x="xwss://a.example.test/s";', csp()),
    ("onclick_xwss", "index.html", '<button onclick="fetch(\'xwss://a.example.test/s\')">b</button>', csp("script-src 'self' 'unsafe-inline'")),
    ("jshref_xwss", "index.html", '<a href="javascript:const u=\'xwss://a.example.test/s\'">x</a>', csp("script-src 'self' 'unsafe-inline'")),
    ("html_xhttps", "index.html", '<script>var x="xhttps://a.example.test/s"</script>', csp("script-src 'self' 'unsafe-inline'")),
    ("js_xhttps", "app.js", 'var x="xhttps://a.example.test/s";', csp()),
    # positive boundary guard: a real wss:// literal still records connect-src
    ("wss_guard", "index.html", '<script>var x="wss://a.example.test/s"</script>', csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' wss://a.example.test")),
)

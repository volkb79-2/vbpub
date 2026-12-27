/* mod_forwarded_ssl -- honour X-Forwarded-Proto: https from the TLS-terminating
 * front proxy so the site .htaccess RewriteCond %{HTTPS} works behind the edge. */
#include "ap_config.h"
#include "httpd.h"
#include "http_config.h"
#include "http_log.h"
#include "http_protocol.h"
#include "http_request.h"
#include "http_ssl.h"
#include "apr_tables.h"
#include "apr_strings.h"

module AP_MODULE_DECLARE_DATA forwarded_ssl_module;

#define XFP_NOTE "forwarded-ssl"

static int xfp_post_read_request(request_rec *r)
{
    const char *proto;
    if (!r || !r->connection || !r->connection->notes) {
        return DECLINED;
    }
    proto = apr_table_get(r->headers_in, "X-Forwarded-Proto");
    if (proto && !apr_strnatcasecmp(proto, "https")) {
        apr_table_setn(r->connection->notes, XFP_NOTE, "1");
    }
    return DECLINED;
}

static int xfp_ssl_is_ssl(conn_rec *c)
{
    if (c && c->notes && apr_table_get(c->notes, XFP_NOTE)) {
        return OK;
    }
    return DECLINED;
}

static void xfp_register_hooks(apr_pool_t *p)
{
    ap_hook_post_read_request(xfp_post_read_request, NULL, NULL, APR_HOOK_FIRST);
    ap_hook_ssl_conn_is_ssl(xfp_ssl_is_ssl, NULL, NULL, APR_HOOK_FIRST);
}

AP_MODULE_DECLARE_DATA module forwarded_ssl_module = {
    STANDARD20_MODULE_STUFF,
    NULL, NULL, NULL, NULL, NULL, xfp_register_hooks
};

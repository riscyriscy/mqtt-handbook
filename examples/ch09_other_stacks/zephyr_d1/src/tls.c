/* tls.c: TLS for the Zephyr d1 client. The CA certificate that signed the broker's
 * certificate, and the certificate and key of the device, are built into the image from
 * the PEM files in D1_CERT_DIR. */
#include <zephyr/kernel.h>
#include <zephyr/net/mqtt.h>
#include <zephyr/net/socket.h>
#include <zephyr/net/tls_credentials.h>

#define D1_TAG 1                        /* the sec tag under which the three are registered */

static const unsigned char ca_pem[] = {
#include "ca.inc"
    0 };                                /* PEM ends with a NUL, which its size counts */
static const unsigned char crt_pem[] = {
#include "d1_crt.inc"
    0 };
static const unsigned char key_pem[] = {
#include "d1_key.inc"
    0 };
static const sec_tag_t tags[] = { D1_TAG };

void d1_tls_setup(struct mqtt_client *client)
{
    static bool added;
    struct mqtt_sec_config *cfg = &client->transport.tls.config;

    if (!added) {
        int r = tls_credential_add(D1_TAG, TLS_CREDENTIAL_CA_CERTIFICATE,
                                   ca_pem, sizeof ca_pem);
        if (r == 0) r = tls_credential_add(D1_TAG, TLS_CREDENTIAL_PUBLIC_CERTIFICATE,
                                           crt_pem, sizeof crt_pem);
        if (r == 0) r = tls_credential_add(D1_TAG, TLS_CREDENTIAL_PRIVATE_KEY,
                                           key_pem, sizeof key_pem);
        if (r != 0) { printk("credentials not added: %d\n", r); return; }
        added = true;
    }
    client->transport.type = MQTT_TRANSPORT_SECURE;
    cfg->peer_verify   = ZSOCK_TLS_PEER_VERIFY_REQUIRED;
    cfg->sec_tag_list  = tags;
    cfg->sec_tag_count = ARRAY_SIZE(tags);
    cfg->hostname      = "localhost";   /* checked against the certificate, sent as SNI */
}

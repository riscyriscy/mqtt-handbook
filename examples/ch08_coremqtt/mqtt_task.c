/* mqtt_task.c: coreMQTT v5.0.2 on FreeRTOS.
 * One task owns the MQTT context; other tasks hand it readings through a queue. */
#include <stdio.h>
#include <string.h>
#include "FreeRTOS.h"
#include "task.h"
#include "queue.h"
#include "core_mqtt.h"

#define CLIENT_ID     "d1"
#ifndef KEEPALIVE_S
#define KEEPALIVE_S   30U
#endif
#define NET_BUF_SIZE  1024U
#define PROP_BUF_SIZE 256U
#define MAX_INFLIGHT  4U

/* Platform transport: wraps your TCP or TLS socket. recv MUST be non-blocking:
 * return 0 when nothing is waiting, <0 on error or disconnect. */
struct NetworkContext { int fd; };           /* the transport defines this type */
int32_t transport_send(NetworkContext_t *ctx, const void *buf, size_t n);
int32_t transport_recv(NetworkContext_t *ctx, void *buf, size_t n);
int     transport_connect(NetworkContext_t *ctx);
void    transport_disconnect(NetworkContext_t *ctx);

typedef struct { char text[48]; } Reading_t;
QueueHandle_t readings;                         /* sensor tasks: xQueueSend(readings, ...) */

static uint8_t          netBuf[NET_BUF_SIZE];
static uint8_t          ackProps[PROP_BUF_SIZE];
static MQTTPubAckInfo_t outRecords[MAX_INFLIGHT];   /* our QoS 1 publishes awaiting PUBACK */
static MQTTPubAckInfo_t inRecords[MAX_INFLIGHT];    /* broker's QoS 1 publishes we are acking */
static MQTTContext_t    mqtt;
static NetworkContext_t net;

/* Copies of the QoS 1 publishes that have no PUBACK yet. When a session resumes, the library sends them again. */
#define STORE_BYTES 192U
static struct { uint32_t handle; size_t len; uint8_t bytes[STORE_BYTES]; } store[MAX_INFLIGHT];

static bool storePacket(MQTTContext_t *c, uint32_t handle, MQTTVec_t *vec)
{
    size_t n = 0;
    (void)c;
    if (MQTT_GetBytesInMQTTVec(vec, &n) != MQTTSuccess || n > STORE_BYTES) return false;
    for (size_t i = 0; i < MAX_INFLIGHT; i++) {
        if (store[i].len == 0) {
            MQTT_SerializeMQTTVec(store[i].bytes, vec);
            store[i].handle = handle; store[i].len = n;
            return true;
        }
    }
    return false;
}

static bool retrievePacket(MQTTContext_t *c, uint32_t handle, uint8_t **bytes, size_t *len)
{
    (void)c;
    for (size_t i = 0; i < MAX_INFLIGHT; i++) {
        if (store[i].len != 0 && store[i].handle == handle) {
            *bytes = store[i].bytes; *len = store[i].len;
            return true;
        }
    }
    return false;
}

static void clearPacket(MQTTContext_t *c, uint32_t handle)
{
    (void)c;
    for (size_t i = 0; i < MAX_INFLIGHT; i++)
        if (store[i].handle == handle) store[i].len = 0;
}

/* Request/response state captured in the callback, answered from the task loop. */
static char          respTopic[64];
static size_t        respTopicLen;
static uint8_t       corrData[32];
static size_t        corrLen;
static volatile bool replyPending;
static volatile bool serverClosed;

static uint32_t nowMs(void) { return (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS); }

static void captureRequestProps(MQTTPropBuilder_t *props)
{
    size_t idx = 0;
    uint8_t type;

    while (props != NULL && MQTT_GetNextPropertyType(props, &idx, &type) == MQTTSuccess) {
        const char *p; size_t n;
        if (type == MQTT_RESPONSE_TOPIC_ID) {
            if (MQTTPropGet_ResponseTopic(props, &idx, &p, &n) != MQTTSuccess) break;
            if (n < sizeof respTopic) { memcpy(respTopic, p, n); respTopicLen = n; }
        } else if (type == MQTT_CORRELATION_DATA_ID) {
            if (MQTTPropGet_CorrelationData(props, &idx, &p, &n) != MQTTSuccess) break;
            if (n <= sizeof corrData) { memcpy(corrData, p, n); corrLen = n; }
        } else if (MQTT_SkipNextProperty(props, &idx) != MQTTSuccess) {
            break;                                   /* must advance, or the loop never ends */
        }
    }
}

static bool onEvent(MQTTContext_t *c, MQTTPacketInfo_t *pkt, MQTTDeserializedInfo_t *info,
                    MQTTSuccessFailReasonCode_t *pReason, MQTTPropBuilder_t *pSend,
                    MQTTPropBuilder_t *pGet)
{
    (void)c; (void)pSend;
    uint8_t type = pkt->type & 0xF0U;

    if (type == MQTT_PACKET_TYPE_PUBLISH) {
        const MQTTPublishInfo_t *p = info->pPublishInfo;
        printf("cmd on %.*s: %.*s\n", (int)p->topicNameLength, p->pTopicName,
               (int)p->payloadLength, (const char *)p->pPayload);
        respTopicLen = 0; corrLen = 0;
        captureRequestProps(pGet);
        replyPending = (respTopicLen > 0);
    } else if (type == MQTT_PACKET_TYPE_SUBACK || type == MQTT_PACKET_TYPE_PUBACK) {
        const MQTTReasonCodeInfo_t *rc = info->pReasonCode;
        for (size_t i = 0; rc != NULL && i < rc->reasonCodeLength; i++) {
            if (rc->reasonCode[i] >= 0x80U) {        /* 0x80 and above are failures */
                printf("%s refused: reason 0x%02X\n",
                       type == MQTT_PACKET_TYPE_SUBACK ? "SUBSCRIBE" : "PUBLISH", rc->reasonCode[i]);
            }
        }
    } else if (type == MQTT_PACKET_TYPE_DISCONNECT) {
        const char *why = NULL; size_t n = 0, idx = 0; uint8_t pt;
        if (pGet != NULL && MQTT_GetNextPropertyType(pGet, &idx, &pt) == MQTTSuccess &&
            pt == MQTT_REASON_STRING_ID) {
            (void)MQTTPropGet_ReasonString(pGet, &idx, &why, &n);
        }
        printf("server closed: reason 0x%02X %.*s\n", pReason ? (unsigned)*pReason : 0U, (int)n, why ? why : "");
        serverClosed = true;
    }
    return true;
}

static MQTTStatus_t startSession(void)
{
    MQTTStatus_t s;
    bool present = false;
    uint8_t cbuf[PROP_BUF_SIZE], wbuf[64];
    MQTTPropBuilder_t cprops, wprops;
    MQTTFixedBuffer_t fb = { .pBuffer = netBuf, .size = sizeof netBuf };
    TransportInterface_t tr = { .send = transport_send, .recv = transport_recv,
                                .writev = NULL, .pNetworkContext = &net };
    MQTTConnectInfo_t ci = { .cleanSession = false,      /* keep the session and its queued commands */ .keepAliveSeconds = KEEPALIVE_S,
                             .pClientIdentifier = CLIENT_ID,
                             .clientIdentifierLength = sizeof CLIENT_ID - 1U };
    MQTTPublishInfo_t will = { .qos = MQTTQoS1, .retain = true,
                               .pTopicName = "dev/d1/status", .topicNameLength = 13,
                               .pPayload = "offline", .payloadLength = 7 };
    MQTTSubscribeInfo_t sub = { .qos = MQTTQoS1, .pTopicFilter = "dev/d1/cmd",
                                .topicFilterLength = 10, .noLocalOption = true,
                                .retainAsPublishedOption = false,
                                .retainHandlingOption = retainDoNotSendonSub };   /* never run a stored command */
    uint16_t nextId = mqtt.nextPacketId;            /* the records outlive the context: keep counting */

    memset(&mqtt, 0, sizeof mqtt);
    s = MQTT_Init(&mqtt, &tr, nowMs, onEvent, &fb);
    if (s == MQTTSuccess)
        s = MQTT_InitStatefulQoS(&mqtt, outRecords, MAX_INFLIGHT, inRecords, MAX_INFLIGHT,
                                 ackProps, sizeof ackProps);
    if (s == MQTTSuccess)
        s = MQTT_InitRetransmits(&mqtt, storePacket, retrievePacket, clearPacket);
    if (s != MQTTSuccess) return s;
    if (nextId != 0) mqtt.nextPacketId = nextId;

    /* CONNECT properties: tell the broker our limits so it cannot overrun the RAM we have. */
    (void)MQTTPropertyBuilder_Init(&cprops, cbuf, sizeof cbuf);
    (void)MQTTPropAdd_SessionExpiry(&cprops, 300, MQTT_PROP_VALIDATE_CONNECT);
    (void)MQTTPropAdd_ReceiveMax(&cprops, MAX_INFLIGHT, MQTT_PROP_VALIDATE_CONNECT);
    (void)MQTTPropAdd_MaxPacketSize(&cprops, NET_BUF_SIZE, MQTT_PROP_VALIDATE_CONNECT);
    /* Will properties: hold the will for 10 s so a quick reconnect does not flap presence. */
    (void)MQTTPropertyBuilder_Init(&wprops, wbuf, sizeof wbuf);
    (void)MQTTPropAdd_WillDelayInterval(&wprops, 10, MQTT_PROP_NO_VALIDATE);

    s = MQTT_Connect(&mqtt, &ci, &will, 5000, &present, &cprops, &wprops);
    if (s == MQTTSuccess)
        s = MQTT_Subscribe(&mqtt, &sub, 1, MQTT_GetPacketId(&mqtt), NULL);
    return s;
}

static MQTTStatus_t publishReading(const Reading_t *r, uint16_t id)
{
    uint8_t buf[96];
    MQTTPropBuilder_t pb;
    MQTTPublishInfo_t p = { .qos = MQTTQoS1, .pTopicName = "dev/d1/telemetry",
                            .topicNameLength = 16, .pPayload = r->text,
                            .payloadLength = strlen(r->text) };

    (void)MQTTPropertyBuilder_Init(&pb, buf, sizeof buf);
    (void)MQTTPropAdd_PayloadFormat(&pb, true, MQTT_PROP_VALIDATE_PUBLISH);
    (void)MQTTPropAdd_ContentType(&pb, "application/json", 16, MQTT_PROP_VALIDATE_PUBLISH);
    (void)MQTTPropAdd_MessageExpiry(&pb, 60, MQTT_PROP_VALIDATE_PUBLISH);   /* stale readings die */
    return MQTT_Publish(&mqtt, &p, id, &pb);
}

static MQTTStatus_t announce(void)
{
    MQTTPublishInfo_t p = { .qos = MQTTQoS1, .retain = true,
                            .pTopicName = "dev/d1/status", .topicNameLength = 13,
                            .pPayload = "online", .payloadLength = 6 };
    return MQTT_Publish(&mqtt, &p, MQTT_GetPacketId(&mqtt), NULL);
}

static MQTTStatus_t sendReply(void)
{
    uint8_t buf[64];
    MQTTPropBuilder_t pb;
    MQTTPublishInfo_t p = { .qos = MQTTQoS1, .pTopicName = respTopic,
                            .topicNameLength = respTopicLen,
                            .pPayload = "{\"ok\":true}", .payloadLength = 11 };

    (void)MQTTPropertyBuilder_Init(&pb, buf, sizeof buf);
    if (corrLen > 0)
        (void)MQTTPropAdd_CorrelationData(&pb, corrData, corrLen, MQTT_PROP_VALIDATE_PUBLISH);
    return MQTT_Publish(&mqtt, &p, MQTT_GetPacketId(&mqtt), &pb);
}

static MQTTStatus_t runSession(void)
{
    static Reading_t cur;                           /* a reading taken from the queue and not yet accepted */
    static uint16_t  curId;                         /* its packet identifier, taken once */
    static bool have;
    bool online = false;

    serverClosed = false;
    for (;;) {
        if (!online) {                              /* waits for a free record after a resumed session */
            MQTTStatus_t s = announce();
            if (s == MQTTSuccess) online = true;
            else if (s != MQTTNoMemory) return s;
        }
        if (!have && xQueueReceive(readings, &cur, pdMS_TO_TICKS(20)) == pdTRUE) have = true;
        if (have) {
            if (curId == 0) curId = MQTT_GetPacketId(&mqtt);
            MQTTStatus_t s = publishReading(&cur, curId);
            /* A collision means that the library already holds this identifier and sends the message itself. */
            if (s == MQTTSuccess || s == MQTTStateCollision) { have = false; curId = 0; }
            else if (s != MQTTNoMemory) return s;
            else vTaskDelay(pdMS_TO_TICKS(2));      /* NoMemory: the in-flight window is full; keep the reading and let the acks in */
        }
        if (replyPending) {
            MQTTStatus_t s = sendReply();
            if (s == MQTTSuccess) replyPending = false;
            else if (s != MQTTNoMemory) return s;
        }
        MQTTStatus_t s = MQTT_ProcessLoop(&mqtt);   /* receives, acks, sends PINGREQ as needed */
        if (s != MQTTSuccess && s != MQTTNeedMoreBytes) return s;
        if (serverClosed) return MQTTServerRefused;
    }
}

void mqttTask(void *arg)
{
    TickType_t backoff = pdMS_TO_TICKS(1000);
    (void)arg;

    for (;;) {
        MQTTStatus_t s = MQTTSuccess;
        if (transport_connect(&net) != 0) {
            printf("TCP connect failed\n");
        } else {
            s = startSession();
            if (s == MQTTSuccess) {
                TickType_t upAt = xTaskGetTickCount();
                printf("session up\n");
                s = runSession();
                if (xTaskGetTickCount() - upAt >= pdMS_TO_TICKS(60000)) backoff = pdMS_TO_TICKS(1000);   /* only a session that lasted resets the delay */
            }
            printf("session down: %s\n", MQTT_Status_strerror(s));
        }
        transport_disconnect(&net);
        /* exponential backoff with cheap jitter from the tick counter */
        TickType_t wait = backoff + (xTaskGetTickCount() % pdMS_TO_TICKS(500));
        printf("retry in %u ms\n", (unsigned)(wait * portTICK_PERIOD_MS));
        vTaskDelay(wait);
        if (backoff < pdMS_TO_TICKS(60000)) backoff *= 2;
    }
}

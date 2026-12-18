# Build the d1 client for the host and for a Cortex-M4. PAHO is the MQTTPacket/src directory of paho.mqtt.embedded-c.
PAHO ?= ../../third_party/paho.mqtt.embedded-c/MQTTPacket/src
SRCS  = d1_client.c $(PAHO)/MQTTPacket.c $(PAHO)/MQTTConnectClient.c $(PAHO)/MQTTSerializePublish.c \
        $(PAHO)/MQTTDeserializePublish.c $(PAHO)/MQTTSubscribeClient.c $(PAHO)/MQTTUnsubscribeClient.c
CFLAGS = -Wall -Wextra -Wno-unused-parameter -I$(PAHO) -I.

d1_host: $(SRCS) d1_posix.c
	$(CC) $(CFLAGS) -O2 -o $@ $(SRCS) d1_posix.c

# A host build with short timers for the runs in the book.
d1_fast: $(SRCS) d1_posix.c
	$(CC) $(CFLAGS) -O2 -DKEEPALIVE_S=4 -DTELEMETRY_MS=1000 -o $@ $(SRCS) d1_posix.c

# The first version of the client, for the two failures in Chapter 6.
d1_naive: $(subst d1_client.c,d1_client_naive.c,$(SRCS)) d1_posix.c
	$(CC) $(CFLAGS) -O2 -DKEEPALIVE_S=4 -DTELEMETRY_MS=1000 -o $@ $(subst d1_client.c,d1_client_naive.c,$(SRCS)) d1_posix.c

clean:
	rm -rf d1_host d1_fast d1_naive m4

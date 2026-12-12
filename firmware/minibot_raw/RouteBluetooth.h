#pragma once
// A laptop serial service on Bluepad32's existing BTstack instance.
// BTstack calls stay on its own thread; Arduino exchanges bytes through queues.
#include <Arduino.h>
#include <atomic>
#include <cstdarg>
#include <btstack.h>
#include <uni_hid_device.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>

namespace RouteBT {
struct Reply { char text[96]; uint16_t size; };
static QueueHandle_t incoming=nullptr, replies=nullptr;
static std::atomic<bool> connected{false}, overflow{false};
static std::atomic<unsigned> generation{0};
static uint16_t cid=0, pendingCid=0;
static uint8_t record[256];
static btstack_context_callback_registration_t registration;
static btstack_timer_source_t timer;
static Reply pendingReply;
static bool replyPending=false;

static void discardQueues() {
    xQueueReset(incoming); xQueueReset(replies); replyPending=false;
}
static void packet(uint8_t type,uint16_t channel,uint8_t* data,uint16_t size) {
    if(type==RFCOMM_DATA_PACKET) {
        if(channel!=cid)return;
        for(uint16_t i=0;i<size;i++)if(xQueueSend(incoming,data+i,0)!=pdTRUE)overflow=true;
        return;
    }
    if(type!=HCI_EVENT_PACKET)return;
    switch(hci_event_packet_get_type(data)) {
    case RFCOMM_EVENT_INCOMING_CONNECTION: {
        const uint16_t requested=rfcomm_event_incoming_connection_get_rfcomm_cid(data);
        if(cid||pendingCid)rfcomm_decline_connection(requested);
        else {pendingCid=requested;rfcomm_accept_connection(requested);}
        break;
    }
    case RFCOMM_EVENT_CHANNEL_OPENED:
        pendingCid=0;
        if(!rfcomm_event_channel_opened_get_status(data)) {
            // A PC is a serial client, so it never completes Bluepad32's HID setup.
            // Keep its ACL link from being closed by the unrelated HID setup timeout.
            bd_addr_t peer;
            rfcomm_event_channel_opened_get_bd_addr(data,peer);
            uni_hid_device_t* device=uni_hid_device_get_instance_for_address(peer);
            if(device)btstack_run_loop_remove_timer(&device->connection_timer);
            discardQueues();cid=rfcomm_event_channel_opened_get_rfcomm_cid(data);
            generation.fetch_add(1);connected=true;
        }
        break;
    case RFCOMM_EVENT_CHANNEL_CLOSED:
        if(rfcomm_event_channel_closed_get_rfcomm_cid(data)==cid) {
            connected=false;generation.fetch_add(1);cid=0;discardQueues();
        }
        pendingCid=0;
        break;
    case RFCOMM_EVENT_CAN_SEND_NOW:
        if(cid&&replyPending&&rfcomm_event_can_send_now_get_rfcomm_cid(data)==cid) {
            if(rfcomm_send(cid,reinterpret_cast<uint8_t*>(pendingReply.text),pendingReply.size)!=ERROR_CODE_SUCCESS)overflow=true;
            replyPending=false;
        }
        break;
    default:break;
    }
}
static void tick(btstack_timer_source_t* source) {
    if(cid&&!replyPending&&xQueueReceive(replies,&pendingReply,0)==pdTRUE) {
        replyPending=true;rfcomm_request_can_send_now_event(cid);
    }
    btstack_run_loop_set_timer(source,10);btstack_run_loop_add_timer(source);
}
static void init(void*) {
    // Bluepad32 already initialized HCI, L2CAP, security and SDP. Do not reinitialize them.
    rfcomm_init();
    const uint8_t status=rfcomm_register_service(packet,1,128);
    spp_create_sdp_record(record,sdp_create_service_record_handle(),1,"MiniBot Route");
    const uint8_t sdpStatus=sdp_register_service(record);
    if(status||sdpStatus){overflow=true;return;}
    gap_set_local_name("MiniBot-Route");gap_discoverable_control(1);gap_connectable_control(1);
    timer.process=tick;btstack_run_loop_set_timer(&timer,10);btstack_run_loop_add_timer(&timer);
}
}

class RouteBluetooth {
public:
    bool begin() {
        RouteBT::incoming=xQueueCreate(1024,sizeof(uint8_t));
        RouteBT::replies=xQueueCreate(16,sizeof(RouteBT::Reply));
        if(!RouteBT::incoming||!RouteBT::replies)return false;
        RouteBT::registration.callback=RouteBT::init;
        RouteBT::registration.context=nullptr;
        btstack_run_loop_execute_on_main_thread(&RouteBT::registration);
        return true;
    }
    bool hasClient()const{return RouteBT::connected.load();}
    unsigned generation()const{return RouteBT::generation.load();}
    bool failed(){return RouteBT::overflow.exchange(false);}
    int available()const{return RouteBT::incoming?uxQueueMessagesWaiting(RouteBT::incoming):0;}
    int read(){uint8_t c;return xQueueReceive(RouteBT::incoming,&c,0)==pdTRUE?c:-1;}
    void printf(const char* format,...) {
        if(!hasClient())return;
        RouteBT::Reply reply={};va_list args;va_start(args,format);
        const int n=vsnprintf(reply.text,sizeof(reply.text),format,args);va_end(args);
        if(n<0||n>=int(sizeof(reply.text))){RouteBT::overflow=true;return;}
        reply.size=uint16_t(n);
        if(xQueueSend(RouteBT::replies,&reply,0)!=pdTRUE)RouteBT::overflow=true;
    }
};

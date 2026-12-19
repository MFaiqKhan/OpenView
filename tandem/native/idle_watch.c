/* Prints "active" when the person at the computer uses any input device (keyboard, mouse, touchpad) after a
 * pause, and "idle" when there has been no input for TIMEOUT milliseconds. Which key or where: never known here.
 * Uses the Wayland protocol ext-idle-notify-v1 (version 2: input only, so a playing video does not hide input).
 * Build: see tandem/input_watch.py. Run: idle_watch [timeout_ms] */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wayland-client.h>
#include "ext-idle-notify-v1-client-protocol.h"

static struct wl_seat *seat;
static struct ext_idle_notifier_v1 *notifier;
static uint32_t notifier_version;

static void global(void *data, struct wl_registry *r, uint32_t name, const char *iface, uint32_t version) {
    if (!strcmp(iface, wl_seat_interface.name) && !seat)
        seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
    else if (!strcmp(iface, ext_idle_notifier_v1_interface.name)) {
        notifier_version = version < 2 ? version : 2;
        notifier = wl_registry_bind(r, name, &ext_idle_notifier_v1_interface, notifier_version);
    }
}
static void global_remove(void *data, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg = {global, global_remove};

static void idled(void *data, struct ext_idle_notification_v1 *n) { puts("idle"); fflush(stdout); }
static void resumed(void *data, struct ext_idle_notification_v1 *n) { puts("active"); fflush(stdout); }
static const struct ext_idle_notification_v1_listener note = {idled, resumed};

int main(int argc, char **argv) {
    uint32_t timeout = argc > 1 ? (uint32_t)atoi(argv[1]) : 300;
    struct wl_display *d = wl_display_connect(NULL);
    if (!d) { puts("error no-display"); return 1; }
    struct wl_registry *r = wl_display_get_registry(d);
    wl_registry_add_listener(r, &reg, NULL);
    wl_display_roundtrip(d);
    if (!seat || !notifier) { puts("error no-idle-notifier"); return 2; }
    struct ext_idle_notification_v1 *n = notifier_version >= 2
        ? ext_idle_notifier_v1_get_input_idle_notification(notifier, timeout, seat)
        : ext_idle_notifier_v1_get_idle_notification(notifier, timeout, seat);
    ext_idle_notification_v1_add_listener(n, &note, NULL);
    printf("ready %u\n", notifier_version); fflush(stdout);
    while (wl_display_dispatch(d) != -1) {}
    return 0;
}

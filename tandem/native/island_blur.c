/* Blur behind the island: asks the compositor (ext-background-effect-v1) to blur what lies under a region of a
 * surface. Runs inside the island's own process, on GTK's Wayland connection, with its own event queue so that
 * GTK's events are never touched. Loaded with ctypes by tandem/blur.py. */
#include <stdint.h>
#include <string.h>
#include <wayland-client.h>
#include "ext-background-effect-v1-client-protocol.h"

static struct wl_display *dpy;
static struct wl_event_queue *queue;
static struct ext_background_effect_manager_v1 *mgr;
static struct wl_compositor *comp;
static struct ext_background_effect_surface_v1 *eff;
static struct wl_surface *cur;
static uint32_t caps;

static void on_caps(void *d, struct ext_background_effect_manager_v1 *m, uint32_t flags) { caps = flags; }
static const struct ext_background_effect_manager_v1_listener mgr_listener = {on_caps};

static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
    if (!strcmp(iface, ext_background_effect_manager_v1_interface.name)) {
        mgr = wl_registry_bind(r, name, &ext_background_effect_manager_v1_interface, 1);
        ext_background_effect_manager_v1_add_listener(mgr, &mgr_listener, NULL);
    } else if (!strcmp(iface, wl_compositor_interface.name)) {
        comp = wl_registry_bind(r, name, &wl_compositor_interface, 1);
    }
}
static void global_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg_listener = {global, global_remove};

/* 0: no blur here, 1: the protocol is there but the compositor says it cannot blur now, 2: blur works */
int island_blur_init(struct wl_display *d) {
    if (dpy) return mgr && comp ? (caps & 1 ? 2 : 1) : 0;
    dpy = d;
    queue = wl_display_create_queue(d);
    struct wl_display *w = wl_proxy_create_wrapper(d);
    wl_proxy_set_queue((struct wl_proxy *)w, queue);
    struct wl_registry *reg = wl_display_get_registry(w);
    wl_proxy_wrapper_destroy(w);
    wl_registry_add_listener(reg, &reg_listener, NULL);
    wl_display_roundtrip_queue(d, queue);
    wl_display_roundtrip_queue(d, queue);     /* the manager's capabilities */
    return mgr && comp ? (caps & 1 ? 2 : 1) : 0;
}

/* rects: n times x, y, w, h in surface coordinates; n = 0 removes the blur. Takes effect at the surface's next commit. */
int island_blur_set(struct wl_surface *s, const int32_t *rects, int n) {
    if (!mgr || !comp || !s) return 0;
    if (s != cur) {
        if (eff) ext_background_effect_surface_v1_destroy(eff);
        eff = ext_background_effect_manager_v1_get_background_effect(mgr, s);
        cur = s;
    }
    struct wl_region *rg = NULL;
    if (n > 0) {
        rg = wl_compositor_create_region(comp);
        for (int i = 0; i < n; i++) wl_region_add(rg, rects[4 * i], rects[4 * i + 1], rects[4 * i + 2], rects[4 * i + 3]);
    }
    ext_background_effect_surface_v1_set_blur_region(eff, rg);
    if (rg) wl_region_destroy(rg);
    wl_display_flush(dpy);
    return 1;
}

/* the surface is going away (window hidden): forget it, so a new one gets its own effect object */
void island_blur_forget(void) {
    if (eff) ext_background_effect_surface_v1_destroy(eff);
    eff = NULL;
    cur = NULL;
    if (dpy) wl_display_flush(dpy);
}

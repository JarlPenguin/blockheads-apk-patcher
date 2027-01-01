/* Executable host test of compactmenu.c frame calculations and hook wrappers. */
#include <assert.h>
#include <stddef.h>
#include <string.h>
#include "compactmenu.c"

typedef struct { Rect frame; int hidden, writes; } View;
typedef struct { View *items[5]; unsigned long count; int reads; } Array;
typedef struct {
    const WindowInfo *windowInfo;
    View *play, *options, *disabled, *names;
    Array *previews;
    View *back, *host, *migrate;
} UI;

static int init_n, world_n, window_n, order, orig_at, write_at;
static UI *init_ret;
static int use_init_ret;
static id last_d, last_c, last_cl, last_world;
static void *last_w;
static const WindowInfo *next_w;
static Array *next_arr;
static View *next_dis;
static int swap_world;

static int req(Rect a, Rect b) { return a.x == b.x && a.y == b.y && a.w == b.w && a.h == b.h; }
static int hit(Rect r, float x, float y) { return x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h; }

static void stock_wide(UI *u) {
    if (u->play) u->play->frame = (Rect){-113, -324, 226, 40};
    if (u->options) u->options->frame = (Rect){-113, -276, 226, 40};
    if (u->disabled) u->disabled->frame = (Rect){0, -276, 226, 40};
    if (u->names) u->names->frame = (Rect){0, -208, 400, 48};
}

static id fake_init(id s, SEL c, id d, void *w, id ca, id cl) {
    (void)c; init_n++; orig_at = ++order; last_d = d; last_w = w; last_c = ca; last_cl = cl;
    UI *u = use_init_ret ? init_ret : s;
    if (u) { u->windowInfo = w; stock_wide(u); }
    return u;
}

static void fake_world(id s, SEL c, id world) {
    (void)c; world_n++; orig_at = ++order; last_world = world;
    UI *u = s;
    if (swap_world) { u->windowInfo = next_w; u->previews = next_arr; u->disabled = next_dis; }
    stock_wide(u);
}

static void fake_window(id s, SEL c, void *w) {
    (void)c; window_n++; orig_at = ++order; last_w = w;
    UI *u = s;
    u->windowInfo = w;
    stock_wide(u);
}

static void mock_setFrame(id v, SEL s, Rect r) {
    assert(!strcmp(s, "setFrame:"));
    if (!write_at) write_at = ++order;
    ((View *)v)->frame = r;
    ((View *)v)->writes++;
}

static unsigned long mock_count(id a, SEL s) { assert(!strcmp(s, "count")); return ((Array *)a)->count; }
static id mock_objectAtIndex(id a, SEL s, unsigned long i) {
    assert(!strcmp(s, "objectAtIndex:") && i < ((Array *)a)->count);
    ((Array *)a)->reads++;
    return ((Array *)a)->items[i];
}

typedef struct { View play, opt, dis, names, p[5], back, host, migrate; Array arr; UI ui; } Fix;

static void reset(Fix *f, unsigned long n, int with_dis) {
    memset(f, 0, sizeof *f);
    init_n = world_n = window_n = order = orig_at = write_at = 0;
    f->opt.hidden = f->names.hidden = f->host.hidden = 1;
    f->back.frame = (Rect){-113, 52, 226, 40};
    f->host.frame = (Rect){-113, -40, 226, 40};
    f->migrate.frame = (Rect){-113, 8, 226, 40};
    for (int i = 0; i < 5; i++) { f->p[i].hidden = i % 2; f->arr.items[i] = &f->p[i]; }
    f->arr.count = n;
    f->ui = (UI){0, &f->play, &f->opt, with_dis ? &f->dis : 0, &f->names, &f->arr, &f->back, &f->host, &f->migrate};
}

static void check(const Fix *f, const WindowInfo *w, int mode, unsigned long n, int with_dis) {
    assert(f->opt.hidden == 1 && f->names.hidden == 1 && f->host.hidden == 1);
    assert(!f->back.writes && !f->host.writes && !f->migrate.writes);
    assert(req(f->back.frame, (Rect){-113, 52, 226, 40}) && req(f->host.frame, (Rect){-113, -40, 226, 40}));
    if (!mode) { assert(!f->play.writes && !f->arr.reads); return; }
    assert(orig_at < write_at && f->play.writes == 1 && f->opt.writes == 1 && f->names.writes == 1);
    assert(f->dis.writes == with_dis && f->arr.reads == (int)n);
    Rect pl = mode == 1 ? (Rect){-113, -232, 226, 40} : (Rect){4, -156, 226, 40};
    Rect op = mode == 1 ? (Rect){-113, -184, 226, 40} : (Rect){-230, -156, 226, 40};
    Rect nm = mode == 1 ? (Rect){0, -136, 400, 48} : (Rect){0, -108, 400, 48};
    assert(req(f->play.frame, pl) && req(f->opt.frame, op) && req(f->names.frame, nm));
    if (with_dis) assert(req(f->dis.frame, (Rect){0, op.y, 226, 40}));
    assert(hit(pl, pl.x + 113, pl.y + 20) && hit(op, op.x + 113, op.y + 20));
    assert(!hit(pl, op.x + 113, op.y + 20) && !hit(op, pl.x + 113, pl.y + 20));
    if (mode == 1) assert(pl.y + pl.h < op.y);
    else {
        assert(op.x + op.w < pl.x && op.x >= -w->halfWidth + w->left && pl.x + pl.w <= w->halfWidth - w->right);
        assert(-160.0f >= -w->halfHeight + w->bottom);
    }
    float bx = mode == 1 ? -110.0f : -120.0f, py = mode == 1 ? -100.0f : -160.0f;
    float sz = mode == 1 ? 220.0f : 240.0f, st = mode == 1 ? 80.0f : 90.0f;
    for (unsigned long i = 0; i < n; i++) {
        float px = bx + ((float)i - 0.5f * (float)(n - 1)) * st;
        assert(f->p[i].writes == 1 && req(f->p[i].frame, (Rect){px, py, sz, sz}) && f->p[i].hidden == (int)(i % 2));
        assert(hit(f->p[i].frame, px + sz * 0.5f, py + sz * 0.5f));
    }
}

int main(void) {
    ivWindow = (int)offsetof(UI, windowInfo); ivPlay = (int)offsetof(UI, play);
    ivOptions = (int)offsetof(UI, options); ivDisabled = (int)offsetof(UI, disabled);
    ivNames = (int)offsetof(UI, names); ivPreviews = (int)offsetof(UI, previews);
    origInit = fake_init; origWorldChanged = fake_world; origWindowChanged = fake_window;

    const struct { WindowInfo w; int mode; } cases[] = {
        {{414.99f, 500, 207.495f, 250, 0, 0, 0, 0}, 0}, {{500, 414.99f, 250, 207.495f, 0, 0, 0, 0}, 0},
        {{415, 648, 207.5f, 324, 0, 0, 0, 0}, 0},       {{800, 648, 400, 324, 0, 0, 200, 0}, 0},
        {{600, 680, 300, 340, 0, 0, 0, 16}, 0},         {{600, 680, 300, 340, 0, 0, 0, 16.5f}, 1},
        {{600, 647.5f, 300, 323.75f, 0, 0, 0, 0}, 1},   {{460, 464, 230, 232, 0, 0, 0, 0}, 1},
        {{460, 500, 230, 250, 0, 0, 0, 18}, 1},         {{460, 463.5f, 230, 231.75f, 0, 0, 0, 0}, 2},
        {{460, 500, 230, 250, 0, 0, 0, 18.5f}, 2},      {{480, 450, 240, 225, 10, 10, 0, 0}, 2},
        {{480, 450, 240, 225, 10, 10, 0, 65}, 2},       {{800, 450, 400, 225, 0, 0, 120, 0}, 2},
        {{459.5f, 463.5f, 229.75f, 231.75f, 0, 0, 0, 0}, 1},
        {{480, 450, 240, 225, 10.5f, 0, 0, 0}, 1},      {{480, 450, 240, 225, 0, 10.5f, 0, 0}, 1},
        {{480, 450, 240, 225, 10, 10, 0, 65.5f}, 1},    {{415, 415, 207.5f, 207.5f, 0, 0, 0, 0}, 1},
    };
    const unsigned long counts[] = {0, 1, 3, 5};
    for (size_t i = 0; i < sizeof cases / sizeof *cases; i++) {
        WindowInfo w = cases[i].w, saved = w;
        for (size_t j = 0; j < sizeof counts / sizeof *counts; j++) {
            for (int dis = 0; dis <= 1; dis++) {
                Fix f;
                reset(&f, counts[j], dis);
                assert(init_ui(&f.ui, "init:", (id)1, &w, (id)2, (id)3) == &f.ui && init_n == 1);
                assert(last_d == (id)1 && last_w == &w && last_c == (id)2 && last_cl == (id)3);
                assert(!memcmp(&w, &saved, sizeof w));
                check(&f, &w, cases[i].mode, counts[j], dis);

                reset(&f, counts[j], dis); f.ui.windowInfo = &w;
                world_changed(&f.ui, "world:", (id)4);
                assert(world_n == 1 && last_world == (id)4 && !memcmp(&w, &saved, sizeof w));
                check(&f, &w, cases[i].mode, counts[j], dis);

                reset(&f, counts[j], dis);
                window_changed(&f.ui, "win:", &w);
                assert(window_n == 1 && last_w == &w && !memcmp(&w, &saved, sizeof w));
                check(&f, &w, cases[i].mode, counts[j], dis);
            }
        }
    }

    WindowInfo land = {900, 450, 450, 225, 0, 0, 0, 0}, stack = {600, 520, 300, 260, 0, 0, 0, 0};
    Fix self_f, ret_f; reset(&self_f, 1, 1); reset(&ret_f, 3, 1);
    use_init_ret = 1; init_ret = 0;
    assert(!init_ui(&self_f.ui, "init:", 0, &land, 0, 0) && !self_f.play.writes);
    init_ret = &ret_f.ui;
    assert(init_ui(&self_f.ui, "init:", 0, &land, 0, 0) == &ret_f.ui && !self_f.play.writes);
    check(&ret_f, &land, 2, 3, 1);
    use_init_ret = 0;

    /* World change swaps disabled/previews; resize and nil pointers stay safe. */
    Array a0 = {.count = 0};
    reset(&ret_f, 5, 1); swap_world = 1; next_w = &stack; next_arr = &a0; next_dis = 0;
    world_changed(&ret_f.ui, "world:", (id)5);
    assert(!ret_f.dis.writes && !a0.reads && req(ret_f.play.frame, (Rect){-113, -232, 226, 40}));
    swap_world = 0; ret_f.ui.previews = 0;
    int prev = ret_f.play.writes;
    window_changed(&ret_f.ui, "win:", 0);
    assert(ret_f.play.writes == prev);
    window_changed(&ret_f.ui, "win:", &land);
    assert(ret_f.play.writes == prev + 1 && req(ret_f.play.frame, (Rect){4, -156, 226, 40}));
    WindowInfo tall = {800, 900, 400, 450, 0, 0, 0, 0};
    window_changed(&ret_f.ui, "win:", &tall);
    assert(ret_f.play.writes == prev + 1 && req(ret_f.play.frame, (Rect){-113, -324, 226, 40}));
    return 0;
}

/* --- "MORE GAMES": the button sits under the camera and only opens a web page. Without the button nothing draws it. */

static int ivMore;
static id (*origMenu)(id, SEL, id, void *, id, id);
static id menu(id self, SEL s, id delegate, void *window, id cache, id cloud) {
    self = origMenu(self, s, delegate, window, cache, cloud);
    if (self) {
        SEND(void)(IVAR(id, self, ivMore), sel("release"));
        IVAR(id, self, ivMore) = 0;
    }
    return self;
}

/* JNI_OnLoad */
    FIX("more games", LIST({"MainMenuUI", "initWithDelegate:windowInfo:cache:cloudInterface:", menu, &origMenu}), LIST({"MainMenuUI", "moreGamesButton", &ivMore}));

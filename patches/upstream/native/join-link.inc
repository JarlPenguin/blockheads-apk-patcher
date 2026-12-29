/* --- A link to join a world was lost if the game was closed: it arrives before there is anybody to take it. */

static int ivGame, ivMenu, ivWorld;
static id link;
static BOOL started;
static void (*origLink)(id);
static void open_link(id url) {
    if (started) origLink(url);
    else if (!link) link = SEND(id)(url, sel("retain"));
}
static void (*origFrame)(id, SEL);
static void draw_frame(id self, SEL s) {
    origFrame(self, s);
    if (started) return;
    id game = IVAR(id, self, ivGame);
    if (!game || !IVAR(id, game, ivMenu) || IVAR(id, game, ivWorld)) return;
    started = 1;
    if (!link) return;
    SEND(BOOL, id)(game, sel("handleOpenURL:"), link);
    SEND(void)(game, sel("delayedOpenURLIfNeeded"));
    SEND(void)(link, sel("release"));
    link = 0;
}

/* JNI_OnLoad */
    FIX("links", LIST({"EvolutionViewController", "drawFrame", draw_frame, &origFrame}),
        LIST({"EvolutionViewController", "gameView", &ivGame}, {"GameView", "mainMenuUI", &ivMenu}, {"GameView", "world", &ivWorld}));
    void (**uri)(id) = dlsym(app, "VerdeHandleURI");
    if (uri && *uri && origFrame) {
        origLink = *uri;
        *uri = open_link;
    }

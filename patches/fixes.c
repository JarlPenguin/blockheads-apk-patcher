/*
 * libfixes.so
 *
 * Small bugs in the game's own code, each fixed where it happens. Every
 * section says what was wrong. A section that doesn't find what it needs
 * leaves the game as it was, and the others still go in.
 */
#define TAG "FIXES"
#include "objc.h"
#include <stdlib.h>
#include <string.h>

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

/* --- Music: leaving the game throws the player away, and the method to start it again is empty.
   And any other sound playing when the game opened left it without music until it was closed. */

static int ivPath, ivTime, ivLoop, ivPlayer;
static id stoppedSong;
static BOOL stoppedLoop;
static void (*origStopMusic)(id, SEL);
static void stop_music(id self, SEL s) {
    if (IVAR(id, self, ivPlayer) && SEND(BOOL)(self, sel("isPlayingMP3"))) {
        SEND(void)(stoppedSong, sel("release"));
        stoppedSong = SEND(id)(IVAR(id, self, ivPath), sel("retain"));
        stoppedLoop = IVAR(BOOL, self, ivLoop);
    }
    origStopMusic(self, s);
}
static void restart_music(id self, SEL s, BOOL x) {
    if (stoppedSong && !IVAR(id, self, ivPlayer)) {
        IVAR(BOOL, self, ivLoop) = stoppedLoop;
        SEND(void, id, double)(self, sel("playMP3IfSafe:withTimeOffset:"), stoppedSong, IVAR(double, self, ivTime));
    }
    SEND(void)(stoppedSong, sel("release"));
    stoppedSong = 0;
}
static BOOL yes(id self, SEL s) { return 1; }

/* --- Rain and wind went on after leaving the world: they loop, and nobody stops them. */

static int ivSounds, ivLooping;
static void (*origExit)(id, SEL);
static void exit_world(id self, SEL s) {
    origExit(self, s);
    id all = SEND(id)(IVAR(id, SEND(id)(getClass("MJSoundManager"), sel("instance")), ivSounds), sel("allValues"));
    for (int i = SEND(int)(all, sel("count")); i-- > 0;) {
        id sound = SEND(id, int)(all, sel("objectAtIndex:"), i);
        if (IVAR(BOOL, sound, ivLooping)) SEND(void)(sound, sel("stop"));
    }
}

/* --- "Privacy Setting Changed" came up after closing any other message of the same screen, and the answer was not saved
   until the game closed properly, which on Android is never. */

static void (*origAlert)(id, SEL, id, int);
static void alert_clicked(id self, SEL s, id alert, int button) {
    if (!alert || alert != SEND(id)(self, sel("gdprPrompt"))) return;
    SEND(id)(SEND(id)(alert, sel("retain")), sel("autorelease"));
    origAlert(self, s, alert, button);
    SEND(void, id)(self, sel("setGdprPrompt:"), 0);  /* another message could get the same address */
    SEND(BOOL)(SEND(id)(getClass("NSUserDefaults"), sel("standardUserDefaults")), sel("synchronize"));
}

/* --- Coming back to the game selected the last world played, and so closed the menu that was open. */

static BOOL comingBack;
static void (*origActive)(id, SEL), (*origSelect)(id, SEL);
static void became_active(id self, SEL s) { comingBack = 1; origActive(self, s); comingBack = 0; }
static void select_recent(id self, SEL s) { if (!comingBack) origSelect(self, s); }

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

/* --- Invitations by e-mail: the link went in the address without escaping, and was cut at its first "&". */

static void escape(char *to, const char *s) {
    for (to += strlen(to); *s; s++) {
        unsigned char c = *s;
        int plain = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
        if (plain) *to++ = c;
        else { *to++ = '%'; *to++ = "0123456789ABCDEF"[c >> 4]; *to++ = "0123456789ABCDEF"[c & 15]; }
    }
    *to = 0;
}
static int ivShare;
static void (*origShare)(id, SEL, id, int);
static void share_clicked(id self, SEL s, id alert, int button) {
    if (alert && alert == IVAR(id, self, ivShare) && button == 2) {
        static const char TEXT[] = "Tap the link below on your phone to join my world in The Blockheads!\r\n\r\n";
        const char *title = utf8(SEND(id)(alert, sel("title")));
        const char *url = utf8(SEND(id)(SEND(id, int)(alert, sel("textFieldAtIndex:"), 0), sel("text")));
        char *mail = malloc(64 + 3 * (strlen(title) + sizeof TEXT + strlen(url)));
        if (mail) {
            strcpy(mail, "mailto:?subject="); escape(mail, title);
            strcat(mail, "&body="); escape(mail, TEXT); escape(mail, url);
            SEND(BOOL, id)(SEND(id)(getClass("UIApplication"), sel("sharedApplication")), sel("openURL:"), SEND(id, id)(getClass("NSURL"), sel("URLWithString:"), str(mail)));
            free(mail);
        }
        button = 0;  /* what is left for the game is to clean up */
    }
    origShare(self, s, alert, button);
}

/* --- Paint mixer: it makes its pictures as soon as it opens, often with no OpenGL at hand: black. They are made again when it draws. */

static char REDO;
static void *(*currentContext)(void);  /* eglGetCurrentContext */
static void (*origMix)(id, SEL), (*origPaint)(id, SEL, float, Point, float);
static void update_mix(id self, SEL s) {
    if (!currentContext()) assocSet(self, &REDO, (id)1, 0);
    origMix(self, s);
}
static void paint(id self, SEL s, float dt, Point at, float zoom) {
    if (assocGet(self, &REDO)) { assocSet(self, &REDO, 0, 0); origMix(self, sel("updateMix")); }
    origPaint(self, s, dt, at, zoom);
}

/* --- Signs: every key turned the text into capitals and sent the cursor to the end. */

static char SIGN;
static int ivSign;
static void (*origSign)(id, SEL, id);
static void sign_opened(id self, SEL s, id sign) {
    origSign(self, s, sign);
    if (IVAR(id, self, ivSign)) assocSet(IVAR(id, self, ivSign), &SIGN, (id)1, 0);
}
static id (*origText)(id, SEL);
static id prompt_text(id self, SEL s) {
    if (!assocGet(self, &SIGN)) return origText(self, s);
    id font = SEND(id)(getClass("BitmapFont"), sel("embossedFont")), text = SEND(id)(SEND(id)(self, sel("textView")), sel("text")), lines;
    for (;;) {  /* what fits in the sign: three lines of 120 */
        lines = SEND(id, id, int)(font, sel("wrappedString:constrainedToWidth:"), text, 120);
        int n = SEND(int)(text, sel("length"));
        if (!n || SEND(unsigned)(SEND(id, id)(lines, sel("componentsSeparatedByString:"), str("\n")), sel("count")) <= 3) break;
        text = SEND(id, int)(text, sel("substringToIndex:"), n - 1);
    }
    id block = SEND(id)(self, sel("callBack"));
    if (block) ((void (*)(id, id))((void **)block)[3])(block, self);
    return lines;
}
static void prompt_changed(id self, SEL s, id from) {
    struct { unsigned at, n; } end = {0, 0};
    id v = SEND(id)(self, sel("textView")), text = SEND(id)(self, sel("text"));
    if (!text || SEND(BOOL, id)(text, sel("isEqualToString:"), SEND(id)(v, sel("text")))) return;
    SEND(void, id)(v, sel("setText:"), text);
    end.at = SEND(int)(text, sel("length"));
    SEND(void, typeof(end))(v, sel("setSelectedRange:"), end);
}

/* --- A server's welcome message: the page dropped every letter that isn't English, and the line breaks if it had any HTML.
   Written as HTML they go through. Screen.java undoes it for the editor. */

static void (*origWelcome)(id, SEL, id, id, BOOL);
static void welcome(id self, SEL s, id message, id rules, BOOL edit) {
    int n = message ? SEND(int)(message, sel("length")) : 0;
    char *html = n ? malloc(n * 8 + 1) : 0, *p = html;
    if (html) {
        const char *plain = utf8(message);
        int laidOut = strstr(plain, "<br") || strstr(plain, "<p") || strstr(plain, "<div");
        for (int i = 0; i < n; i++) {
            unsigned c = SEND(unsigned short, int)(message, sel("characterAtIndex:"), i);
            if (c >= 0xd800 && c < 0xdc00 && i + 1 < n) c = 0x10000 + ((c - 0xd800) << 10) + (SEND(unsigned short, int)(message, sel("characterAtIndex:"), ++i) - 0xdc00);
            if (c == '\n' && !laidOut) p = stpcpy(p, "<br/>");
            else if (c > 0x7e) {
                char digits[12]; int k = 0;
                for (; c; c /= 10) digits[k++] = '0' + c % 10;
                *p++ = '&'; *p++ = '#';
                while (k) *p++ = digits[--k];
                *p++ = ';';
            } else *p++ = c;
        }
        *p = 0;
        message = str(html);
        free(html);
    }
    origWelcome(self, s, message, rules, edit);
}

/* --- Adverts and trackers: before the menu the game asked a server whether it was in Europe, asked for consent, and started
   Heyzap, Flurry and Noodlecake's news; then an advert at the start, and others while playing. None of them starts now. */

static void no_trackers(id self, SEL s, int status) { SEND(void)(SEND(id)(self, sel("viewController")), sel("gdprCheckComplete")); }
static void no_consent(id self, SEL s) { no_trackers(self, s, 0); }
static void app_active(id self, SEL s, id application) { SEND(void)(SEND(id)(self, sel("viewController")), sel("didBecomeActive")); }
static void nothing(id self, SEL s, id tag) {}
static BOOL no(id self, SEL s, id tag) { return 0; }

/* --- Paintings: an item with a picture was packed again, all of it, each time the chest or the pockets it is in were saved or
   sent, and a chest is sent whole each time anything in it moves. An item's contents never change: they are packed once. */

static char PACKED;
static int ivType, ivA, ivB, ivSlots, ivSlot, ivContents;
static int plain(id item) { return IVAR(id, item, ivContents) && !SEND(int)(IVAR(id, item, ivSlots), sel("count")); }
static void keep(id item, id data) {  /* the first 8 bytes are the item, the rest its contents */
    struct { unsigned at, n; } rest = {8, SEND(unsigned)(data, sel("length")) - 8};
    assocSet(item, &PACKED, SEND(id, typeof(rest))(data, sel("subdataWithRange:"), rest), 1);
}
static id (*origSave)(id, SEL), (*origLoad)(id, SEL, id);
static id save_item(id self, SEL s) {
    id packed = assocGet(self, &PACKED), data;
    if (packed) {
        struct { unsigned short type, a, b; unsigned char slot, zero; } head =
            {IVAR(int, self, ivType), IVAR(short, self, ivA), IVAR(short, self, ivB), IVAR(unsigned char, self, ivSlot), 0};
        data = SEND(id, void *, unsigned)(getClass("NSMutableData"), sel("dataWithBytes:length:"), &head, sizeof head);
        SEND(void, id)(data, sel("appendData:"), packed);
        return data;
    }
    data = origSave(self, s);
    if (plain(self)) keep(self, data);
    return data;
}
static id load_item(id self, SEL s, id data) {
    self = origLoad(self, s, data);
    if (self && plain(self)) keep(self, data);
    return self;
}

/* --- And then it was compressed twice more on its way out. What is compressed already goes in as it is, and what is compressed and
   written as text only gets its letters shortened, as there is nothing repeated to look for: same format, same size, less work. */

typedef struct { const void *in; unsigned left, total; void *out; unsigned room, size; void *msg, *state, *a, *f, *o; int kind; unsigned long adler, r; } Zip;
static int (*zipInit)(Zip *, int, int, int, int, int, const char *, int), (*zip)(Zip *, int), (*zipEnd)(Zip *);
static unsigned long (*zipBound)(Zip *, unsigned long);

/* How alike the bytes are used tells it, from 3072 of them all over: their squares add up to 40000 in compressed data (3), 150000 when it
   is in base64 (2), up to 450000 with some of the game's own text around (1, looked through quickly), and more in anything else (0). */
static int compressed(const unsigned char *p, unsigned n) {
    unsigned short seen[256] = {0};
    unsigned sum = 0;
    if (n < 4096) return 0;
    for (int i = 0; i < 3072; i++) seen[p[(unsigned long long)n * i / 3072]]++;
    for (int i = 0; i < 256; i++) sum += seen[i] * seen[i];
    return sum < 52000 ? 3 : sum < 190000 ? 2 : sum < 450000;
}
static id (*origZip)(id, SEL);
static id zip_data(id self, SEL s) {
    Zip z = {0};
    z.in = SEND(const void *)(self, sel("bytes"));
    z.left = SEND(unsigned)(self, sel("length"));
    int done = compressed(z.in, z.left);
    if (!done || zipInit(&z, done < 3, 8, 31, 8, done == 2 ? 2 : 0, "1.2.5", sizeof z)) return origZip(self, s);  /* Z_HUFFMAN_ONLY */
    z.room = zipBound(&z, z.left) + 64;
    id data = SEND(id, unsigned)(getClass("NSMutableData"), sel("dataWithLength:"), z.room);
    z.out = SEND(void *)(data, sel("mutableBytes"));
    done = zip(&z, 4) == 1;  /* Z_FINISH, Z_STREAM_END */
    zipEnd(&z);
    if (!done) return origZip(self, s);
    SEND(void, unsigned)(data, sel("setLength:"), z.size);
    return data;
}

#define FIX(what, hooks, ivars) do { static const Hook h[] = {hooks}; static const Ivar v[] = {ivars}; INSTALL(what, h, v); } while (0)
#define LIST(...) __VA_ARGS__

JNIEXPORT jint JNI_OnLoad(JavaVM *v, void *reserved) {
    if (!start(v)) return JNI_VERSION_1_6;
    FIX("more games", LIST({"MainMenuUI", "initWithDelegate:windowInfo:cache:cloudInterface:", menu, &origMenu}), LIST({"MainMenuUI", "moreGamesButton", &ivMore}));
    FIX("music", LIST({"MJSoundManager", "stopMusicForDeactivateEvent", stop_music, &origStopMusic}, {"MJSoundManager", "restartMusicAfterActiveEvent:", restart_music, 0},
        {"MJSoundManager", "safeToPlayMP3s", yes, 0}), LIST({"MJSoundManager", "lastPlayedMP3Path", &ivPath}, {"MJSoundManager", "stopMP3time", &ivTime},
        {"MJSoundManager", "loopMP3s", &ivLoop}, {"MJSoundManager", "mp3Player", &ivPlayer}));
    FIX("sounds", LIST({"GameView", "actuallyDoExitWorldRightNowReallyNow", exit_world, &origExit}), LIST({"MJSoundManager", "loadedSounds", &ivSounds}, {"MJSound", "_looping", &ivLooping}));
    FIX("privacy", LIST({"GameView", "alertView:clickedButtonAtIndex:", alert_clicked, &origAlert}), );
    FIX("selection", LIST({"GameView", "didBecomeActive", became_active, &origActive}, {"MainMenuUI", "selectMostRecentlyPlayedWorld", select_recent, &origSelect}), );
    FIX("links", LIST({"EvolutionViewController", "drawFrame", draw_frame, &origFrame}),
        LIST({"EvolutionViewController", "gameView", &ivGame}, {"GameView", "mainMenuUI", &ivMenu}, {"GameView", "world", &ivWorld}));
    void (**uri)(id) = dlsym(app, "VerdeHandleURI");
    if (uri && *uri && origFrame) {
        origLink = *uri;
        *uri = open_link;
    }
    FIX("e-mail", LIST({"ShareUI", "alertView:didDismissWithButtonIndex:", share_clicked, &origShare}), LIST({"ShareUI", "shareTextAlertView", &ivShare}));
    void *egl = dlopen("libEGL.so", RTLD_NOW);
    if (egl && (currentContext = dlsym(egl, "eglGetCurrentContext")))
        FIX("paint", LIST({"PaintMixUI", "updateMix", update_mix, &origMix}, {"PaintMixUI", "render:translation:pinchScale:", paint, &origPaint}), );
    FIX("signs", LIST({"UIManager", "displaySignUIForSign:", sign_opened, &origSign}, {"BlockTextPromptAlertView", "text", prompt_text, &origText},
        {"BlockTextPromptAlertView", "textViewDidChange:", prompt_changed, 0}),
        LIST({"UIManager", "signTextUI", &ivSign}));
    FIX("welcome", LIST({"GameView", "viewServerWelcomeMessage:customRules:allowEdit:", welcome, &origWelcome}), );
    FIX("adverts", LIST({"EvolutionAppDelegate", "startThirdPartySDKs:", no_trackers, 0}, {"EvolutionAppDelegate", "checkGDPR", no_consent, 0},
        {"EvolutionAppDelegate", "applicationDidBecomeActive:", app_active, 0}, {"GameView", "initAds", nothing, 0}, {"GameView", "startupInterstitial", nothing, 0},
        {"GameView", "displayInterstitialForTag:", nothing, 0}, {"GameView", "hasRewardedVideoAvailable", no, 0}), );
    FIX("paintings", LIST({"InventoryItem", "saveData", save_item, &origSave}, {"InventoryItem", "initWithSaveData:", load_item, &origLoad}),
        LIST({"InventoryItem", "itemType", &ivType}, {"InventoryItem", "dataA", &ivA}, {"InventoryItem", "dataB", &ivB}, {"InventoryItem", "subItems", &ivSlots},
        {"InventoryItem", "selectedSubItemIndex", &ivSlot}, {"InventoryItem", "dynamicObjectSaveDict", &ivContents}));
    zipInit = dlsym(app, "deflateInit2_"); zip = dlsym(app, "deflate"); zipEnd = dlsym(app, "deflateEnd"); zipBound = dlsym(app, "deflateBound");
    if (zipInit && zip && zipEnd && zipBound) FIX("compression", LIST({"NSData", "gzipDeflate", zip_data, &origZip}), );
    return JNI_VERSION_1_6;
}

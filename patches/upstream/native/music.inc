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

/* JNI_OnLoad */
    FIX("music", LIST({"MJSoundManager", "stopMusicForDeactivateEvent", stop_music, &origStopMusic}, {"MJSoundManager", "restartMusicAfterActiveEvent:", restart_music, 0},
        {"MJSoundManager", "safeToPlayMP3s", yes, 0}), LIST({"MJSoundManager", "lastPlayedMP3Path", &ivPath}, {"MJSoundManager", "stopMP3time", &ivTime},
        {"MJSoundManager", "loopMP3s", &ivLoop}, {"MJSoundManager", "mp3Player", &ivPlayer}));

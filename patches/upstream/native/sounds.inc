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

/* JNI_OnLoad */
    FIX("sounds", LIST({"GameView", "actuallyDoExitWorldRightNowReallyNow", exit_world, &origExit}), LIST({"MJSoundManager", "loadedSounds", &ivSounds}, {"MJSound", "_looping", &ivLooping}));

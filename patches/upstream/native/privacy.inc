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

/* JNI_OnLoad */
    FIX("privacy", LIST({"GameView", "alertView:clickedButtonAtIndex:", alert_clicked, &origAlert}), );

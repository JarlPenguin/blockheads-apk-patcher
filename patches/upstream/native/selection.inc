/* --- Coming back to the game selected the last world played, and so closed the menu that was open. */

static BOOL comingBack;
static void (*origActive)(id, SEL), (*origSelect)(id, SEL);
static void became_active(id self, SEL s) { comingBack = 1; origActive(self, s); comingBack = 0; }
static void select_recent(id self, SEL s) { if (!comingBack) origSelect(self, s); }

/* JNI_OnLoad */
    FIX("selection", LIST({"GameView", "didBecomeActive", became_active, &origActive}, {"MainMenuUI", "selectMostRecentlyPlayedWorld", select_recent, &origSelect}), );

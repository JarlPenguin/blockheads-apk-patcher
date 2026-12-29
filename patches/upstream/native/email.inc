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

/* JNI_OnLoad */
    FIX("e-mail", LIST({"ShareUI", "alertView:didDismissWithButtonIndex:", share_clicked, &origShare}), LIST({"ShareUI", "shareTextAlertView", &ivShare}));

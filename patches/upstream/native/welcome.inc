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

/* JNI_OnLoad */
    FIX("welcome", LIST({"GameView", "viewServerWelcomeMessage:customRules:allowEdit:", welcome, &origWelcome}), );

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

/* JNI_OnLoad */
    FIX("signs", LIST({"UIManager", "displaySignUIForSign:", sign_opened, &origSign}, {"BlockTextPromptAlertView", "text", prompt_text, &origText},
        {"BlockTextPromptAlertView", "textViewDidChange:", prompt_changed, 0}),
        LIST({"UIManager", "signTextUI", &ivSign}));

@ New 1.7.6 camera save feedback for the ARMv7 libApplication.so.
@ .org uses the original code addresses. Only the ranges in generate.py
@ become table rows; gaps stand for instructions that stay in the game.
.syntax unified
.arm
.text

@ UIImageWriteToSavedPhotosAlbum (0x256560). The preceding store saved
@ the autoreleased filename in [r11, #-0x30]. Leave r0 zero if it is nil.
.org 0x2565c4
    cmp     r0, #0
    ldrne   r0, [r11, #-0x2c]   @ PNG data
    cmp     r0, #0

@ Only a successful write reaches the scanner. Its return is irrelevant.
.org 0x2567dc
    mov     r0, #1
.Lalbum_return:
    @ Stock branches at 0x2565d0, 0x256604 and 0x256654 arrive here with
    @ r0 = 0 for nil path/data, empty data or a false write result.
    ldr     r2, [r11, #-0x30]

@ -[World doCameraScreenshot] (0x5c3278). The direct BL at 0x5c35c8
@ returns our private result pair. Preserve it across sharePhotoFinished.
.org 0x5c35cc
    mov     r4, r0              @ write succeeded
.org 0x5c35d4
    mov     r7, r2              @ attempted path, possibly nil
.org 0x5c35f8
    ldr     r8, [sp, #0x5c]     @ objc_msgSend saved at 0x5c3564
.org 0x5c3600
    mov     r12, r8
    ldr     r5, [r2]            @ presentSavedToCameraRollAlert selector
    ldr     r6, [r3]            @ World.gameView ivar offset
    @ Stock 0x5c360c calls sharePhotoFinished; 0x5c3610 reloads World.
.org 0x5c3614
    ldr     r0, [r0, r6]        @ gameView
    mov     r3, r7
    movs    r1, r4
    beq     .Lsave_failed
    mov     r1, r5
    blx     r8                  @ normal Objective-C dispatch on success
    b       .Lresume_camera
.Lsave_failed:
    bl      .Lcamera_alert      @ direct call: _cmd = nil, r3 = path
    @ Stock 0x5c3634 also branches to .Lresume_camera.
.org 0x5c3680
.Lresume_camera:                @ sound, flash and cleanup

@ -[GameView presentSavedToCameraRollAlert]. Keep the original frame.
.org 0x93c874
.Lcamera_alert:
.org 0x93c888
    mov     r10, r3             @ path survives the original setup
    ldr     r3, [pc, #0x110]    @ original literal at 0x93c9a4
    ldr     r3, [r3, r2]
.org 0x93c8c0
    str     lr, [sp, #0x24]     @ show selector slot
    str     r0, [r11, #-0x1c]   @ GameView delegate
.org 0x93c8e8
    str     r4, [sp, #0x28]     @ objc_msgSend for show
    str     r4, [sp, #0x20]     @ objc_msgSend for autorelease
    str     r5, [sp, #0x1c]     @ autorelease selector slot
    mov     r5, r0              @ UIAlertView class slot
    cmp     r1, #0
    bne     .Lallocate_alert    @ normal selector: keep title/message in r6/r7

    @ Reuse the game's file-error strings without the fatal alert handler.
    sub     r6, r6, #0x8e0      @ 0xf94078 "Failed To Save Data"
    ldr     r0, [r5, #-0x34]    @ 0xe8aaa8 NSString
    ldr     r1, [r11, #-0x30]
    ldr     r1, [r1, #12]       @ 0xe8337c stringWithFormat:
    add     r2, r6, #16         @ 0xf94088 "...File: %@"
    cmp     r10, #0
    subeq   r10, r2, #0x1600    @ 0xf92a88 "unavailable"
    mov     r3, r10             @ pass the path as data, never as the format
    blx     r4
    mov     r7, r0

.Lallocate_alert:
    ldr     r0, [r5]
    ldr     r1, [r11, #-0x30]
    ldr     r1, [r1]            @ alloc
    blx     r4
    ldr     r1, [r11, #-0x2c]
    ldr     r1, [r1]            @ initWithTitle:message:delegate:...
    mov     r2, r6
    mov     r3, r7
    ldr     r12, [r11, #-0x1c]
    str     r12, [sp]           @ delegate
    str     r8, [sp, #4]        @ OK
    mov     r12, #0
    str     r12, [sp, #8]       @ nil terminator
    mov     r5, r4              @ stock init call at 0x93c960, then autorelease/show
